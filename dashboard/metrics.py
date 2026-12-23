"""Numbers for the dashboard, read from the files the pipeline wrote. No pipeline rule is repeated here."""
import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from anonymize.excel_io import read_sheets

VAT_NOTE = "Harga dianggap sudah termasuk PPN 11%. File sumbernya tidak punya kolom yang memastikannya."
STORE_NOTE = "File ini tidak punya kode pelanggan, jadi pelanggan dikenali dari nama toko. Toko dengan nama sama dihitung satu."
ASSUMED_VAT = ("D03", "D05", "D10", "D11", "D12", "D17", "D20", "D23", "D28")
NAME_AS_CUSTOMER = ("D12", "D16", "D28")
FOCUS_WEIGHT = 54  # the pack size whose reach is a headline number
REVENUE_TARGETS = {"Balnus": 3e9, "Jateng": 4e9, "Jatim": 5e9}  # rupiah before VAT
REACH_TARGET = 0.50  # share of active outlets that buy the focus pack size
UNDELIVERED = "belum Terkirim, tetap dihitung"
FAR_PRICE = "harga per pcs jauh dari median"
NEW_STORE = "kosong"  # the channel of a customer that is not in the customer list

# clearer names for the words in the quality report; a word that is not listed is shown as it is
REASONS = {
    "judul": "Judul dan header",
    "kosong": "Baris kosong",
    "total": "Baris total",
    "section": "Label bagian",
    "baris kembar": "Baris kembar",
    "qty dan nilai nol": "Jumlah dan nilai nol",
}
ISSUES = {
    UNDELIVERED: "Belum terkirim, tetap dihitung",
    FAR_PRICE: "Harga satuan jauh dari median",
    "satuan diubah ke karton karena harganya": "Satuan diubah ke karton, karena harganya harga karton",
    "nama salesman kosong": "Nama salesman kosong",
}


# raw rows and columns shown on the page, counted as in the sheet: rows from 1, columns from 0.
# Columns with long codes are left out: a long digit run could equal a real code in the leak check.
PREVIEWS = {
    "D12": ((1, 2, 3, 4, 5, 6, 7, 8), (0, 3, 5, 7, 9, 11, 13)),
    "D02": ((1, 2, 3, 4, 5, 6), (2, 7, 10, 17, 21, 23, 24, 39, 40)),
    "D30": ((5, 6, 7, 8, 9, 10, 12, 26), (1, 5, 9, 13, 15, 17, 19, 21, 25, 29)),
    "D10": ((1, 2, 3, 4, 5, 6, 7), (0, 3, 5, 8, 9, 10, 11, 13, 35)),
}


class Preview(NamedTuple):
    source: str
    file: str
    height: int
    width: int
    columns: tuple
    rows: list  # (row number, cells)


class Data(NamedTuple):
    sales: pd.DataFrame
    reconciliation: pd.DataFrame
    dropped: pd.DataFrame
    issues: pd.DataFrame
    previews: tuple = ()


class Units(NamedTuple):
    sold: int
    returned: int
    bonus: int
    net: int


def load(root: Path) -> Data:
    output = root / "output"
    sales = pd.read_csv(output / "sales-all.csv", dtype={"customer_number": str}, low_memory=False,
                        keep_default_na=False, na_values=[""])  # a store may be called "NA"
    manifest = pd.read_csv(root / "raw" / "manifest.csv")
    sales["source"] = sales["distributor"].map(dict(zip(manifest["distributor"], manifest["source"])))
    if sales["source"].isna().any():
        raise ValueError("sales-all.csv has a distributor that is not in raw/manifest.csv")
    unknown = int((sales["flavor"].isna() & (sales["qty"] != 0)).sum())  # a price deduction has quantity 0
    if unknown:
        raise ValueError(f"{unknown:,} {'row has' if unknown == 1 else 'rows have'} an unknown product. See data/output/quality/issues.csv, "
                         'complete data/master or data/product_rules.json and run "python -m pipeline" again.')
    raw = sorted((r for r in manifest.itertuples() if r.source in PREVIEWS), key=lambda r: list(PREVIEWS).index(r.source))
    return Data(sales, *(pd.read_csv(output / "quality" / f"{name}.csv")
                         for name in ("reconciliation", "dropped_rows", "issues")),
                previews=tuple(_preview(root / "raw" / r.file, r.source) for r in raw))


