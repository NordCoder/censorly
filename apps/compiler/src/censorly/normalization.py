"""Shared v1 normalization; see contracts/normalization.json."""

import re

_UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZАБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯЁ"
_LOWER = "abcdefghijklmnopqrstuvwxyzабвгдежзийклмнопрстуфхцчшщъыьэюяе"
_TABLE = str.maketrans(_UPPER + "ё‐‑–—", _LOWER + "е----")


def normalize(value: str) -> str:
    return re.sub(r"[ \t\n\r\v\f\u00a0]+", " ", value.translate(_TABLE)).strip(" ")
