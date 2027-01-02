"""Pruebas de la escritura de archivos JSON en landing."""
import json
from pathlib import Path

import pytest

from src.utils.landing import write_json_lines


def test_write_json_lines_writes_one_line_per_row_and_keeps_accents(tmp_path):
    path = tmp_path / "landing" / "rows.json"
    rows = [
        {"division": "Biobío", "value": 1},
        {"division": "Aysén", "value": 2},
    ]

    result = write_json_lines(path, rows)

    assert result == path
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == rows
    assert "Biobío" in lines[0]
    assert "Aysén" in lines[1]


def test_write_json_lines_does_not_overwrite_and_leaves_original_intact(tmp_path):
    path = tmp_path / "rows.json"
    write_json_lines(path, [{"value": 1}])
    original = path.read_bytes()

    with pytest.raises(FileExistsError):
        write_json_lines(path, [{"value": 2}])

    assert path.read_bytes() == original


def test_write_json_lines_rejects_nan(tmp_path):
    path = tmp_path / "rows.json"

    with pytest.raises(ValueError):
        write_json_lines(path, [{"value": float("nan")}])

    assert not path.exists()


def test_write_json_lines_interrupted_does_not_publish_and_retry_completes(
    tmp_path, monkeypatch
):
    path = tmp_path / "rows.json"
    rows = [
        {"division": "Biobío", "value": 1},
        {"division": "Aysén", "value": 2},
    ]
    original_rename = Path.rename

    def fail_rename(self, target):
        raise OSError("interrupción simulada")

    monkeypatch.setattr(Path, "rename", fail_rename)
    with pytest.raises(OSError):
        write_json_lines(path, rows)

    assert not path.exists()
    monkeypatch.setattr(Path, "rename", original_rename)
    assert write_json_lines(path, rows) == path
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == rows
    assert list(tmp_path.iterdir()) == [path]
