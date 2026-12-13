import gzip
import json
import pytest

from censorly.lexicon.wiktionary_evidence import (
    build_evidence, EvidenceStore, pair_evidence, branch_probe, sha256_file,
    SOURCE_URL, lookup,
)


def sample(tmp_path,*,broken=False):
    path=tmp_path/"source.jsonl.gz"
    rows=[
        {"lang_code":"ru","word":"лук","pos":"noun","senses":[{"glosses":["ветвь A"]}],
         "forms":[{"form":"лу́ком","tags":["instrumental"]}],"related":[{"word":"лучник"}]},
        {"lang_code":"ru","word":"лук","pos":"noun","senses":[{"glosses":["ветвь B"]}],
         "related":[{"word":"луковица"}],"derived":[{"word":"сложное выражение"}]},
        {"lang_code":"ru","word":"лучник","pos":"noun","related":[{"word":"лук"}]},
        {"lang_code":"ru","word":"луковица","pos":"noun"},
        {"lang_code":"ru","word":"олений","pos":"adj","forms":[{"form":"оленьих"}],
         "related":[{"word":"олень","sense_index":1}]},
        {"lang_code":"ru","word":"олень","pos":"noun"},
        {"lang_code":"en","word":"лук","pos":"noun"},
        {"lang_code":"ru","word":"луком","pos":"noun","senses":[{"form_of":[{"word":"лук"}]}]},
    ]
    if broken:
        rows.append({"lang_code":"ru","word":"ошибка","pos":"noun","related":[{"word":"а","sense_index":-1}]})
    with gzip.open(path,"wt",encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row,ensure_ascii=False)+"\n")
    return path,{"edition":"ruwiktionary","url":SOURCE_URL,"lineage":"ruwiktionary",
                 "version":"synthetic","scope":"sample","approval":"research-only","sha256":sha256_file(path)}


def test_separate_record_ids_and_source_forms(tmp_path):
    source,manifest=sample(tmp_path)
    output=tmp_path/"evidence.sqlite"
    report=build_evidence(source,output,manifest)
    assert report["counts"]["entries"]==7
    assert report["counts"]["other_language"]==1
    assert report["counts"]["form_of"]==1
    assert lookup("лу́ком")=="луком"
    with EvidenceStore(output) as store:
        assert len(store.entries("лук"))==2
        assert {r["id"] for r in store.entries("лук")}=={1,2}
        assert len(store.entries("луком"))==2
        assert pair_evidence(store,"олень","оленьих")["reverse"][0]["sense_index"]==1
        assert branch_probe(store,"лук","лучник","луковица")["separate_record_support"]
        assert not branch_probe(store,"лук","лучник","неизвестное")["separate_record_support"]
        with pytest.raises(Exception,match="readonly"):
            store.db.execute("DELETE FROM entries")
    with pytest.raises(ValueError,match="new and separate"):
        build_evidence(source,output,manifest)


def test_failed_import_is_atomic_and_requires_hash(tmp_path):
    source,manifest=sample(tmp_path,broken=True)
    output=tmp_path/"evidence.sqlite"
    with pytest.raises(ValueError,match="SHA-256"):
        build_evidence(source,output,{**manifest,"sha256":"0"*64})
    with pytest.raises(ValueError,match="sense index"):
        build_evidence(source,output,manifest)
    assert not output.exists()
    assert not list(tmp_path.glob(".*.tmp"))


def test_full_scope_cannot_be_satisfied_by_fixture(tmp_path):
    source,manifest=sample(tmp_path)
    with pytest.raises(ValueError,match="coverage"):
        build_evidence(source,tmp_path/"evidence.sqlite",{**manifest,"scope":"full"})


def test_raw_redirects_are_counted_not_imported(tmp_path):
    source,manifest=sample(tmp_path)
    with gzip.open(source,"at",encoding="utf-8") as stream:
        stream.write(json.dumps({"title":"луки","redirect":"лук","pos":"hard-redirect"})+"\n")
    output=tmp_path/"evidence.sqlite"
    report=build_evidence(source,output,{**manifest,"sha256":sha256_file(source)})
    assert report["counts"]["hard_redirects"]==1
    assert report["counts"]["entries"]==7
    with EvidenceStore(output) as store:
        assert not store.entries("луки")
    with gzip.open(source,"at",encoding="utf-8") as stream:
        stream.write(json.dumps({"title":"other","unknown":1})+"\n")
    with pytest.raises(ValueError,match="unknown Wiktextract record at line"):
        build_evidence(source,tmp_path/"unknown.sqlite",{**manifest,"sha256":sha256_file(source)})
    assert not (tmp_path/"unknown.sqlite").exists()
