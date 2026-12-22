"""Read .xls, .xlsx and tab-separated text; write .xlsx and tab-separated text."""
import io
import warnings
from pathlib import Path

import openpyxl
import xlrd
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

MAX_BLANK_ROWS = 1000  # one real sheet claims over a million rows, almost all empty
OLE_MAGIC = b"\xd0\xcf\x11\xe0"


def read_sheets(path):
    """Return [(sheet name, rows)]. The file type comes from the content, not the extension."""
    path = Path(path)
    with open(path, "rb") as f:
        head = f.read(4096)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # library warnings quote cell values and sheet names
        if head.startswith(b"PK"):
            return _read_xlsx(path)
        if head.startswith(OLE_MAGIC):
            return _read_xls(path)
    if b"\0" in head:
        raise ValueError("unknown file type")
    text = path.read_bytes().decode("cp1252", errors="replace")
    return [("", _tidy([c or None for c in line.split("\t")] for line in text.splitlines()))]


def _read_xlsx(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets:
            ws.reset_dimensions()  # the stored size is wrong in some exports
            sheets.append((ws.title, _tidy(ws.iter_rows(values_only=True))))
        return sheets
    finally:
        wb.close()


def _read_xls(path):
    book = xlrd.open_workbook(str(path), on_demand=True, logfile=io.StringIO())
    return [(s.name, _tidy([_xls_value(c, book.datemode) for c in s.row(r)] for r in range(s.nrows)))
            for s in book.sheets()]


def _xls_value(cell, datemode):
    if cell.ctype == xlrd.XL_CELL_DATE:
        return xlrd.xldate_as_datetime(cell.value, datemode)
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        return int(cell.value) if cell.value == int(cell.value) else cell.value
    if cell.ctype == xlrd.XL_CELL_TEXT:
        return cell.value or None
    return None


def _tidy(rows):
    """Drop control characters and the blank tail, and give every row the same width."""
    out, blank = [], 0
    for row in rows:
        row = [ILLEGAL_CHARACTERS_RE.sub("", v) or None if isinstance(v, str) else v for v in row]
        blank = 0 if any(v is not None for v in row) else blank + 1
        out.append(row)
        if blank >= MAX_BLANK_ROWS:
            break
    del out[len(out) - blank:]
    width = max(map(len, out), default=0)
    return [row + [None] * (width - len(row)) for row in out]


def write_xlsx(path, sheet_name, rows):
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(sheet_name)
    for row in rows:
        ws.append([_text_cell(ws, v) if isinstance(v, str) and v.startswith("=") else v for v in row])
    wb.save(path)


def _text_cell(ws, value):
    cell = WriteOnlyCell(ws, value)
    cell.data_type = "s"
    return cell


def write_tab(path, rows):
    lines = ("\t".join("" if v is None else str(v) for v in row) + "\r\n" for row in rows)
    Path(path).write_bytes("".join(lines).encode("cp1252"))
