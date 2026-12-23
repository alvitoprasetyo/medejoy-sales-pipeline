import re
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from conftest import HEADER, KEY, SAMPLE, data_row

from anonymize.anonymize import (
    build_customers, build_master, classify, disc, money, pick_factor, pick_shift, shift_date, swap_cities, transform)
from anonymize.layouts import LAYOUTS, Layout, LayoutError, find_headers


def test_header_mismatch_reports_column_not_value():
    with pytest.raises(LayoutError) as e:
        find_headers(LAYOUTS["L20"], [["Tanggal", "RAHASIA"]])
    assert "kolom 1" in str(e.value) and "RAHASIA" not in str(e.value)


def test_customer_list_with_name_and_address_in_one_cell(faker):
    lay = LAYOUTS["L22"]
    sale = [None] * len(lay.header)
    sale[7], sale[9], sale[11], sale[13] = "TOKO QZX /JL ABC/", "P", 1, 5
    item = {"source": "D12", "layout": "L22", "file": "f", "code": "x", "principal_match": "", "customer_dist": "Uji"}
    tables = {"f": [("S", [[None] * len(lay.header)] * lay.header_row + [list(lay.header), sale])],
              "masterdata_customers.xlsx": [("jatim", [["DIST"], ["UJI", None, "TOKO QZX /JL ABC/", None, "NKA"],
                                                       ["UJI", None, "TOKO WVY /JL ABC/", None, "GT"]])]}
    _, *rows = build_customers(tables, [item], faker)
    assert [r[1:] for r in rows] == [[None, faker.name("TOKO QZX"), "NKA"]]


def test_missing_header_row_is_reported():
    with pytest.raises(LayoutError):
        find_headers(LAYOUTS["L16"], [["x"]])


def test_repeated_headers_are_all_found():
    layout = Layout(1, ("A", None, "B"), {0: "code"}, data_col=0)
    head = ["A", None, "B "]
    assert find_headers(layout, [[None] * 3, head, [1, 2, 3], head]) == [1, 3]


def test_unchecked_title_accepts_anything():
    layout = Layout(0, ("?", "B"), {1: "code"}, data_col=1)
    assert find_headers(layout, [["apa saja", "B"]]) == [0]


def test_file_without_header():
    assert find_headers(LAYOUTS["L21"], [["01-02-2020"]]) == []


@pytest.mark.parametrize("name", LAYOUTS)
def test_every_role_is_known_and_inside_header(name):
    layout = LAYOUTS[name]
    tables = [layout.roles] + ([layout.alt[1]] if layout.alt else [])
    for roles in tables:
        assert all(c < len(layout.header) for c in roles)
        for role in roles.values():
            assert set(layout.fields(role)) <= Layout.ROLES
    assert layout.data_col in layout.roles
    assert layout.roles[layout.date_col] == "date" or "{date}" in layout.roles[layout.date_col]
    assert set(layout.total_cols) <= set(layout.roles)


TITLE = ["PT ASLI 1-30 Sep 2020"] + [None] * 11


def run(ctx, data, layout=SAMPLE):
    return transform([TITLE, list(HEADER), *data], layout, ctx)


def col(rows, title):
    return [r[HEADER.index(title)] for r in rows]


def test_title_and_header(ctx):
    out, _ = run(ctx, [data_row(0)])
    assert out[0][0] == "CV. PALSU 01 Agu 2020 - 31 Agu 2020" and out[0][1:] == [None] * 11
    assert out[1] == list(HEADER)


def test_unlisted_column_is_blank(ctx):
    out, _ = run(ctx, [data_row(0), data_row(1)])
    assert col(out[2:], "KTP") == [None, None]


def test_known_columns_are_replaced(ctx):
    out, _ = run(ctx, [data_row(3)])
    row = dict(zip(HEADER, out[2]))
    assert row["Tgl"] == datetime(2020, 8, 7)
    assert row["Produk"] == "MEDEJOY KEJU 48X54 GR" and row["Principal"] == "MEDEJOY"
    assert row["Qty"] == 4 and row["Satuan"] == "PCS"
    assert not {row["Nota"], row["Kode"], row["Toko"]} & {"INV-0003", "C000", "TOKO CONTOH 0"}


def test_text_in_number_column_is_blank_and_counted(ctx):
    out, stats = run(ctx, [data_row(0, DPP="SUPPLIER ASLI", Qty="nyasar"), data_row(1, Qty=81234567890)])
    assert col(out[2:], "DPP")[0] is None and col(out[2:], "Qty") == [None, None]
    assert stats["teks di kolom angka"] == 3


