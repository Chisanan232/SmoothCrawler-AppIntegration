"""Regression tests (SPE-431): reading an XLSX file must never modify or recreate it."""

from smoothcrawler_appintegration._utils.file.format import XLSXFormat
from smoothcrawler_appintegration.role.processor import CrawlerProcessor
from smoothcrawler_appintegration.task.filebased import XLSXTask

from ...._config import Test_Reading_Mode

from openpyxl import Workbook
from pathlib import Path
import hashlib
import pytest

_Rows = [["a", "1"], ["b", "2"], ["c", "3"]]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def xlsx_path(tmp_path: Path) -> Path:
    workbook = Workbook()
    first = workbook.active
    first.title = "first"
    for row in _Rows:
        first.append(row)
    second = workbook.create_sheet("second")
    second.append(["x", "y"])
    path = tmp_path / "tasks.xlsx"
    workbook.save(path)
    return path


def _read_cycle(path: Path, mode: str = Test_Reading_Mode):
    xlsx = XLSXFormat()
    xlsx.file_path = str(path)
    xlsx.mode = mode
    xlsx.open()
    data = xlsx.read()
    xlsx.close()
    return data


def test_read_mode_keeps_file_bytes(xlsx_path: Path) -> None:
    before = _sha256(xlsx_path)
    data = _read_cycle(xlsx_path)
    assert _sha256(xlsx_path) == before, "Reading must not change the file bytes."
    assert data == [list(r) for r in _Rows] + [["x", "y"]]


def test_read_mode_keeps_all_sheets(xlsx_path: Path) -> None:
    from openpyxl import load_workbook

    _read_cycle(xlsx_path)
    workbook = load_workbook(xlsx_path)
    assert workbook.sheetnames == ["first", "second"]
    workbook.close()


def test_processor_run_process_twice_returns_same_rows(xlsx_path: Path) -> None:
    processor = CrawlerProcessor(task=XLSXTask(file=str(xlsx_path), mode=Test_Reading_Mode))
    first = processor.run_process()
    second = processor.run_process()
    assert first == second
    assert len(first) == 4


@pytest.mark.parametrize("mode", ["", "zzz"])
def test_empty_or_unknown_mode_never_writes(xlsx_path: Path, mode: str) -> None:
    before = _sha256(xlsx_path)
    xlsx = XLSXFormat()
    xlsx.file_path = str(xlsx_path)
    xlsx.mode = mode
    xlsx.open()
    xlsx.close()
    assert _sha256(xlsx_path) == before


def test_empty_mode_write_raises_and_keeps_file(xlsx_path: Path) -> None:
    before = _sha256(xlsx_path)
    xlsx = XLSXFormat()
    xlsx.file_path = str(xlsx_path)
    xlsx.mode = ""
    xlsx.open()
    with pytest.raises(ValueError):
        xlsx.write(data=_Rows)
    xlsx.close()
    assert _sha256(xlsx_path) == before


def test_read_missing_file_raises_and_creates_nothing(tmp_path: Path) -> None:
    missing = tmp_path / "missing.xlsx"
    xlsx = XLSXFormat()
    xlsx.file_path = str(missing)
    xlsx.mode = Test_Reading_Mode
    with pytest.raises(FileNotFoundError):
        xlsx.open()
        xlsx.read()
    assert not missing.exists()


def test_read_closes_workbook(xlsx_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import smoothcrawler_appintegration._utils.file.format as fmt

    opened = []
    real = fmt.load_workbook

    def spy(*args, **kwargs):
        workbook = real(*args, **kwargs)
        opened.append(workbook)
        return workbook

    monkeypatch.setattr(fmt, "load_workbook", spy)
    _read_cycle(xlsx_path)
    assert opened, "The existing file should be loaded."
    for workbook in opened:
        assert workbook._archive.fp is None, "No workbook may stay open after close()."
