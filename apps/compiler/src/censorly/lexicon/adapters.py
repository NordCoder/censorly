"""Parse documented upstream XML formats; never infer semantic equivalence."""

from collections.abc import Iterator
from dataclasses import dataclass
import gzip
from pathlib import Path
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Synset:
    id: str
    pos: str
    label: str
    definition: str


@dataclass(frozen=True)
class Sense:
    id: str
    synset: str
    lemma: str
    pos: str
    forms: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relation:
    level: str
    origin: str
    target: str
    raw_kind: str


@dataclass
class Parsed:
    synsets: list[Synset]
    senses: list[Sense]
    relations: list[Relation]


_POS = {"n": "NOUN", "v": "VERB", "a": "ADJ", "s": "ADJ", "r": "ADV",
        "N": "NOUN", "V": "VERB", "A": "ADJ"}


def pos(value: str) -> str:
    return _POS.get(value, "X")


def tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def children(element: ET.Element, name: str) -> Iterator[ET.Element]:
    return (child for child in element if tag(child) == name)


def root(path: Path) -> ET.Element:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return ET.parse(stream).getroot()


def definitions(element: ET.Element) -> str:
    return "\n".join(
        text for child in element if tag(child) in {"Definition", "Example"}
        if (text := "".join(child.itertext()).strip())
    )


def parse_english(path: Path) -> Parsed:
    document = root(path)
    if tag(document) != "LexicalResource":
        raise ValueError("expected WN-LMF LexicalResource")
    result = Parsed([], [], [])
    for lexicon in children(document, "Lexicon"):
        if lexicon.get("language") != "en":
            raise ValueError("expected English lexicon")
        for entry in children(lexicon, "LexicalEntry"):
            lemma = next(children(entry, "Lemma"), None)
            if lemma is None:
                raise ValueError("LexicalEntry has no Lemma")
            word = lemma.attrib["writtenForm"]
            part = pos(lemma.attrib["partOfSpeech"])
            forms = tuple(f.attrib["writtenForm"] for f in children(entry, "Form"))
            for sense in children(entry, "Sense"):
                ident = sense.attrib["id"]
                result.senses.append(Sense(ident, sense.attrib["synset"], word, part, forms))
                for edge in children(sense, "SenseRelation"):
                    result.relations.append(Relation(
                        "sense", ident, edge.attrib["target"], edge.attrib["relType"],
                    ))
        for synset in children(lexicon, "Synset"):
            ident = synset.attrib["id"]
            result.synsets.append(Synset(
                ident, pos(synset.attrib["partOfSpeech"]), "", definitions(synset),
            ))
            for edge in children(synset, "SynsetRelation"):
                result.relations.append(Relation(
                    "synset", ident, edge.attrib["target"], edge.attrib["relType"],
                ))
    return result


def russian_paths(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ValueError("RuWordNet input must be an extracted XML directory")
    required = [directory / f"{prefix}.{part}.xml"
                for prefix in ("synsets", "senses", "synset_relations") for part in "NVA"]
    for path in required:
        if not path.is_file():
            raise ValueError(f"missing RuWordNet file: {path.name}")
    optional = [directory / name for name in ("derived_from.xml", "composed_of.xml")]
    return required + [path for path in optional if path.is_file()]


def parse_russian(directory: Path) -> Parsed:
    russian_paths(directory)
    result = Parsed([], [], [])
    for part in "NVA":
        for element in children(root(directory / f"synsets.{part}.xml"), "synset"):
            result.synsets.append(Synset(
                element.attrib["id"], pos(element.get("part_of_speech", part)),
                element.get("ruthes_name", ""), element.get("definition", ""),
            ))
        for element in children(root(directory / f"senses.{part}.xml"), "sense"):
            result.senses.append(Sense(
                element.attrib["id"], element.attrib["synset_id"],
                element.attrib["lemma"], pos(part),
            ))
        for element in children(root(directory / f"synset_relations.{part}.xml"), "relation"):
            result.relations.append(Relation(
                "synset", element.attrib["parent_id"], element.attrib["child_id"],
                element.attrib["name"],
            ))
    for filename, raw_kind, group in (
        ("derived_from.xml", "derived_from", "derived_from"),
        ("composed_of.xml", "composed_of", "composed_of"),
    ):
        path = directory / filename
        if not path.is_file():
            continue
        for element in children(root(path), "sense"):
            for collection in children(element, group):
                for target in children(collection, "sense"):
                    result.relations.append(Relation(
                        "sense", element.attrib["id"], target.attrib["id"], raw_kind,
                    ))
    return result


def relation_kind(raw: str) -> str:
    # Preserve the upstream name even for unrecognized relations. Only explicitly
    # allowed kinds can be considered by the future matching policy.
    return {
        "POS-synonymy": "cross_pos_synonym",
        "derivation": "derivation",
        "derivationally_related_form": "derivation",
        "derived_from": "derivation",
        "antonym": "antonym",
        "hypernym": "hypernym",
        "hyponym": "hyponym",
        "instance_hypernym": "instance_hypernym",
        "instance_hyponym": "instance_hyponym",
        "instance hypernym": "instance_hypernym",
        "instance hyponym": "instance_hyponym",
        "part holonym": "holonym",
        "part meronym": "meronym",
        "holo_part": "holonym",
        "mero_part": "meronym",
        "holonym": "holonym",
        "meronym": "meronym",
        "pertainym": "pertainym",
        "similar": "similar",
        "related": "related",
        "also": "related",
        "composed_of": "composition",
        "domain": "domain",
        "cause": "cause",
        "entailment": "entailment",
        "entails": "entailment",
    }.get(raw, "other")