def test_other_principal_and_whitespace_rows_dropped(ctx):
    data = [data_row(0), *[data_row(i, Principal="PT LAIN") for i in (1, 2)], *[[" "] * 12] * 3]
    out, stats = run(ctx, data)
    assert len(out) == 3 and stats["principal lain"] == 2 and stats["kosong"] == 3 and stats["data"] == 1


def test_really_empty_row_keeps_its_place(ctx):
    out, stats = run(ctx, [data_row(0), [None] * 12, data_row(1)])
    assert out[3] == [None] * 12 and stats["jarak"] == 1


def test_unknown_row_is_blanked_and_counted(ctx):
    out, stats = run(ctx, [data_row(0), ["Dicetak oleh BPK ASLI"] + [None] * 11])
    assert out[3] == [None] * 12 and stats["tidak dikenal"] == 1


def test_raw_rows_equal_kept_plus_dropped(ctx):
    data = [data_row(i, store=i % 40) for i in range(200)] + [[" "] * 12, [None] * 12, data_row(5, Principal="X")]
    out, stats = run(ctx, data)
    dropped = stats["kosong"] + stats["principal lain"] + stats["toko contoh"]
    assert len(out) + dropped == len(data) + 2
    assert stats["data"] + stats["toko contoh"] == 200


def test_vat_ratio(ctx):
    out, _ = run(ctx, [data_row(i, dpp=999 * i + 7) for i in range(100)])
    assert all(abs(v - d * 0.11) <= 1.2 for d, v in zip(col(out[2:], "DPP"), col(out[2:], "PPN")))


def test_total_row_matches_kept_rows(ctx):
    data = [data_row(i, store=i % 40, dpp=i * 10.25) for i in range(100)]
    total = [None] * 6 + [5050, None, 50737.5, 1, None, None]
    out, stats = run(ctx, data + [total])
    assert stats["toko contoh"] > 0 and stats["total"] == 1
    assert out[-1][6] == sum(col(out[2:-1], "Qty"))
    assert out[-1][8] == pytest.approx(sum(col(out[2:-1], "DPP")))


def test_sections_get_own_subtotals_and_grand_total(ctx):
    section = [None] * 11 + ["MEREKX KEJU 60 GR"]
    total = [None] * 6 + [1, None, None, None, None, None]
    data = [section, data_row(0), data_row(1), total, section, data_row(2), total, total]
    out, stats = run(ctx, data)
    assert out[2][11] == "MEDEJOY KEJU 54 GR" and stats["section"] == 2
    assert [r[6] for r in out[2:] if r[5] is None and r[11] is None] == [3, 3, 6]


def test_second_header_line_is_a_title_but_data_there_is_kept(ctx):
    layout = replace(SAMPLE, titles={**SAMPLE.titles, (1, 3): "NAMA"})
    sub = [None] * 3 + ["NAMA ASLI"] + [None] * 8
    out, stats = transform([TITLE, list(HEADER), sub, data_row(0)], layout, ctx)
    assert out[2] == [None] * 3 + ["NAMA"] + [None] * 8 and stats["judul"] == 3 and stats["tidak dikenal"] == 0
    _, stats = transform([TITLE, list(HEADER), data_row(0), data_row(1)], layout, ctx)
    assert stats["judul"] == 2 and stats["data"] == 2


def test_repeated_page_header_is_rewritten(ctx):
    out, stats = run(ctx, [data_row(0), TITLE, list(HEADER), data_row(1)])
    assert out[3] == out[0] and out[4] == out[1] and stats["judul"] == 4 and stats["tidak dikenal"] == 0


@pytest.mark.parametrize("value, want", [
    ("10%", "10%"), ("5,2000", "5,{2000}"), ("1500,2500.50", "{1500},{2500.50}"), ("2,56%", "2,56%"),
    ("#2000+5", "#{2000}+5"), (12, 12), (2.5, 2.5), ("teks", None), ("250%", "250%")])
def test_mixed_discount(ctx, value, want):
    if isinstance(want, str):
        want = re.sub(r"{(.+?)}", lambda m: f"{float(m[1]) * ctx.factor:.{len(m[1].partition('.')[2])}f}", want)
    assert disc(value, ctx) == want


def test_numeric_discount_above_100_is_rupiah(ctx):
    assert disc(-3000, ctx) == round(-3000 * ctx.factor)


def test_money_keeps_decimals_and_text_form(ctx):
    ctx = replace(ctx, factor=1.25)
    assert money(1001, ctx) == 1251 and isinstance(money(1001, ctx), int)
    assert money(10.52, ctx) == 13.15
    assert money("-1000,56", ctx) == "-1250,70"
    assert money("8.000", ctx) == "10.000"
    assert money("TOKO", ctx) is None


