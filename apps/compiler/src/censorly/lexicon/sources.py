"""Explicit, versioned data sources. Code and dataset licenses are separate."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    id: str
    language: str
    version: str
    license: str
    url: str
    format: str


SOURCES = {
    "oewn-2024": Source(
        "oewn-2024", "en", "2024", "CC-BY-4.0",
        "https://en-word.net/static/english-wordnet-2024.xml.gz", "wn-lmf",
    ),
    "ruwordnet-2.0": Source(
        "ruwordnet-2.0", "ru", "2021 / 2.0", "CC-BY-SA-4.0",
        "https://www.ruwordnet.ru/en/", "ruwordnet-xml",
    ),
}
