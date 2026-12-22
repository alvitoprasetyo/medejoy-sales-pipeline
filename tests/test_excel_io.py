import re
import zipfile
from datetime import datetime
from types import SimpleNamespace

import pytest

from anonymize import excel_io
from anonymize.excel_io import read_sheets, write_tab, write_xlsx


def test_tab_text_named_xls(tmp_path):
    p = tmp_path / "a.xls"
    p.write_bytes("01-02-2020\tX1\t\t5.00\r\n".encode("cp1252"))
    assert read_sheets(p) == [("", [["01-02-2020", "X1", None, "5.00"]])]


def test_tab_roundtrip(tmp_path):
    rows = [["a", None, "1,5"], [None, "b", "c"]]
    write_tab(tmp_path / "a.xls", rows)
    assert read_sheets(tmp_path / "a.xls") == [("", rows)]


def test_xlsx_roundtrip_keeps_blank_rows_and_dates(tmp_path):
    rows = [["Judul", None], [None, None], [datetime(2020, 1, 2), 3]]
    write_xlsx(tmp_path / "a.xlsx", "S", rows)
    assert read_sheets(tmp_path / "a.xlsx") == [("S", rows)]


def test_stops_after_long_blank_tail(tmp_path):
    write_xlsx(tmp_path / "a.xlsx", "S", [["x"]] + [[None]] * 5000)
    assert len(read_sheets(tmp_path / "a.xlsx")[0][1]) == 1


def test_text_starting_with_equals_is_not_a_formula(tmp_path):
    write_xlsx(tmp_path / "a.xlsx", "S", [["=1+1"]])
    assert read_sheets(tmp_path / "a.xlsx") == [("S", [["=1+1"]])]


def test_control_characters_are_dropped_on_read(tmp_path):
    (tmp_path / "a.xls").write_bytes(b"A\x02B\t\x01\t5\r\n")
    assert read_sheets(tmp_path / "a.xls") == [("", [["AB", None, "5"]])]


def test_binary_xls_cell_types(tmp_path, monkeypatch):
    p = tmp_path / "a.xls"
    p.write_bytes(b"\xd0\xcf\x11\xe0rest")
    cells = [[(1, "x"), (3, 43832.0), (2, 5.0), (0, ""), (5, 42), (1, "")]]
    sheet = SimpleNamespace(
        name="S", nrows=1,
        row=lambda r: [SimpleNamespace(ctype=t, value=v) for t, v in cells[r]])
    book = SimpleNamespace(datemode=0, sheets=lambda: [sheet])
    monkeypatch.setattr(excel_io.xlrd, "open_workbook", lambda path, **kw: book)
    assert read_sheets(p) == [("S", [["x", datetime(2020, 1, 2), 5, None, None, None]])]


def test_unknown_file_type_is_rejected(tmp_path):
    p = tmp_path / "a.xls"
    p.write_bytes(b"\x00\x01\x02\x03")
    with pytest.raises(ValueError):
        read_sheets(p)


def test_library_warnings_do_not_quote_cells(tmp_path, recwarn, capfd):
    p = tmp_path / "a.xlsx"
    write_xlsx(p, "S", [[datetime(2020, 1, 2)]])
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    sheet = "xl/worksheets/sheet1.xml"
    parts[sheet] = re.sub(rb"<c [^>]*>.*</c>", b'<c r="A1" s="1"><v>99912345678</v></c>', parts[sheet])
    with zipfile.ZipFile(p, "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)
    read_sheets(p)
    assert not recwarn.list and capfd.readouterr() == ("", "")


def test_xls_notes_are_not_printed(tmp_path, monkeypatch, capsys):
    import sys
    p = tmp_path / "a.xls"
    p.write_bytes(b"\xd0\xcf\x11\xe0rest")

    def noisy(path, logfile=None, **kw):
        print("RAHASIA", file=logfile or sys.stdout)
        return SimpleNamespace(datemode=0, sheets=lambda: [])
    monkeypatch.setattr(excel_io.xlrd, "open_workbook", noisy)
    read_sheets(p)
    assert capsys.readouterr().out == ""
