from datetime import date, datetime

import pytest

from anonymize.anonymize import RunError
from anonymize.layouts import LAYOUTS
from pipeline.read import Row
from pipeline.sources import SOURCE_VALUE, number, standardize

DAY = datetime(2025, 4, 1, 8, 30)
X = 1.11


def row(layout, values, alt=False, number=12):
    lay = LAYOUTS[layout]
    base = {}
    for c, role in lay.roles.items():
        base[c] = {"date": DAY, "money": 0, "num": 0, "disc": 0}.get(role, "TEKS")
    base |= values
    return Row(number, [base.get(c) for c in range(len(lay.header))], alt)


def run(layout, values, alt=False):
    return standardize(row(layout, values, alt), layout)


# layout, raw cells -> qty, unit, gross, dpp, vat (made-up numbers)
CASES = [
    ("L01", {21: 2, 22: 111, 24: 222}, (2, "CRT", 200, 200, 22)),
    ("L01", {20: "SNACK 24 GR POUCH", 21: 2, 22: 111, 24: 222}, (2, "PACK/CRT", 200, 200, 22)),
    ("L02", {23: 3, 24: "CTN", 28: 330, 39: 300, 40: 33}, (3, "CTN", 330, 300, 33)),
    ("L03", {12: 5, 13: 6, 14: 4, 15: 90, 16: 99.9}, (5, "PCS", 100, 90, 9.9)),
    ("L04", {8: 2, 9: "CRT", 11: "3.5,2", 12: 211}, (2, "CRT", 200, 211 / X, 211 - 211 / X)),
    ("L04", {8: 2, 9: "CRT", 11: None, 12: 222}, (2, "CRT", 200, 200, 22)),
    ("L05", {12: "SNACK", 39: 5, 43: 110, 54: 100, 55: 11}, (5, "PCS", 110, 100, 11)),
    ("L05", {12: "SNACK RENCENG", 39: 5, 43: 110, 54: 100, 55: 11}, (5, "PACK", 110, 100, 11)),
    ("L06", {3: "INV\n01/Apr/2025", 7: "C9\nTOKO\nJL", 8: "S1\nBUDI", 9: "K1\nSNACK", 10: 2, 14: "CRT", 15: 60, 17: 111},
     (2, "CRT", 120, 100, 11)),
    ("L07", {4: 4, 5: "Pcs", 8: 30, 18: 11, 19: 111}, (4, "Pcs", 120, 100, 11)),
    ("L08", {4: 4, 5: "Pcs", 8: 30, 17: 11, 18: 111}, (4, "Pcs", 120, 100, 11)),
    ("L09", {5: 5, 7: 100, 8: 111}, (5, "PCS", None, 100, 11)),
    ("L10", {3: "60,00", 4: "PCS", 5: "100,50", 6: 111.5}, (60, "PCS", 100.5, 100.5, 11)),
    ("L11", {1: "C9 - TOKO", 7: "12 PCS", 8: "11.1", 9: "111.000"}, (12, "PCS", 110, 100, 11)),
    ("L12", {7: 5, 9: 100, 10: 111}, (5, "PCS", None, 100, 11)),
    ("L13", {19: 5, 17: 110, 20: 10, 39: 111}, (5, "PCS", 110, 100, 11)),
    ("L14", {12: "1 - BUDI", 20: 22, 21: 5, 38: 100, 39: 11}, (5, "PCS", 110, 100, 11)),
    ("L14", {12: "1 - BUDI", 17: "SNACK RENCENG", 20: 22, 21: 5, 38: 100, 39: 11}, (5, "PACK", 110, 100, 11)),
    ("L15", {29: 2, 30: "KARTON", 35: 111, 43: 111}, (2, "KARTON", 200, 100, 11)),
    ("L16", {17: 2, 18: "PACK", 19: 111, 24: 111}, (2, "PACK", 200, 100, 11)),
    ("L17", {13: 2, 11: 111, 21: 100}, (2, "PCS", 200, 100, 11)),
    ("L18", {8: 2, 9: "PCS", 10: 100, 11: 111}, (2, "PCS", 100, 100, 11)),
    ("L19", {9: 2, 10: "PCS", 11: 111, 13: 111}, (2, "PCS", 200, 100, 11)),
    ("L20", {8: 2, 9: "PCS", 10: 50, 15: 5, 16: 95}, (2, "PCS", 200, 95, 10.45)),
    ("L21", {0: "01-04-2025", 10: "PACK", 11: "2.00", 12: "111.00", 17: "111.00"}, (2, "PACK", 200, 100, 11)),
    ("L22", {7: "TOKO /JL 1/", 11: 2, 13: 111}, (2, "PCS", 100, 100, 11)),
]