def test_store_dropped_with_all_its_rows_including_filled_down(ctx):
    data = []
    for i in range(100):
        data.append(data_row(i, store=i))
        data.append(data_row(i, store=i, Kode=None, Toko=None, Nota=None))
    out, stats = run(ctx, data)
    assert stats["toko contoh"] == 20 and stats["data"] == 180
    kode = col(out[2:], "Kode")
    assert all(a and b is None for a, b in zip(kode[::2], kode[1::2]))


def test_small_source_keeps_all_stores(ctx):
    _, stats = run(ctx, [data_row(i, store=i) for i in range(19)])
    assert stats["toko contoh"] == 0


def test_store_without_code_is_picked_by_name(ctx):
    layout = replace(SAMPLE, roles={c: r for c, r in SAMPLE.roles.items() if c != 2})
    _, stats = run(ctx, [data_row(i, store=i % 50) for i in range(100)], layout)
    assert stats["toko contoh"] == 10


def test_combined_cells(ctx):
    roles = {**SAMPLE.roles, 3: "{cust}\n{name}\n{addr}", 1: "{invoice}\n{date}"}
    layout = replace(SAMPLE, roles=roles, months="en")
    out, stats = run(ctx, [data_row(0, Toko="C001\nTOKO UJI\nJL ASLI 1", Nota="IN-1\n08/Sep/2020"),
                           data_row(1, Toko="TOKO UJI")], layout)
    first, second = col(out[2:], "Toko")
    assert first.split("\n")[1] == second and first.count("\n") == 2 and "ASLI" not in first
    assert col(out[2:], "Nota")[0].endswith("\n11/Aug/2020")
    assert stats["pola lain"] == 2


@pytest.mark.parametrize("text, months, want", [
    ("08-09-2020", "id", "11-08-2020"), ("08/09/2020", "id", "11/08/2020"), ("2020-09-08", "id", "2020-08-11"),
    ("08 Sep 2020", "id", "11 Agu 2020"), ("8 Sep 2020", "en", "11 Aug 2020"), ("bukan tanggal", "id", None)])
def test_text_dates(text, months, want):
    assert shift_date(text, timedelta(days=-28), months) == want


def test_dates_stay_in_one_month_and_keep_weekday():
    d = [datetime(2020, 9, 1), datetime(2020, 9, 30)]
    s = pick_shift(KEY, d)
    assert s.days % 7 == 0 and s.days < 0
    assert len({((x + s).year, (x + s).month) for x in d}) == 1


def test_shift_always_changes_the_month():
    d = datetime(2020, 9, 20)
    assert all((d + pick_shift(bytes([k]) * 32, [d])).replace(day=1) != datetime(2020, 9, 1) for k in range(150))


def test_factor_range():
    factors = [pick_factor(KEY, f"D{i:02d}") for i in range(500)]
    assert all(0.6 <= f <= 1.4 and not 0.95 < f < 1.05 for f in factors) and len(set(factors)) == 500


def test_no_distributor_keeps_its_city():
    rows = [("a", "xx", "KOTA 1", "D1"), ("b", "xx", "KOTA 1", "D1"), ("c", "xx", "KOTA 2", "D2"),
            ("d", "xx", "KOTA 3", "D2"), ("e", "yy", "KOTA 4", "D3"), ("f", "yy", "KOTA 5", "D3")]
    for k in range(30):
        got = swap_cities(bytes([k]) * 32, rows)
        assert all(got[code][0] != city for code, _, city, _ in rows)
        for area in ("xx", "yy"):
            mine = [r for r in rows if r[1] == area]
            assert sorted(got[r[0]] for r in mine) == sorted((r[2], r[3]) for r in mine)


def test_own_city_is_not_inside_the_new_city_or_district():
    rows = [("a", "xx", "SATU", "D1"), ("b", "xx", "DUA", "SATU RAYA"), ("c", "xx", "KAB SATU", "D3"),
            ("d", "xx", "TIGA", "D4"), ("e", "xx", "EMPAT", "D5")]
    for k in range(30):
        assert swap_cities(bytes([k]) * 32, rows)["a"] in [("TIGA", "D4"), ("EMPAT", "D5")]


def test_shifted_rows_use_alt_layout(ctx):
    out, _ = run(ctx, [data_row(0, Tgl=None, Qty=5000, PPN="NAMA SUPPLIER")])
    assert col(out[2:], "Qty") == [round(5000 * ctx.factor)] and col(out[2:], "PPN") == [None]


def test_unknown_words_are_collected_without_stopping_the_source(ctx):
    out, _ = run(ctx, [data_row(0, Produk="ANEH KEJU"), data_row(1, Satuan="LAIN")])
    assert ctx.faker.unknown == {"ANEH", "LAIN"} and len(out) == 4


