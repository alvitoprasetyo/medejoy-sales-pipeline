import json
from datetime import date
from pathlib import Path

import pytest

from pipeline.enrich import COLUMNS, Matcher, cartons_by_price, enrich
from pipeline.read import Item

RULES = json.loads((Path(__file__).parents[1] / "data" / "product_rules.json").read_text(encoding="utf8"))
SHOP = {"D05": {"distributor": "CV. A", "city": "KOTA A", "sales_district": "DISTRIK A",
                "channels": {("number", "C1"): "GT", ("name", "TOKO QZX"): "MTI"}}}


def master(code, weight, flavor, crt=48, pack="-", name=None):
    return {"product_id": code, "product_name": name or f"MEDEJOY {flavor} {weight}", "packaging": "POUCH",
            "gramasi": weight, "varian": flavor, "pcs_per_crt": crt, "pcs_per_pack": pack}


BASE = [master(f"{f[:3]}-{w}", w, f, 48, 20 if w in ("6 GR", "12 GR") else None) for w, f in [
    *(("6 GR", f) for f in ("SALTED", "ONION", "SPICY", "ORIGINAL")), ("12 GR", "SPICY"), ("12 GR", "ORIGINAL"),
    ("54 GR", "HONEY"), *(("100 GR", f) for f in ("SALTED", "CHEESE", "ROASTT ROASTED")),
    ("250 GR", "ORIGINAL"), ("1 KG", "ORIGINAL")]] + [
    master("P-1", "6 GR", "BONUS", name="POTONGAN SNACK 7GR/5GR 3-10 CRT")]
MATCHER = Matcher(RULES, {"jateng": BASE})


@pytest.mark.parametrize("text, key", [
    ("SNACK MEDEJOY 5G S TED 10X20", (6, "SALTED")), ("SNACK MEDEJOY ROAS TED 48X110 GR", (100, "ROASTED")),
    ("SNACK MEDEJOY HNEY 56GR", (54, "HONEY")), ("SNACK MEDEJOY ONIN 10x20x5GR", (6, "ONION")),
    ("SNACK MEDEJOY SLTED 110GR", (100, "SALTED")), ("MEDEJOY @2000 SPICY 10X20 PCS", (6, "SPICY")),
    ("SNACK MEDEJOY 7 gr Original Rp. 2000 (10x20)", (6, "ORIGINAL")), ("SNACK MEDEJOY SALTED 6X20 (HET 1000)", None),
    ("MEDEJOY SNACK 1000 SPICY 6X20X24GR", (12, "SPICY")), ("SNACK MEDEJOY ORI 1KG @4PCS", (1000, "ORIGINAL")),
    ("SNACK MEDEJOY CHEESE 100GR 48/ROASTED", (100, "CHEESE")), ("PACK SNACK MEDEJOY 250 GR", (250, "ORIGINAL")),
    ("SNACK MEDEJOY ORI 1000", None), ("SNACK MEDEJOY 100 GR", None), ("SNACK MEDEJOY SALTED 48X110", (100, "SALTED"))])
def test_match(text, key):
    found = MATCHER.match(text)
    assert (found and (found.weight_gram, found.flavor)) == key


def record(**change):
    base = {"customer_number": "C1", "store": "TOKO A", "salesman_name": "BUDI", "date": date(2025, 4, 1), "status": None, "disc": None,
            "raw_product": "SNACK MEDEJOY SALTED 100GR", "qty": 2.0, "unit": "PCS", "gross": 110.0, "dpp": 100.0,
            "vat": 11.0}
    return base | change


def run(**change):
    item = Item("D05", "jateng", None, "L11", "")
    out, issues = enrich(record(**change), item, MATCHER, SHOP)
    assert list(out) == COLUMNS and len(COLUMNS) == 24
    assert (out["qty"] * (out["unit_price"] or 0) - out["discount"]) == pytest.approx(out["dpp"], abs=.01)
    assert out["dpp"] + out["vat"] == pytest.approx(out["net_price"], abs=.01)
    return out, [kind for kind, _ in issues]


def test_plain_row():
    out, issues = run()
    assert issues == []
    assert out == dict(zip(COLUMNS, [
        "Jateng", "CV. A", "C1", "GT", "KOTA A", "DISTRIK A", "BUDI", date(2025, 4, 1), 2025, 4, "SAL-100 GR",
        "MEDEJOY SALTED 100 GR", "POUCH", 100, "SALTED", 2, "PCS", 2, 55, 10, 100, 11, 111, "I"]))


def test_channel_by_number_then_name_else_new_store():
    assert run(store="TOKO QZX")[0]["channel"] == "GT"
    assert run(customer_number="C9", store="Toko  qzx")[0]["channel"] == "MTI"
    assert run(customer_number="C9")[0]["channel"] == "kosong"


