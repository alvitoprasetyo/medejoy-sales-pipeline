from datetime import date

import pandas as pd
import pytest

from pipeline.check import SourceResult, check, raw_value
from pipeline.enrich import COLUMNS
from pipeline.read import Dropped, Row, Source

GOOD = dict(zip(COLUMNS, [
    "Jateng", "CV. A", "C1", "GT", "KOTA A", "DISTRIK A", "BUDI", date(2025, 4, 1), 2025, 4, "SAL-100",
    "MEDEJOY SALTED 100 GR", "POUCH", 100, "SALTED", 2, "PCS", 2, 55, 10, 100, 11, 111, "I"]))


def result(rows=None, dropped=(), raw_rows=None, raw=None, total=None, issues=()):
    rows = [dict(GOOD), GOOD | {"customer_number": "C2"}] if rows is None else rows
    value = sum(r["net_price"] for r in rows)
    return SourceResult("D01", "L11", rows, list(range(2, 2 + len(rows))), list(dropped),
                        len(rows) + len(dropped) if raw_rows is None else raw_rows,
                        value if raw is None else raw, total, list(issues))


def problems(res):
    report = check([res])
    return report.ok, set(report.issues["issue"])


def test_clean_data_passes():
    report = check([result()])
    assert report.ok and report.issues.empty
    line = report.reconciliation.iloc[0]
    assert (line["source"], line["raw_rows"], line["output_rows"], line["dropped_rows"], line["match"]) == (
        "D01", 2, 2, 0, True)


@pytest.mark.parametrize("change, issue", [
    ({"dpp": 100.02, "net_price": 111.02}, "qty x harga - diskon tidak sama dengan DPP"),
    ({"discount": 9.98}, "qty x harga - diskon tidak sama dengan DPP"),
    ({"net_price": 111.02}, "DPP + PPN tidak sama dengan net"),
    ({"dpp": float("nan")}, "qty x harga - diskon tidak sama dengan DPP")])
def test_broken_formula_fails(change, issue):
    ok, found = problems(result([GOOD | change]))
    assert not ok and issue in found


def test_blank_unit_price_counts_as_zero():
    assert problems(result([GOOD | {"qty": 0, "unit_price": None, "discount": 100, "dpp": -100, "vat": -11,
                                    "net_price": -111}]))[0]


def test_missing_row_fails():
    ok, found = problems(result(raw_rows=3))
    assert not ok and "jumlah baris tidak cocok" in found


def test_value_difference_fails():
    assert problems(result(raw=222.9))[0]
    ok, found = problems(result(raw=223.5))
    assert not ok and "total nilai tidak cocok" in found


def test_dropped_value_counts():
    drop = Dropped(9, "principal lain", 50.0)
    assert problems(result(dropped=[drop], raw=272))[0]


def test_file_total_differs_fails():
    assert problems(result(total=222.5))[0]
    ok, found = problems(result(total=230))
    assert not ok and "baris total di file tidak cocok" in found


def test_repeated_row_is_part_of_the_file_total():
    drop = Dropped(9, "baris kembar", 111.0)
    assert problems(result(dropped=[drop], raw=333, total=333))[0]
    assert not problems(result(dropped=[drop], raw=333, total=222))[0]


def test_unknown_row_with_money_fails():
    ok, found = problems(result(dropped=[Dropped(9, "tidak dikenal, ada nilai uang", 5.0)], raw=227))
    assert not ok and "baris tidak dikenal memuat nilai uang" in found
    ok, found = problems(result(dropped=[Dropped(9, "tidak dikenal", 0.0)]))
    assert ok and found == {"baris tidak dikenal"}


def test_reported_without_failing():
    far = [GOOD | {"customer_number": f"C{i}"} for i in range(5)] + [
        GOOD | {"customer_number": "X", "unit_price": 550, "dpp": 1090, "vat": 119.9, "net_price": 1209.9}]
    issue, = check([result(far)]).issues.to_dict("records")
    assert (issue["issue"], issue["example"], issue["first_row"]) == (
        "harga per pcs jauh dari median", "550.00 per pcs, median 55.00", 7)
    assert problems(result([GOOD | {"vat": 5, "net_price": 105}])) == (True, {"PPN bukan 0 atau 11%"})
    assert problems(result([GOOD | {"vat": 0, "net_price": 100}])) == (True, set())
    assert problems(result(issues=[("produk tidak dikenal", "KERIPIK", 7)])) == (True, {"produk tidak dikenal"})


def test_issue_rows_are_grouped():
    report = check([result(issues=[("produk tidak dikenal", "KERIPIK", 7), ("produk tidak dikenal", "KERIPIK", 8)])])
    assert report.issues.to_dict("records") == [
        {"issue": "produk tidak dikenal", "source": "D01", "example": "KERIPIK", "first_row": 7, "rows": 2}]


def test_no_rows_at_all_fails():
    assert not problems(result(rows=[]))[0]


def test_raw_value_ignores_text_and_uses_alt_column():
    cells = [None] * 70
    cells[43], cells[39] = 100, 7
    title = [None] * 70
    title[43] = "Subtotal Faktur"
    source = Source([Row(2, cells, False), Row(3, cells, True)], [Dropped(1, "judul")], [title, cells, cells])
    assert raw_value(source, "L15") == 107
