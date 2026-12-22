"""Load a data folder and split every raw row into data or dropped."""
import csv
import json
from dataclasses import dataclass
from pathlib import Path

from anonymize.anonymize import RunError, classify, guard, is_blank, is_number
from anonymize.excel_io import read_sheets
from anonymize.layouts import LAYOUTS
from anonymize.leak_check import clean

PRODUCT_FIELDS = ("product_id", "product_name", "packaging", "gramasi", "varian", "pcs_per_crt", "pcs_per_pack")


@dataclass(frozen=True)
class Item:
    source: str
    area: str
    path: Path
    layout: str
    principal_match: str
    code: str  # key in the distributor table


@dataclass(frozen=True)
class Folder:
    items: list
    distributors: dict  # code -> distributor, city, sales_district
    products: dict  # area -> product rows
    rules: dict
    private: bool


@dataclass(frozen=True)
class Row:
    number: int  # row number in the raw file, from 1
    cells: list
    alt: bool  # uses the second column order of its layout


@dataclass(frozen=True)
class Dropped:
    number: int
    reason: str
    value: float = 0.0  # in the value column of its layout


@dataclass(frozen=True)
class Source:
    data: list
    dropped: list
    rows: list  # raw cells, for the reconciliation


def load_folder(root):
    """Read a public folder (raw/, master/) or the private one (manifest.csv, mentah/, masterdata_*)."""
    root = Path(root)
    private = not (root / "raw" / "manifest.csv").exists()
    with guard("manifest.csv"):
        with (root / ("" if private else "raw") / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
            manifest = [{k: v.strip() for k, v in r.items()} for r in csv.DictReader(f)]
        items = [Item(r["source"], r["area"],
                      root / ("mentah/" + r["file"].split("-")[0] if private else "raw") / r["file"],
                      r["layout"], r["principal_match"], clean(r["code" if private else "source"])) for r in manifest]
    for item in items:
        if item.layout not in LAYOUTS:
            raise RunError(f"{item.source}: templat tidak dikenal")
        if LAYOUTS[item.layout].principal_col is not None and not item.principal_match:
            raise RunError(f"{item.source}: principal_match kosong")
    with guard("product_rules.json"):
        rules = json.loads((root / "product_rules.json").read_text(encoding="utf-8-sig"))
    with guard("masterdata distributor"):
        table = _records(read_sheets(root / ("masterdata_distributor.xlsx" if private else "master/distributor.xlsx"))[0][1])
        distributors = {clean(r["code"]): {"distributor": r["distributor"], "city": r["kota"],
                                           "sales_district": r["sales district"]} for r in table if r["code"]}
    with guard("masterdata produk"):
        if private:
            sheets = [(name.strip().lower(), rows) for name, rows in read_sheets(root / "masterdata_products.xlsx")]
        else:
            sheets = [(p.stem.removeprefix("products-"), read_sheets(p)[0][1])
                      for p in sorted((root / "master").glob("products-*.xlsx"))]
        products = {area: [{k: r[k] for k in PRODUCT_FIELDS} for r in _records(rows) if not is_blank(r["product_name"])]
                    for area, rows in sorted(sheets)}
    for item in items:
        if item.code not in distributors:
            raise RunError(f"{item.source}: tidak ada di masterdata distributor")
    return Folder(items, distributors, products, rules, private)


def _records(rows):
    head = [str(v or "").strip().lower() for v in rows[0]]
    return [dict(zip(head, row)) for row in rows[1:]]


def read_source(item):
    layout = LAYOUTS[item.layout]
    with guard(item.source):
        width = len(layout.header)  # Excel leaves out empty columns at the right edge
        rows = [[*r, *[None] * (width - len(r))] for r in read_sheets(item.path)[0][1]]
        data, dropped, above = [], [], {}
        # a unit column holding money marks the second column order; the marker column is blank in the public data
        alt_cols = [c for c, r in layout.alt[1].items() if (layout.roles.get(c), r) == ("word", "money")] if layout.alt else []
        for number, (cells, (kind, _)) in enumerate(zip(rows, classify(rows, layout, item.principal_match)), 1):
            if kind != "data":
                reason = "kosong" if kind == "jarak" else kind
                if kind == "tidak dikenal" and any(_has_value(cells[c]) for c, r in layout.roles.items() if r == "money"):
                    reason = "tidak dikenal, ada nilai uang"
                dropped.append(Dropped(number, reason))
                continue
            cells = list(cells)
            for c in layout.ffill:
                if is_blank(cells[c]):
                    cells[c] = above.get(c)
                above[c] = cells[c]
            data.append(Row(number, cells, any(is_number(cells[c]) for c in alt_cols)))
    return Source(data, dropped, rows)


def _has_value(v):
    return is_number(v) and v != 0