def test_unexpected_type_in_text_column_is_blank(ctx):
    out, stats = run(ctx, [data_row(0, Kode=datetime(2020, 1, 1))])
    assert col(out[2:], "Kode") == [None] and stats["tipe tak terduga"] == 1


def test_master_tables(faker):
    tables = {
        "masterdata_distributor.xlsx": [("s", [
            ["area", "distributor", "kota", "sales district", "code"],
            ["X", "ASLI SATU", "KOTA 1", "DS 1", "aa"], ["X", "ASLI DUA", "KOTA 2", "DS 2", "bb"],
            ["X", "TANPA FILE", "KOTA 3", "DS 3", "cc"]])],
        "masterdata_products.xlsx": [("jateng", [
            ["product_id", "product_name", "packaging", "gramasi", "varian", "dbp", "a", "b", "c", "d", "e",
             "pcs_per_crt", "pack_per_crt", "pcs_per_pack"],
            ["K-60", "MEREKX CLT 60 GR", "PCS", "60 GR", "LATTE", 1, 2, 3, 4, 5, 6, 48, "-", None],
            ["P-60", "JUAL MEREKX KEJU 60 GR", "PCS", "60 GR", "KEJU", 1, 2, 3, 4, 5, 6, 48, 2, 24]])],
        "unique_nama_barang.xlsx": [("s", [
            ["a", "b", "VARIAN", "GRAMASI", "PRODUCT NAME", "PRODUCT ID"],
            ["MEREKX CLT 60 GR", None, "ROASTED", "54 GR", "MEDEJOY ROASTED 54 GR", "MJ-ROA-54"]])],
    }
    manifest = [dict(source="D01", code="aa", area="jateng"), dict(source="D02", code="BB", area="jateng")]
    out = build_master(tables, manifest, faker)
    head, *rows = out["distributor"]
    assert head == ["area", "distributor", "kota", "sales district", "code"]
    assert [(r[0], *r[2:]) for r in rows] == [("X", "KOTA 2", "DS 2", "D01"), ("X", "KOTA 1", "DS 1", "D02")]
    assert "ASLI" not in str(rows)
    head, normal, cut = out["products-jateng"]
    assert head == ["product_id", "product_name", "packaging", "gramasi", "varian",
                    "pcs_per_crt", "pack_per_crt", "pcs_per_pack"]
    assert normal == ["MJ-ROA-54", "MEDEJOY ROASTED 54 GR", "PCS", "54 GR", "ROASTED", 48, "-", None]
    assert cut[1:] == ["JUAL MEDEJOY KEJU 54 GR", "PCS", "54 GR", "KEJU", 48, 2, 24] and cut[0] != "P-60"


@pytest.mark.parametrize("value", [
    "0812.3456" + ".7890", "3301.0123" + ".4567.8901", "01.234.567" + ".8.901.000", 812345678])
def test_long_numbers_are_not_quantities(ctx, value):
    out, stats = run(ctx, [data_row(0, Qty=value)])
    assert col(out[2:], "Qty") == [None] and stats["teks di kolom angka"] == 1


def test_discount_with_dot_thousands_is_blank_not_passed(ctx):
    assert [disc(v, ctx) for v in ("2.500", "2.500+1.000", "1.500.000", "5+10.000")] == [None] * 4
    assert disc("2.5+3%", ctx) == "2.5+3%" and disc("0.125%", ctx) == "0.125%"


@pytest.mark.parametrize("name, cols", [
    ("L02", [30, 32, 34, 36]), ("L07", [9, 11, 14, 16]), ("L08", [9, 11, 13, 15]), ("L13", [23, 25, 27, 29]),
    ("L14", [23, 25, 27, 29, 31, 33, 35, 37]), ("L20", [10, 11, 12, 13, 14])])
def test_percent_columns_scale_a_stray_rupiah_amount(name, cols):
    assert {LAYOUTS[name].roles[c] for c in cols} == {"disc"}


def test_data_row_without_product_code_is_not_a_total(ctx):
    layout = replace(SAMPLE, data_col=2, ffill=(), section_col=None)
    total = [None] * 6 + [3, None, None, None, None, None]
    out, stats = run(ctx, [data_row(0), data_row(1), data_row(9, Kode=None), total], layout)
    assert stats["tidak dikenal"] == 1 and stats["total"] == 1
    assert out[4] == [None] * 12 and out[5][6] == 3


def test_classify_covers_every_row():
    total = [None] * 6 + [2, None, 2000, 220, None, None]
    other = data_row(2, Principal="PT LAIN")
    rows = [TITLE, list(HEADER), data_row(0), data_row(1), [" "] * 12, other, total, [None] * 12]
    kinds = classify(rows, SAMPLE, "principal kita")
    assert [k for k, _ in kinds] == [
        "judul", "judul", "data", "data", "kosong", "principal lain", "total", "jarak"]