def _preview(path, source):
    numbers, columns = PREVIEWS[source]
    rows = read_sheets(path)[0][1]
    return Preview(source, path.name, len(rows), max(map(len, rows)), columns,
                   [(n, [rows[n - 1][c] if c < len(rows[n - 1]) else None for c in columns]) for n in numbers])


def output_row(data, source, number):
    """The sales row that came out of one raw row. The pipeline keeps the order of the file."""
    dropped = data.dropped[data.dropped["source"] == source]["row"]
    return data.sales[data.sales["source"] == source].iloc[number - 1 - int((dropped < number).sum())]


def far_prices(data) -> list:
    """(sales row, first raw row, price per piece, median) of every row the pipeline flagged."""
    found = data.issues[data.issues["issue"] == FAR_PRICE]
    return [(output_row(data, i.source, i.first_row), i.first_row, *map(float, re.findall(r"[\d.]+", i.example)))
            for i in found.itertuples()]


def channels(sales) -> list:
    """(channel, customers, rows), new stores last. Codes are only unique per distributor."""
    table = sales.groupby("channel").apply(
        lambda rows: (rows.groupby(["source", "customer_number"]).ngroups, len(rows)), include_groups=False)
    return sorted(((name, *counts) for name, counts in table.items()), key=lambda c: (c[0] == NEW_STORE, -c[1]))


def new_stores(sales) -> list:
    """(area, new stores, their units after returns). A store that only returned goods counts too."""
    rows = sales[sales["channel"] == NEW_STORE].groupby("area")
    return [(area, r.groupby(["source", "customer_number"]).ngroups, int(r["qty_pcs"].sum())) for area, r in rows]


def units(sales) -> Units:
    by_type = sales.groupby("type")["qty_pcs"].sum()
    sold, returned, bonus = (int(by_type.get(t, 0)) for t in "IRB")
    return Units(sold, -returned, bonus, int(sales["qty_pcs"].sum()))


def _recording_returns(sales):
    """Rows of the distributors whose file has returns; for the others 0% would be a guess."""
    return sales[sales["source"].isin(sales.loc[sales["type"] == "R", "source"])]


def return_rate(sales) -> float | None:
    u = units(_recording_returns(sales))
    return u.returned / u.sold if u.sold else None


def products(sales) -> pd.DataFrame:
    """One line per weight and flavor. Deduction rows have no flavor and no units, so groupby leaves them out."""
    keys = ["weight_gram", "flavor"]
    sold = sales[sales["type"] == "I"]
    known = _recording_returns(sales)
    table = pd.DataFrame({
        "net_pcs": sales.groupby(keys)["qty_pcs"].sum(),
        "distributors": sold.groupby(keys)["source"].nunique(),
        "sold": known[known["type"] == "I"].groupby(keys)["qty_pcs"].sum(),
        "returned": -known[known["type"] == "R"].groupby(keys)["qty_pcs"].sum(),
    })
    table["distributors"] = table["distributors"].fillna(0).astype(int)
    table["share"] = table["net_pcs"] / table.groupby("weight_gram")["net_pcs"].transform("sum")
    table["return_rate"] = table["returned"].fillna(0) / table["sold"]
    table = table.reset_index().sort_values(["weight_gram", "net_pcs"], ascending=[True, False], ignore_index=True)
    return table[[*keys, "net_pcs", "share", "distributors", "return_rate"]]


def outlets(sales) -> tuple[int, int]:
    """(outlets that bought anything, outlets that bought the focus pack size). Codes are only unique per distributor."""
    bought = sales[(sales["type"] == "I") & sales["flavor"].notna()]
    return tuple(int(rows.groupby(["source", "customer_number"]).ngroups)
                 for rows in (bought, bought[bought["weight_gram"] == FOCUS_WEIGHT]))