def test_one_code_per_product_across_areas():
    two = [master("A", "24 GR", "ORIGINAL"), master("B", "24 GR", "CHEESE")]
    one = [master("B", "24 GR", "ORIGINAL", name="LAIN"), master("A", "24 GR", "CHEESE")]
    m = Matcher(RULES, {"balnus": two, "jateng": one, "jatim": two})
    assert (m.match("ORI 24GR").code, m.match("CHEESE 24GR").code) == ("A", "B")
    assert m.match("ORI 24GR").name == "MEDEJOY ORIGINAL 24 GR" and m.conflicts == []
    assert Matcher(RULES, {"x": [master("A", "24 GR", "ORIGINAL"), master("A", "6 GR", "SPICY")]}).conflicts == ["A"]


@pytest.mark.parametrize("unit", ["KARTON", "CTN", "CRT", "crt ", "KRT", "DUS"])
def test_carton_spellings(unit):
    out, _ = run(unit=unit)
    assert (out["uom"], out["qty"], out["qty_pcs"]) == ("CRT", 2, 96)


def test_pack():
    packs = "SNACK MEDEJOY SALTED 10X20"
    assert [run(unit=u, raw_product=packs)[0][k] for u in ("PACK", "PACK/CRT") for k in ("uom", "qty_pcs")] == [
        "PACK", 40, "PACK", 40]


def test_pack_of_product_without_packs_is_pcs():
    out, issues = run(unit="PACK")
    assert (out["uom"], out["qty_pcs"], issues) == ("PCS", 2, [])
    assert run(unit="PACK/CRT")[0]["uom"] == "CRT"


def test_pack_at_a_carton_price_is_a_carton():
    matcher = Matcher(RULES, {"jateng": [master("A", "24 GR", "ORIGINAL", 36, 6)]})

    def row(qty, price):
        return {"product_code": "A", "uom": "PACK", "qty": qty, "unit_price": price, "qty_pcs": qty * 6}

    rows = [row(1, 10), row(2, 10), row(-1, 60), row(1, 45), row(1, 10)]
    assert cartons_by_price(rows, matcher) == [rows[2]]
    assert [(r["uom"], r["qty_pcs"]) for r in rows] == [
        ("PACK", 6), ("PACK", 12), ("CRT", -36), ("PACK", 6), ("PACK", 6)]
    assert rows[2]["unit_price"] == 60


def test_unknown_unit_keeps_row_and_is_reported():
    out, issues = run(unit="LUSIN")
    assert (out["uom"], out["qty_pcs"], out["qty"], issues) == (None, None, 2, ["satuan tidak dikenal"])


def test_unknown_product_keeps_row_with_star():
    out, issues = run(raw_product="KERIPIK BARU 100GR", unit="CRT")
    assert (out["product_name"], out["product_code"], out["packaging"], out["weight_gram"], out["flavor"]) == (
        "*KERIPIK BARU 100GR", None, None, None, None)
    assert (out["uom"], out["qty_pcs"], out["dpp"], issues) == ("CRT", None, 100, ["produk tidak dikenal"])


def test_deduction_becomes_discount():
    out, _ = run(raw_product="POTONGAN SNACK 7GR/5GR 3-10 CRT", dpp=-100.0, vat=-11.0, gross=-100.0)
    assert (out["qty"], out["qty_pcs"], out["unit_price"], out["discount"], out["type"]) == (0, 0, None, 100, "I")
    assert out["product_code"] == "P-1"


def test_rupiah_discount_per_carton():
    out, _ = run(disc="#111+2", gross=None, qty=1.0)
    assert out["unit_price"] == pytest.approx(100 / .98 + 111 / 1.11 / 48)
    assert run(disc=10, gross=None, qty=1.0)[0]["unit_price"] == pytest.approx(100 / .9)
    assert run(disc="2+2,75", gross=None, qty=1.0)[0]["unit_price"] == pytest.approx(100 / .9725 / .98)
    assert run(disc=None, gross=None)[0]["discount"] == 0


def test_unreadable_discount_is_reported():
    out, issues = run(disc="PROMO", gross=None)
    assert (out["discount"], issues) == (0, ["diskon tidak terbaca"])
    assert run(disc="100", gross=None)[1] == ["diskon tidak terbaca"]


def test_type():
    assert run()[0]["type"] == "I"
    assert run(dpp=-100.0, vat=-11.0, qty=-2.0, gross=-110.0)[0]["type"] == "R"
    assert run(dpp=0.0, vat=0.0)[0]["type"] == "B"
