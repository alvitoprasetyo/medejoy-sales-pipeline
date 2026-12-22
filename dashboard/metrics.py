"""Numbers for the dashboard, read from the files the pipeline wrote. No pipeline rule is repeated here."""
from pathlib import Path
from typing import NamedTuple

import pandas as pd

VAT_NOTE = "Prices are assumed to include 11% VAT. The source file has no column that confirms it."
STORE_NOTE = "The file has no customer code, so customers are identified by store name. Stores that share a name count as one."
ASSUMED_VAT = ("D03", "D05", "D10", "D11", "D12", "D17", "D20", "D23", "D28")
NAME_AS_CUSTOMER = ("D12", "D16", "D28")
UNDELIVERED = "belum Terkirim, tetap dihitung"

# the quality report is written in Indonesian; a text without a translation is shown as it is
REASONS = {
    "judul": "Titles and headers",
    "kosong": "Blank rows",
    "total": "Total lines",
    "section": "Section labels",
    "qty dan nilai nol": "Zero quantity and zero value",
}
ISSUES = {
    "baris kembar": "Identical rows, kept",
    UNDELIVERED: "Not yet delivered, still counted",
    "harga per pcs jauh dari median": "Unit price far from the median",
    "nama salesman kosong": "Missing salesperson name",
    "net berbeda dari kolom net di file": "Net amount differs from the file's own net column",
}


class Data(NamedTuple):
    sales: pd.DataFrame
    reconciliation: pd.DataFrame
    dropped: pd.DataFrame
    issues: pd.DataFrame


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
    return Data(sales, *(pd.read_csv(output / "quality" / f"{name}.csv")
                         for name in ("reconciliation", "dropped_rows", "issues")))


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


def _notes(data, source):
    late = data.issues[(data.issues["issue"] == UNDELIVERED) & (data.issues["source"] == source)]["rows"].sum()
    return [text for applies, text in (
        (source in ASSUMED_VAT, VAT_NOTE),
        (source in NAME_AS_CUSTOMER, STORE_NOTE),
        (late, f"{late:,} rows were not yet delivered or were cancelled. They are counted as sales."),
    ) if applies]


def distributor(data: Data, source: str) -> dict:
    rows = data.sales[data.sales["source"] == source]
    sold, returned = rows[rows["type"] == "I"], rows[rows["type"] == "R"]
    discount = float(sold["discount"].sum())
    dpp_sold = float(sold["dpp"].sum())
    return {
        "source": source,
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