def cube(sales) -> dict:
    """What the filters need, per distributor. sold is None where the product was only returned.
    rows has one line per weight, flavor and channel. new holds the row positions of each new store.
    outlets counts the outlets behind each set of products bought (as row positions), so no outlet is named.
    deductions is the value of rows without a product."""
    result, keys = {}, ["weight_gram", "flavor", "channel"]
    for source, rows in sales.groupby("source"):
        by_type = rows.pivot_table(index=keys, columns="type", values="qty_pcs", aggfunc="sum")
        by_type = by_type.reindex(columns=list("IRB"))
        dpp = rows.groupby(keys)["dpp"].sum()
        place = {product: i for i, product in enumerate(by_type.index)}
        bought = rows[(rows["type"] == "I") & rows["flavor"].notna()]
        baskets = Counter(tuple(sorted({place[p] for p in zip(*(b[k] for k in keys))}))
                          for _, b in bought.groupby("customer_number"))
        new = rows[rows["channel"] == NEW_STORE].groupby("customer_number")
        result[source] = {
            "name": rows["distributor"].iloc[0], "area": rows["area"].iloc[0], "records": bool((rows["type"] == "R").any()),
            "rows": [(int(p.Index[0]), p.Index[1], None if pd.isna(p.I) else int(p.I),
                      0 if pd.isna(p.R) else int(-p.R), 0 if pd.isna(p.B) else int(p.B),
                      round(dpp[p.Index]), p.Index[2]) for p in by_type.itertuples()],
            "outlets": sorted(baskets.items()),
            "new": [sorted({place[p] for p in zip(*(b[k] for k in keys)) if p in place}) for _, b in new],
            "deductions": round(rows.loc[rows["flavor"].isna(), "dpp"].sum())}
    return result


def _notes(data, source):
    late = data.issues[(data.issues["issue"] == UNDELIVERED) & (data.issues["source"] == source)]["rows"].sum()
    return [text for applies, text in (
        (source in ASSUMED_VAT, VAT_NOTE),
        (source in NAME_AS_CUSTOMER, STORE_NOTE),
        (late, f"{late:,} baris belum terkirim atau dibatalkan. Semuanya tetap dihitung sebagai penjualan."),
    ) if applies]


def distributor(data: Data, source: str) -> dict:
    rows = data.sales[data.sales["source"] == source]
    sold, returned = rows[rows["type"] == "I"], rows[rows["type"] == "R"]
    discount = float(sold["discount"].sum())
    dpp_sold = float(sold["dpp"].sum())
    return {
        "source": source,
        "name": rows["distributor"].iloc[0],
        "area": rows["area"].iloc[0],
        "rows": len(rows),
        "customers": rows["customer_number"].nunique(),
        "salespeople": rows["salesman_name"].nunique(),
        "units": units(rows),
        "return_rate": return_rate(rows),
        "dpp_sold": dpp_sold,
        "dpp_returned": -float(returned["dpp"].sum()),
        "dpp_net": float(rows["dpp"].sum()),
        "vat": float(rows["vat"].sum()),
        "net": float(rows["net_price"].sum()),
        "discount": discount,
        "discount_rate": discount / (dpp_sold + discount) if discount >= 1 else None,
        "top_products": products(rows).nlargest(5, "net_pcs"),
        "notes": _notes(data, source),
    }


def quality(data: Data) -> dict:
    r = data.reconciliation
    reasons = data.dropped["reason"].value_counts()
    late = data.issues[data.issues["issue"] == UNDELIVERED]
    issues = data.issues.groupby("issue").agg(rows=("rows", "sum"), sources=("source", "nunique"))
    return {
        "sources": len(r),
        "matched": int(r["match"].sum()),
        "raw_rows": int(r["raw_rows"].sum()),
        "output_rows": int(r["output_rows"].sum()),
        "dropped_rows": int(r["dropped_rows"].sum()),
        "max_difference": float(r["difference"].abs().max()),
        "undelivered": int(late["rows"].sum()),
        "cancelled": int(late.loc[late["example"] == "Batal Kirim", "rows"].sum()),
        "dropped_reasons": [(REASONS.get(k, k), int(n)) for k, n in reasons.items()],
        "issues": [(ISSUES.get(i.Index, i.Index), int(i.rows), int(i.sources))
                   for i in issues.sort_values("rows", ascending=False).itertuples()],
    }
