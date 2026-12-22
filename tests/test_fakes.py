import re

import pytest
from conftest import KEY, PRIVATE

from anonymize.anonymize import Faker, UnknownWord
from anonymize.layouts import Layout
from anonymize.leak_check import Index, collect


def test_same_store_same_name_even_with_phone(faker):
    assert faker.name("Toko Uji (081234" + "567890)") == faker.name("TOKO  UJI")


def test_different_stores_get_different_names(faker):
    assert len({faker.name(f"TOKO {i}") for i in range(3000)}) == 3000


def test_names_depend_on_the_key():
    a, b = (Faker(k, Index({}), PRIVATE).name("TOKO UJI") for k in (b"a" * 32, b"b" * 32))
    assert a != b


def test_address_is_replaced_whole(faker):
    out = faker.addr("JL UJI 5 HP 0812" + "34567890 BPK CONTOH")
    assert not re.search("UJI|CONTOH|0812", out)


def test_code_keeps_pattern_and_is_unique(faker):
    out = [faker.code(f"A-{i:03d}/X", "D01") for i in range(500)]
    assert len(set(out)) == 500 and all(re.fullmatch(r"[A-Z]-\d{3}/[A-Z]", o) for o in out)


def test_code_differs_per_scope_and_keeps_number_type(faker):
    assert faker.code("AB12345", "D01") != faker.code("AB12345", "D02")
    out = faker.code(1234567, "D01")
    assert isinstance(out, int) and len(str(out)) == 7


def test_16_digit_code_is_not_a_ktp(faker):
    assert faker.code("1234567890" + "123456", "D01").startswith("99")


def test_fake_never_equals_real():
    free = "Q7"
    real = [f"{a}{d}" for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for d in range(10)]
    real.remove(free)
    faker = Faker(KEY, Index({"texts": real}), PRIVATE)
    assert faker.code("B3", "D01") == free


def test_full_code_space_grows_instead_of_looping_forever(faker):
    out = {faker.code(str(i), "D01") for i in range(10)} | {faker.code("x", "D01")}
    faker2 = Faker(KEY, Index({"texts": list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}), PRIVATE)
    assert len(out) == 11 and len(faker2.code("B", "D01")) == 2


def test_product_replaces_brand_flavor_weight_keeps_counts(faker):
    assert faker.product("MEREKX CLT 48X60 GR") == "MEDEJOY RSTD 48X54 GR"
    assert faker.product("MEREKX GREEN TEA 6X6X30GR") == "MEDEJOY SALTED 6X6X24GR"
    assert faker.product("MEREKX KEJU 10X20") == "MEDEJOY KEJU 10X20"  # 20 = count, not weight


def test_product_weight_variants(faker):
    assert faker.product("Merekx-Latte 2 KG") == "MEDEJOY-ROASTED 1 KG"
    assert faker.product("MEREKX KEJU 60") == "MEDEJOY KEJU 54"
    assert faker.product("MEREKX KEJU 60GRX48") == "MEDEJOY KEJU 54GRX48"


def test_unknown_number_is_collected(faker):
    with pytest.raises(UnknownWord):
        faker.product("MEREKX KEJU 77")
    assert faker.unknown == {"77"}


def test_unlisted_weight_is_unknown(faker):
    with pytest.raises(UnknownWord):
        faker.product("MEREKX KEJU 48X90 GR")


def test_unknown_product_word_is_collected_not_passed(faker):
    with pytest.raises(UnknownWord) as e:
        faker.product("MERKX KOPI 60GR")
    assert "MERKX" not in str(e.value) and faker.unknown == {"MERKX", "KOPI"}


def test_unknown_unit_word_stops(faker):
    assert faker.word("Pcs") == "Pcs"
    with pytest.raises(UnknownWord):
        faker.word("Toko Uji")


# built from pieces, so leak_check does not flag this file
@pytest.mark.parametrize("text", [
    "hub 0812-" + "3456-7890", "62812" + "34567890", "+62 812 " + "3456 7890.",
    "33010123" + "45678901", "01.234.567" + ".8-901.000", "01234567" + "8901000",
    "0812.3456" + ".7890", "3301.0123" + ".4567.8901", "3301 0123" + " 4567 8901", "01.234.567" + ".8.901.000"])
def test_patterns(text):
    assert Index({}).find(text, cell=False)


@pytest.mark.parametrize("text", ["99010123" + "45678901", "10.0812" + "345678", "2020-08-12", "125000",
                                  "08-09-2020", "0.8123456789", "62.8123456789", "01-08-2020 - 31-08-2020"])
def test_patterns_ignore_other_numbers(text):
    assert Index({}).find(text, cell=True) == []


INDEX = Index({
    "strict": ["MEREKX"], "flavors": ["LATTE"], "weights": ["60"],
    "texts": ["Toko Rahasia Uji", "AB12345", "SUMBER", "xy", "7/XX/2020"],
})


