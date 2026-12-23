"""Prove that nothing got lost or changed between the raw files and the output."""
from collections import Counter
from dataclasses import dataclass

import pandas as pd

from pipeline.read import REPEATED
from pipeline.sources import SOURCE_VALUE, VAT, value_of

ROW_TOLERANCE = 0.01  # rupiah
SOURCE_TOLERANCE = 1  # rupiah


@dataclass(frozen=True)
class SourceResult:
    source: str
    layout: str
    rows: list  # output rows
    numbers: list  # raw row number of every output row
    dropped: list
    raw_rows: int
    raw: float  # sum of the value column over all raw rows
    total: float | None  # total line written in the file itself
    issues: list  # (kind, example, raw row number)


@dataclass(frozen=True)
class Report:
    reconciliation: pd.DataFrame
    issues: pd.DataFrame
    ok: bool


def raw_value(source, layout):
    """Add up the raw value column, independent of how the rows were classified."""
    alt = {r.number for r in source.data if r.alt}
    return sum(value_of(cells, layout, n in alt) for n, cells in enumerate(source.rows, 1))


def check(results):
    lines, found, failed = [], [], set()
    for res in results:
        line, problems, reported = _check_source(res)
        lines.append(line)
        failed |= {(res.source, kind) for kind, *_ in problems}
        found += [(kind, res.source, example, n) for kind, example, n in [*problems, *reported, *res.issues]]
    issues = pd.DataFrame(found, columns=["issue", "source", "example", "row"])
    issues = (issues.groupby(["issue", "source", "example"], sort=True)["row"].agg(first_row="min", rows="size")
              .reset_index())
    return Report(pd.DataFrame(lines), issues, not failed)


def _check_source(res):
    """Return the reconciliation line, the failures and the things only worth reporting."""
    frame = pd.DataFrame(res.rows, columns=res.rows[0].keys() if res.rows else ["dpp", "net_price"])
    frame["row"] = res.numbers
    failed, reported = [], []

    def note(target, kind, mask):
        target.extend((kind, "", n) for n in frame.loc[mask, "row"])

    if frame.empty:
        failed.append(("tidak ada baris hasil", "", 0))
    else:
        money = frame[["qty", "unit_price", "discount", "dpp", "vat", "net_price", "qty_pcs"]].astype(float)
        qty, price = money["qty"], money["unit_price"].fillna(0)
        # "not <=" instead of ">": a blank amount must fail too
        note(failed, "qty x harga - diskon tidak sama dengan DPP",
             ~((qty * price - money["discount"] - money["dpp"]).abs() <= ROW_TOLERANCE))
        note(failed, "DPP + PPN tidak sama dengan net",
             ~((money["dpp"] + money["vat"] - money["net_price"]).abs() <= ROW_TOLERANCE))
        note(reported, "PPN bukan 0 atau 11%", (money["vat"] != 0) & (
            (money["vat"] - VAT * money["dpp"]).abs() > (money["dpp"].abs() / 1000).clip(lower=2)))
        per_pcs = (qty * price / money["qty_pcs"]).where((money["qty_pcs"] > 0) & (price > 0))
        median = per_pcs.groupby(frame["product_name"]).transform("median")
        far = (per_pcs > 3 * median) | (per_pcs < median / 3)
        reported.extend(("harga per pcs jauh dari median", f"{price:.2f} per pcs, median {middle:.2f}", n)
                        for price, middle, n in zip(per_pcs[far], median[far], frame["row"][far]))

    output = frame["net_price" if SOURCE_VALUE[res.layout].with_vat else "dpp"].astype(float).sum()
    dropped = sum(d.value for d in res.dropped)
    if res.raw_rows != len(res.rows) + len(res.dropped):
        failed.append(("jumlah baris tidak cocok", "", 0))
    difference = res.raw - output - dropped
    if not abs(difference) <= SOURCE_TOLERANCE:
        failed.append(("total nilai tidak cocok", "", 0))
    repeated = sum(d.value for d in res.dropped if d.reason == REPEATED)  # the file's own total includes them
    if res.total is not None and not abs(res.total - output - repeated) <= SOURCE_TOLERANCE:
        failed.append(("baris total di file tidak cocok", "", 0))
    for d in res.dropped:
        if d.reason == "tidak dikenal, ada nilai uang":
            failed.append(("baris tidak dikenal memuat nilai uang", "", d.number))
        elif d.reason == "tidak dikenal":
            reported.append(("baris tidak dikenal", "", d.number))
    reasons = Counter(d.reason for d in res.dropped)
    line = {"source": res.source, "raw_rows": res.raw_rows, "output_rows": len(res.rows),
            "dropped_rows": len(res.dropped), "dropped_reasons": "; ".join(f"{k}: {v}" for k, v in sorted(reasons.items())),
            "raw_value": round(res.raw, 2), "output_value": round(output, 2), "dropped_value": round(dropped, 2),
            "difference": round(difference, 2), "match": not failed}
    return line, failed, reported
