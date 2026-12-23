"""Shared fixtures. All data here is made up."""
import json
from datetime import datetime, timedelta

import pytest

from anonymize.anonymize import Context, Faker, pick_factor
from anonymize.excel_io import write_tab, write_xlsx
from anonymize.layouts import LAYOUTS, Layout
from anonymize.leak_check import Index

KEY = b"k" * 32
PRIVATE = {
    "words": {"MEREKX": "MEDEJOY", "LATTE": "ROASTED", "CLT": "RSTD", "GREEN TEA": "SALTED",
              "KEJU": "=", "PCS": "=", "CTN": "=", "JUAL": "="},
    "weights": {"60": "54", "30": "24", "20": "12", "2000": "1000"},
    "counts": [6, 10, 20, 48],
    "strict": ["MEREKX"],
}


@pytest.fixture
def faker():
    return Faker(KEY, Index({}), PRIVATE)


HEADER = ("Tgl", "Nota", "Kode", "Toko", "Principal", "Produk", "Qty", "Satuan", "DPP", "PPN", "Disc", "KTP")
ROLES = {0: "date", 1: "invoice", 2: "cust", 3: "name", 4: "principal", 5: "product", 6: "num",
         7: "word", 8: "money", 9: "money", 10: "disc"}
SAMPLE = Layout(
    1, HEADER, ROLES, data_col=5, date_col=0, titles={(-1, 0): "{distributor} {period}"},
    total_cols=(6, 8, 9), ffill=(1, 2, 3), principal_col=4, section_col=11,
    alt=(0, {c: r for c, r in ROLES.items() if c != 9} | {6: "money"}))
OURS = "PT PRINCIPAL KITA"


def data_row(i, store=0, dpp=1000, **changes):
    row = [datetime(2020, 9, 1 + i % 28), f"INV-{i:04d}", f"C{store:03d}", f"TOKO CONTOH {store}", OURS,
           "MEREKX KEJU 48X60 GR", i + 1, "PCS", dpp, round(dpp * 0.11), 10, "RAHASIA KTP"]
    for col, value in changes.items():
        row[HEADER.index(col)] = value
    return row


@pytest.fixture
def ctx(faker):
    return Context(faker=faker, factor=pick_factor(KEY, "D01"), shift=timedelta(days=-28), distributor="CV. PALSU",
                   principal_match="principal kita", drop_rate=0.1, source="D01", month=datetime(2020, 8, 1))


STORES = ["TOKO SATU UJI", "WARUNG DUA UJI", "SUMBER TIGA UJI"]


def _l20_row(i, source):
    return [datetime(2020, 9, 1 + i % 28), f"INV{source}{i:05d}", f"{source}00{i % 3}", STORES[i % 3], "SALES CONTOH",
            f"BRG{i % 5:04d}", "MEREKX CLT 48X60 GR", i + 1, i + 1, "PCS", 5, 0, 0, 0, 0, 1500, 12000 + i,
            "KATEGORI ASLI", "KECAMATAN ASLI", f"KOTA {source}"]


@pytest.fixture
def private(tmp_path):
    """A complete private folder with three small made-up sources."""
    folder = tmp_path / "private"
    raw = folder / "mentah" / "jateng"
    raw.mkdir(parents=True)
    head = list(LAYOUTS["L20"].header)
    write_xlsx(raw / "jateng-1-aaa.xlsx", "Data AAA", [head] + [_l20_row(i, "A") for i in range(40)])
    write_xlsx(raw / "jateng-1-bbb.xlsx", "Sheet1", [head] + [_l20_row(i, "B") for i in range(40)])
    write_tab(raw / "jateng-1-ccc.xls", [
        [f"{1 + i % 28:02d}-09-2020", f"C{i % 3:05d}", STORES[i % 3], f"JL. CONTOH ASLI NO.{i}", "KOTA C", None,
         f"{i:07d}/N/09/2020/C", "MRK60C", "MEREKX CLT 60GR (6X10)/48 PCS", "PT PRINCIPAL ASLI", "PCS", "2.00",
         "15000.00", "0.0000", None, "30000.00", "3300.00", "33300.00", "SALES LAIN"] for i in range(30)])
    write_xlsx(folder / "masterdata_distributor.xlsx", "Sheet1", [
        ["area", "distributor", "kota", "sales district", "code"],
        *[["Jawa Tengah", f"PT. {n} MAKMUR UJI", f"KOTA {c}", "DISTRIK SAMA", c * 3]
          for n, c in zip(("ALFA", "BETA", "GAMA"), "abc")]])
    write_xlsx(folder / "masterdata_products.xlsx", "jateng", [
        ["product_id", "product_name", "packaging", "gramasi", "varian", *"abcdef", "pcs_per_crt", "pack_per_crt",
         "pcs_per_pack"],
        ["MRK-60", "MEREKX CLT 60 GR", "PCS", "60 GR", "LATTE", 1, 2, 3, 4, 5, 6, 48, "-", "-"]])
    head = ["DIST", "CUSTOMER NUMBER", "CUSTOMER NAME", "ALAMAT OUTLET", "CHANNEL"]
    write_xlsx(folder / "masterdata_customers.xlsx", "jateng", [
        head, ["ALFA UJI", "A000", STORES[0], "JL ASLI", "MTI 2"], ["ALFA UJI", "A999", STORES[1], "JL ASLI", "NKA"],
        ["ALFA UJI", "A998", "TOKO SEPI UJI", "JL ASLI", "GT"], ["BETA UJI", "B000", STORES[0], None, "RAHASIA"],
        ["GAMA UJI", None, STORES[2], None, "GT"]])
    write_xlsx(folder / "unique_nama_barang.xlsx", "Sheet1", [
        ["a", "b", "VARIAN", "GRAMASI", "PRODUCT NAME", "PRODUCT ID"],
        ["MEREKX CLT 60 GR", None, "ROASTED", "54 GR", "MEDEJOY ROASTED 54 GR", "MJ-ROA-54"]])
    (folder / "private_words.json").write_text(json.dumps(PRIVATE), encoding="utf8")
    (folder / "manifest.csv").write_text(
        "source,file,area,code,layout,principal_match,customer_dist\n"
        "D01,jateng-1-aaa.xlsx,jateng,aaa,L20,,ALFA UJI\nD02,jateng-1-bbb.xlsx,jateng,bbb,L20,,BETA UJI\n"
        "D03,jateng-1-ccc.xls,jateng,ccc,L21,,Gama Uji\n", encoding="utf8")
    return folder


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    (folder / "code").mkdir(parents=True)
    (folder / "README.md").write_text("Pipeline data penjualan.\n", encoding="utf8")
    (folder / "code" / "run.py").write_text("x = 1\n", encoding="utf8")
    return folder
