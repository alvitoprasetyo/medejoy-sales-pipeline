"""Load a data folder and split every raw row into data or dropped."""
import csv
import json
from dataclasses import dataclass
from pathlib import Path

from anonymize.anonymize import RunError, classify, guard, is_blank, is_number, store_key
from anonymize.excel_io import read_sheets
from anonymize.layouts import LAYOUTS
from anonymize.leak_check import clean
from pipeline.sources import number as value_in  # "number" is the row number here

REPEATED = "baris kembar"


@dataclass(frozen=True)
class Item:
    source: str
    area: str
    path: Path
    layout: str
    principal_match: str


@dataclass(frozen=True)
class Folder:
    items: list
    distributors: dict  # source -> distributor, city, sales_district, channels
    products: dict  # area -> product rows
    rules: dict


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
    """Read raw/, master/ and product_rules.json."""
    root = Path(root)
    with guard("manifest.csv"):
        with (root / "raw" / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
            manifest = [{k: v.strip() for k, v in r.items()} for r in csv.DictReader(f)]
        items = [Item(r["source"], r["area"], root / "raw" / r["file"], r["layout"], r["principal_match"])
                 for r in manifest]
    for item in items:
        if item.layout not in LAYOUTS:
            raise RunError(f"{item.source}: templat tidak dikenal")
        if LAYOUTS[item.layout].principal_col is not None and not item.principal_match:
            raise RunError(f"{item.source}: principal_match kosong")
    with guard("product_rules.json"):
        rules = json.loads((root / "product_rules.json").read_text(encoding="utf-8-sig"))
    with guard("masterdata distributor"):
        table = _records(read_sheets(root / "master" / "distributor.xlsx")[0][1])
        distributors = {clean(r["code"]): {"distributor": r["distributor"], "city": r["kota"],
                                           "sales_district": r["sales district"]} for r in table if r["code"]}
    with guard("masterdata customer"):
        channels = _channels(_records(read_sheets(root / "master" / "customers.xlsx")[0][1]))
        for shop in distributors.values():
            shop["channels"] = channels.get(shop["distributor"], {})
    with guard("masterdata produk"):
        products = {p.stem.removeprefix("products-"): [r for r in _records(read_sheets(p)[0][1])
                                                       if not is_blank(r["product_name"])]
                    for p in sorted((root / "master").glob("products-*.xlsx"))}
    for item in items:
        if item.source not in distributors:
            raise RunError(f"{item.source}: tidak ada di masterdata distributor")
    return Folder(items, distributors, products, rules)


def _channels(records):
    """Return distributor -> {("number", code) or ("name", store): channel}. The first line of a customer counts."""
    out = {}
    for r in records:
        if is_blank(r["channel"]):
            continue
        channel = "MTI" if clean(r["channel"]) == "MTI 2" else clean(r["channel"])
        known = out.setdefault(r["distributor"], {})
        if not is_blank(r["customer_number"]):
            known.setdefault(("number", clean(r["customer_number"])), channel)
        if not is_blank(r["customer_name"]):
            known.setdefault(("name", store_key(r["customer_name"])), channel)
    return out


def _records(rows):
    head = [str(v or "").strip().lower() for v in rows[0]]
    return [dict(zip(head, row)) for row in rows[1:]]


def read_source(item):
    layout = LAYOUTS[item.layout]
    with guard(item.source):
        width = len(layout.header)  # Excel leaves out empty columns at the right edge
        rows = [[*r, *[None] * (width - len(r))] for r in read_sheets(item.path)[0][1]]
        data, dropped, above = [], [], {}
        # a unit column holding money marks the second column order; the marker column is blank in this data
        alt_cols = [c for c, r in layout.alt[1].items() if (layout.roles.get(c), r) == ("word", "money")] if layout.alt else []
        for number, (cells, (kind, _)) in enumerate(zip(rows, classify(rows, layout, item.principal_match)), 1):
            if kind != "data":
                reason = "kosong" if kind == "jarak" else kind
                if kind == "tidak dikenal" and any(value_in(cells[c]) for c, r in layout.roles.items() if r == "money"):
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
