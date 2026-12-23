import json

import pytest

from anonymize.anonymize import RunError
from anonymize.excel_io import write_xlsx
from anonymize.layouts import LAYOUTS
from pipeline import read
from pipeline.read import Item, load_folder, read_source

RULES = {"price_marks": [], "flavors": {}, "weights": {}, "patterns": [], "default_flavor": {}, "deduction_word": "X"}


def item(path, layout, match=""):
    return Item("D05", "jateng", path, layout, match)


def sheet(tmp_path, layout, rows, above=None):
    """Write rows under the real header of a layout."""
    lay = LAYOUTS[layout]
    path = tmp_path / "a.xlsx"
    write_xlsx(path, "S", [[None]] * (lay.header_row or 0) + [list(lay.header)] + rows)
    return path


def cells(width, values):
    return [values.get(c) for c in range(width)]


def make_public(folder):
    raw, master = folder / "raw", folder / "master"
    raw.mkdir(parents=True)
    master.mkdir()
    (raw / "manifest.csv").write_text(
        "source,file,area,distributor,layout,principal_match\nD01,jateng-D01.xlsx,jateng,CV. A,L20,\n", encoding="utf8")
    write_xlsx(master / "distributor.xlsx", "Sheet1", [
        ["area", "distributor", "kota", "sales district", "code"], ["JAWA TENGAH", "CV. A", "KOTA A", "DISTRIK A", "D01"]])
    write_xlsx(master / "products-jateng.xlsx", "Sheet1", [
        ["product_id", "product_name", "packaging", "gramasi", "varian", "pcs_per_crt", "pack_per_crt", "pcs_per_pack"],
        ["MRK-60", "MEREKX CLT 60 GR", "PCS", "60 GR", "LATTE", 48, "-", "-"]])
    write_xlsx(master / "customers.xlsx", "Sheet1", [
        ["distributor", "customer_number", "customer_name", "channel"], ["CV. A", "C1", "TOKO 1", "MTI 2"],
        ["CV. A", "C1", "TOKO 1", "GT"], ["CV. A", None, "TOKO 2", "NKA"], ["CV. B", "C3", "TOKO 3", "GT"],
        ["CV. A", "C4", None, None]])
    (folder / "product_rules.json").write_text(json.dumps(RULES), encoding="utf8")
    return folder


def test_load_folder(tmp_path):
    folder = load_folder(make_public(tmp_path / "data"))
    assert [i.source for i in folder.items] == ["D01"]
    assert folder.distributors["D01"] == {
        "distributor": "CV. A", "city": "KOTA A", "sales_district": "DISTRIK A",
        "channels": {("number", "C1"): "MTI", ("name", "TOKO 1"): "MTI", ("name", "TOKO 2"): "NKA"}}
    assert [r["product_id"] for r in folder.products["jateng"]] == ["MRK-60"]


@pytest.mark.parametrize("name, message", [
    ("product_rules.json", "product_rules.json: file tidak ada"), ("raw/manifest.csv", "manifest.csv: file tidak ada"),
    ("master/customers.xlsx", "masterdata customer: file tidak ada")])
def test_missing_file_is_named(tmp_path, name, message):
    root = make_public(tmp_path / "data")
    (root / name).unlink()
    with pytest.raises(RunError, match=message):
        load_folder(root)


def test_missing_file_names_source_only(tmp_path):
    with pytest.raises(RunError) as e:
        read_source(item(tmp_path / "rahasia.xlsx", "L20"))
    assert str(e.value) == "D05: file tidak ada"


def test_second_title_line_is_not_data(tmp_path):
    row = cells(29, {11: "x", 12: "INV", 19: "K", 20: "P", 21: 1, 22: 2, 23: 0, 24: 2})
    below = cells(29, {20: "Q", 19: "K2", 21: 1, 22: 2, 23: 0, 24: 2})
    source = read_source(item(sheet(tmp_path, "L01", [cells(29, {9: "TANGGAL", 10: "NO"}), row, below]), "L01"))
    assert [r.number for r in source.data] == [9, 10]
    assert source.data[1].cells[12] == "INV"  # filled down
    assert [d.reason for d in source.dropped][-1] == "judul"


def test_repeated_headers_sections_subtotals_dropped(tmp_path):
    lay = LAYOUTS["L17"]
    width = len(lay.header)
    row = cells(width, {2: "F", 7: "K", 9: "P", 11: 5, 13: 1, 21: 5})
    rows = [cells(width, {1: "SEKSI"}), row, cells(width, {13: 1, 21: 5})] + [[None] * width] * 6 + [list(lay.header), row]
    source = read_source(item(sheet(tmp_path, "L17", rows), "L17"))
    assert [r.number for r in source.data] == [9, 18]
    assert [d.reason for d in source.dropped if d.number > 7] == ["section", "total"] + ["judul"] * 7


def test_number_in_unit_column_marks_alt_row(tmp_path):
    width = len(LAYOUTS["L15"].header)
    rows = [cells(width, {27: "K", 30: "BAG", 31: 5, 34: "PCS"}), cells(width, {27: "K", 30: "BAG", 31: 8307, 34: 0})]
    source = read_source(item(sheet(tmp_path, "L15", rows), "L15"))
    assert [r.alt for r in source.data] == [False, True]


def test_other_principal_keeps_its_value(tmp_path):
    width = len(LAYOUTS["L11"].header)
    rows = [cells(width, {3: "KITA", 6: "P", 9: "10.5"}), cells(width, {3: "LAIN", 6: "P", 9: "7.5"}), [" "] * width]
    source = read_source(item(sheet(tmp_path, "L11", rows), "L11", "KITA"))
    assert [(d.reason, d.number) for d in source.dropped] == [("judul", 1), ("principal lain", 3), ("kosong", 4)]
    assert len(source.data) + len(source.dropped) == len(source.rows)


@pytest.mark.parametrize("value, reason", [
    ("217779.77", "tidak dikenal, ada nilai uang"), (5, "tidak dikenal, ada nilai uang"), ("0.00", "tidak dikenal")])
def test_unknown_row_with_money_as_text_or_number(tmp_path, value, reason):
    path = tmp_path / "a.xlsx"
    write_xlsx(path, "S", [cells(19, {7: "K", 17: "1.00"}), cells(19, {2: "TOKO", 17: value})])
    assert [d.reason for d in read_source(item(path, "L21")).dropped] == [reason]


@pytest.mark.parametrize("name", LAYOUTS)
def test_rows_plus_dropped_equal_raw_rows(tmp_path, name):
    lay = LAYOUTS[name]
    width = len(lay.header)
    row = cells(width, {c: 1 for c in lay.roles})
    if lay.principal_col is not None:
        row[lay.principal_col] = "KITA"
    path = tmp_path / "a.xlsx"
    head = [] if lay.header_row is None else [[None]] * lay.header_row + [["x" if h == "?" else h for h in lay.header]]
    write_xlsx(path, "S", head + [row, [" "] * width])
    source = read_source(item(path, name, "KITA"))
    assert [r.number for r in source.data] == [len(head) + 1]
    assert len(source.data) + len(source.dropped) == len(source.rows)
