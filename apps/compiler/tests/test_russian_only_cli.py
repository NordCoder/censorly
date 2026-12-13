"""Active native CLI must not require English models or produce English puzzles."""
import json
from pathlib import Path
import sys

import pytest

from censorly.cli import main

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/articles/en.json"


@pytest.mark.parametrize("command", ["fetch-article", "import-wordformation", "wordformation-benchmark"])
def test_native_cli_rejects_english_language(monkeypatch, capsys, command):
    monkeypatch.setattr(sys, "argv", ["censorly", command, "--lang", "en"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("mode", ["derivation","family"])
def test_native_compilation_rejects_english_before_database(monkeypatch, tmp_path, capsys, batch, mode):
    source = EN
    output = tmp_path / "puzzle.json"
    if batch:
        source = tmp_path / "batch.json"
        source.write_text(json.dumps([str(EN)]), encoding="utf-8")
        output = tmp_path / "artifacts"
    monkeypatch.setattr(sys, "argv", [
        "censorly", "compile-batch" if batch else "compile",
        "--matching-mode", mode,
        "--db", str(tmp_path / "missing.sqlite"),
        "--schema", str(ROOT / "contracts/puzzle.schema.json"),
        "--input", str(source), "--output", str(output),
    ])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert "native compilation supports Russian articles only" in capsys.readouterr().err
    assert not output.exists()