@pytest.mark.parametrize("layout, cells, want", CASES)
def test_layout(layout, cells, want):
    got = run(layout, cells)
    assert got["qty"] == want[0] and got["unit"] == want[1]
    assert [got["gross"], got["dpp"], got["vat"]] == [None if v is None else pytest.approx(v) for v in want[2:]]
    assert got["date"] == date(2025, 4, 1)


def test_every_layout_has_a_case_and_a_value_column():
    assert {c[0] for c in CASES} == set(LAYOUTS) == set(SOURCE_VALUE)


def test_value_column_equals_result():
    for layout, cells, _ in CASES:
        value, got = SOURCE_VALUE[layout], run(layout, cells)
        if value.column in cells:
            raw = number(cells[value.column])
            assert raw == pytest.approx(got["dpp"] + (got["vat"] if value.with_vat else 0)), layout


def test_undelivered_row_is_kept_with_input_date():
    got = run("L13", {7: datetime(2025, 4, 9), 8: None, 65: "Batal Kirim", 19: 5, 17: 100, 39: 111})
    assert (got["date"], got["status"]) == (date(2025, 4, 9), "Batal Kirim")
    assert run("L13", {19: 5, 17: 100, 39: 111, 65: "Terkirim"})["status"] is None


def test_negative_total_flips_quantity():
    got = run("L19", {9: 2, 10: "PCS", 11: 111, 13: -200})
    assert got["qty"] == -2 and got["gross"] == pytest.approx(-200)


def test_alt_row_uses_other_columns():
    got = run("L15", {29: 2, 30: "BAG", 31: 111, 35: 7, 39: 111, 43: 7}, alt=True)
    assert (got["qty"], got["unit"]) == (2, "BAG")
    assert got["gross"] == pytest.approx(200) and got["dpp"] == pytest.approx(100)


def test_zero_quantity_and_value_is_dropped():
    assert run("L05", {12: "SNACK"}) == "qty dan nilai nol"
    assert run("L05", {12: "SNACK", 39: 3}) != "qty dan nilai nol"  # bonus


def test_people_products_and_codes():
    got = run("L06", dict(CASES[8][1]))
    assert [got[k] for k in ("customer_number", "raw_product", "salesman_name")] == ["C9", "SNACK", "BUDI"]
    assert run("L14", {12: "1 - BUDI", 21: 1, 38: 9})["salesman_name"] == "BUDI"
    assert run("L03", {9: "SNACK ORI", 10: "48X 110G", 12: 1, 15: 9, 16: 10})["raw_product"] == "SNACK ORI 48X 110G"
    assert run("L05", {15: 37, 12: "X", 39: 1, 54: 9})["customer_number"] == "37"


def test_store_cell_without_address():
    full, bare, broken = (run("L22", {7: v, 11: 1, 13: 5})["customer_number"]
                          for v in ("TOKO UJI /JL CONTOH 1/", "toko  uji", "TOKO UJI /JL CONTOH 1"))
    assert full == bare == broken and len(full) == 11 and full[0] == "N"
    assert run("L22", {7: "TOKO LAIN", 11: 1, 13: 5})["customer_number"] != full


@pytest.mark.parametrize("value", ["RAHASIA", None, "1,234"])
def test_text_in_money_column_stops_without_value(value):
    with pytest.raises(RunError) as e:
        run("L11", {1: "C9 - TOKO", 7: "1 PCS", 8: "0", 9: value})
    assert str(e.value) == "baris 12 kolom 9: bukan angka"


@pytest.mark.parametrize("value", ["RAHASIA", None, 5])
def test_unreadable_date_stops_without_value(value):
    with pytest.raises(RunError) as e:
        run("L05", {32: value, 12: "X", 39: 1, 54: 9})
    assert str(e.value) == "baris 12 kolom 32: bukan tanggal"


def test_number():
    assert [number(v) for v in ("(1.00)", "60,00", "1.234,50", "1,234.50", "-2", 3, "0.000")] == [
        -1, 60, 1234.5, 1234.5, -2, 3, 0]
