import gzip
from pathlib import Path
import sqlite3

import pytest

from censorly.lexicon import Lexicon, import_source
from censorly.lexicon.adapters import relation_kind
from censorly.lexicon.store import digest

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/lexicon/oewn-synthetic.xml"


@pytest.fixture
def russian(tmp_path):
    directory = tmp_path / "ru"
    directory.mkdir()
    data = {
        "synsets.N.xml": '<synsets><synset id="dog" part_of_speech="N" definition="Собака"/><synset id="cat" part_of_speech="N"/><synset id="animal" part_of_speech="N"/><synset id="bow" part_of_speech="N" definition="Оружие"/><synset id="onion" part_of_speech="N" definition="Растение"/></synsets>',
        "synsets.V.xml": '<synsets><synset id="see" part_of_speech="V"/></synsets>',
        "synsets.A.xml": '<synsets><synset id="canine" part_of_speech="A"/></synsets>',
        "senses.N.xml": '<senses><sense id="dog1" synset_id="dog" lemma="СОБАКА"/><sense id="dog2" synset_id="dog" lemma="ПЁС"/><sense id="cat1" synset_id="cat" lemma="КОШКА"/><sense id="animal1" synset_id="animal" lemma="ЖИВОТНОЕ"/><sense id="bow1" synset_id="bow" lemma="ЛУК"/><sense id="onion1" synset_id="onion" lemma="ЛУК"/></senses>',
        "senses.V.xml": '<senses><sense id="see1" synset_id="see" lemma="ВИДЕТЬ"/></senses>',
        "senses.A.xml": '<senses><sense id="canine1" synset_id="canine" lemma="СОБАЧИЙ"/></senses>',
        "synset_relations.N.xml": '<relations><relation parent_id="dog" child_id="animal" name="hypernym"/><relation parent_id="cat" child_id="animal" name="hypernym"/><relation parent_id="dog" child_id="canine" name="POS-synonymy"/></relations>',
        "synset_relations.V.xml": "<relations/>",
        "synset_relations.A.xml": "<relations/>",
        "derived_from.xml": '<senses><sense id="canine1"><derived_from><sense id="dog1"/></derived_from></sense></senses>',
    }
    for name, content in data.items():
        (directory / name).write_text(content, encoding="utf-8")
    return directory


def test_import_both_languages(tmp_path, russian):
    db = tmp_path / "lexicon.db"
    en_report = import_source(db, "oewn-2024", EN)
    ru_report = import_source(db, "ruwordnet-2.0", russian)
    assert en_report["senses"] == 9
    assert en_report["forms"] == 2
    assert ru_report["senses"] == 8
    assert ru_report["relations"]["synset:cross_pos_synonym"] == 1
    with Lexicon(db) as graph:
        dog = graph.lookup("ru", "собака")[0]
        assert {m["lemma"] for m in graph.members(dog["synset_id"])} == {"СОБАКА", "ПЁС"}
        assert graph.lookup("ru", "пес")
        assert not graph.lookup("en", "пес")
        assert len(graph.lookup("ru", "лук")) == 2
        assert len({s["synset_id"] for s in graph.lookup("en", "bow")}) == 2
        assert graph.lookup("en", "bow", "VERB") == []
        assert graph.relations("sense", graph.lookup("en", "see")[0]["sense_id"])[0]["kind"] == "derivation"
        assert graph.relations("sense", graph.lookup("ru", "собачий")[0]["sense_id"])[0]["kind"] == "derivation"
        assert graph.stats()["counts"]["sources"] == 2


def test_no_implicit_synonyms(tmp_path):
    db = tmp_path / "lexicon.db"
    import_source(db, "oewn-2024", EN)
    with Lexicon(db) as graph:
        dog, cat = (graph.lookup("en", w)[0] for w in ("dog", "cat"))
        assert dog["synset_id"] != cat["synset_id"]
        assert "cat" not in {m["lemma"] for m in graph.members(dog["synset_id"])}
        assert {r["kind"] for r in graph.relations("synset", dog["synset_id"])} == {"hypernym"}
        assert relation_kind("new-upstream-type") == "other"


def test_duplicate_rollback(tmp_path):
    db = tmp_path / "lexicon.db"
    import_source(db, "oewn-2024", EN)
    with pytest.raises(sqlite3.IntegrityError):
        import_source(db, "oewn-2024", EN)
    with Lexicon(db) as graph:
        assert graph.stats()["counts"]["senses"] == 9


def test_unresolved_rollback_and_explicit_skip(tmp_path):
    db = tmp_path / "lexicon.db"
    broken = tmp_path / "broken.xml"
    broken.write_text(EN.read_text().replace('target="animal-set"', 'target="missing"'), encoding="utf-8")
    with pytest.raises(ValueError, match="unresolved"):
        import_source(db, "oewn-2024", broken)
    with Lexicon(db) as graph:
        assert graph.stats()["counts"]["sources"] == 0
        assert graph.stats()["counts"]["synsets"] == 0
    report = import_source(db, "oewn-2024", broken, allow_dangling=True)
    assert report["unresolved"] == {"hypernym": 2}


def test_gzip_checksum_and_read_only(tmp_path):
    archive = tmp_path / "wn.xml.gz"
    archive.write_bytes(gzip.compress(EN.read_bytes()))
    db = tmp_path / "lexicon.db"
    with pytest.raises(ValueError, match="SHA-256"):
        import_source(db, "oewn-2024", archive, expected_sha256="0" * 64)
    assert not db.exists()
    import_source(db, "oewn-2024", archive, expected_sha256=digest([archive]))
    with Lexicon(db) as graph:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            graph.db.execute("DELETE FROM sources")


def test_missing_ru_file(tmp_path, russian):
    (russian / "senses.A.xml").unlink()
    with pytest.raises(ValueError, match="missing RuWordNet"):
        import_source(tmp_path / "lexicon.db", "ruwordnet-2.0", russian)