@pytest.mark.parametrize("text, in_repo, in_cell", [
    ("beli merekx!", 1, 1), ("MEREKXY", 0, 0),
    ("susu latte", 0, 1), ("48X60 GR", 0, 1), ("60X10", 0, 0),
    ("di TOKO  RAHASIA-UJI baru", 1, 1), ("toko rahasia", 0, 0),
    ('x = "ab12345"', 1, 1), ("AB123456", 0, 0), ("7/xx/2020", 1, 1),
    ("sumber", 0, 1), ("C1 - Sumber", 0, 1), ("sumber data", 0, 0), ("XY", 0, 1),
    ("A\nXY\nB", 0, 1), ("N/XY", 0, 1),
])
def test_index_rules(text, in_repo, in_cell):
    assert bool(INDEX.find(text, cell=False)) == bool(in_repo)
    assert bool(INDEX.find(text, cell=True)) == bool(in_cell)


def test_find_returns_kinds_not_values():
    assert not any("RAHASIA" in k.upper() for k in INDEX.find("Toko Rahasia Uji", cell=True))


HEAD = ["CABANG", "Tanggal", "Kode", "Toko", "Qty", "Rahasia Header"]


def _collect(public=(), cell=None, words=()):
    layout = Layout(0, ("CABANG", "Tanggal", "Kode", "Toko", "Qty", "?"),
                    {1: "date", 2: "cust", 3: "name", 4: "num"}, data_col=2, date_col=1)
    rows = [HEAD,
            ["KOTA UJI", "01 Sep 2020", 5501, "Toko Uji - Pasar Contoh (081234" + "567890)", "12 PCS", "MINI MARKET"],
            ["KOTA UJI", "02 Sep 2020", "X12", "SUMBER", "nyasar disini", 1000000],
            [cell, None, None, None, None, None]]
    tables = {
        "jateng-uji.xlsx": [("Sheet1", rows), ("Stok Gudang", [["BARIS SHEET LAIN"]])],
        "masterdata_distributor.xlsx": [("s", [
            ["area", "distributor", "kota", "sales district", "code"],
            ["JAWA", "CONTOH MAKMUR. CV (KOTA UJI)", "KOTA UJI", "DISTRIK UJI", "ujx"]])],
        "masterdata_products.xlsx": [("jateng", [["product_id", "varian"], ["P-UJI-60", "KEJU"]])],
        "unique_nama_barang.xlsx": [("s", [["a", "b", "VARIAN"], ["MEREKX KEJU SATU", "MEREKX DUA", "NAMA PALSU"]])],
    }
    manifest = [dict(source="D01", file="jateng-uji.xlsx", area="jateng", code="ujx", layout="T")]
    return collect(manifest, tables, {**PRIVATE, "public": public, "words": {**PRIVATE["words"], **dict(words)}},
                   {"T": layout})


def test_collect_takes_listed_and_unlisted_text():
    index = Index(_collect())
    for text in ["toko uji", "PASAR CONTOH", "mini market", "nyasar disini", "BARIS SHEET LAIN", "Stok Gudang",
                 "Rahasia Header", "jateng-uji.xlsx", "jateng-uji", "ujx", "SUMBER", "5501", "X12",
                 "contoh makmur", "MEREKX DUA", "P-UJI-60", "latte", "60 GR"]:
        assert index.find(text, cell=True), text


def test_collect_leaves_public_text_alone():
    index = Index(_collect())
    for text in ["CABANG", "Toko", "12 PCS", "KEJU", "KEJU 10X20", "01 Sep 2020", "1000000", "NAMA PALSU",
                 "KOTA UJI", "DISTRIK UJI", "JAWA", "jateng"]:
        assert index.find(text, cell=True) == [], text


@pytest.mark.parametrize("cell, public", [
    ("KD_BARANG", "KD BARANG"), ("(JATENG)", "jateng"), ("Product Name", "product_name")])
def test_collect_ignores_other_spellings_of_public_titles(cell, public):
    assert Index(_collect(public=["kd barang"], cell=cell)).find(public, cell=True) == []


def test_replaced_number_is_not_searched_as_a_flavor():
    index = Index(_collect(words={"2500": "3000"}))
    assert index.find("2500 PCS", cell=True) == [] and index.find("LATTE", cell=True)


def test_collect_keeps_places_per_source():
    assert _collect()["own"] == {"D01": {"city": "KOTA UJI", "district": "DISTRIK UJI"}}


def test_numbers_can_be_reviewed_like_words():
    words = {**PRIVATE["words"], "2500": "3000", "77": "="}
    faker = Faker(KEY, Index({}), {**PRIVATE, "words": words})
    assert faker.product("KEJU @2500 77") == "KEJU @3000 77"
    with pytest.raises(UnknownWord):
        faker.product("KEJU 250048")  # not 2500 followed by 48


def test_collect_leaves_replacement_words_and_reviewed_phrases_alone():
    index = Index(_collect(public=["mini market"], cell="RSTD KEJU"))
    assert index.find("MEDEJOY RSTD KEJU 54 GR", cell=True) == [] and index.find("mini market", cell=True) == []


def test_collect_leaves_parts_and_spellings_of_places_alone():
    index = Index(_collect(cell="KOTA. UJI"))
    assert index.find("KOTA UJI", cell=True) == []
    index = Index(_collect(cell="DISTRIK"))
    assert index.find("DISTRIK", cell=True) == []
