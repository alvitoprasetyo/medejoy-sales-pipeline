"""Run one source through every step."""
from anonymize.anonymize import RunError, guard, is_blank
from anonymize.layouts import LAYOUTS
from pipeline.check import SourceResult, raw_value
from pipeline.enrich import enrich
from pipeline.read import Dropped, read_source
from pipeline.sources import number, standardize, value_of

FILE_PCS = {"L02": 25, "L20": 7}  # columns that already hold the quantity in pieces
FILE_NET = {"L05": 58}


def try_source(item, matcher, distributors):
    """Return the error instead of raising it, so that one run names every broken source."""
    try:
        return run_source(item, matcher, distributors)
    except RunError as e:
        return e


def run_source(item, matcher, distributors):
    """Turn one raw file into output rows, dropped rows and issues."""
    source = read_source(item)
    layout, rows, numbers, dropped, issues, seen = LAYOUTS[item.layout], [], [], [], [], set()
    own_columns = [c for c in layout.roles if (layout.header[c] or "").strip(". ").upper() != "NO"]
    for d in source.dropped:
        dropped.append(Dropped(d.number, d.reason, value_of(source.rows[d.number - 1], item.layout)))
    errors = []
    for raw in source.data:
        try:
            with guard(f"{item.source} baris {raw.number}"):
                rec = standardize(raw, item.layout)
                if isinstance(rec, str):
                    dropped.append(Dropped(raw.number, rec, value_of(raw.cells, item.layout, raw.alt)))
                    continue
                row, found = enrich(rec, item, matcher, distributors)
        except RunError as e:
            errors.append(str(e) if str(e).startswith(item.source) else f"{item.source} {e}")
            continue
        key = tuple(str(raw.cells[c]) for c in own_columns)
        if key in seen:
            found.append(("baris kembar", ""))
        seen.add(key)
        if rec["status"]:
            found.append(("belum Terkirim, tetap dihitung", rec["status"]))
        if is_blank(rec["salesman_name"]):
            found.append(("nama salesman kosong", ""))
        if item.layout in FILE_PCS and number(raw.cells[FILE_PCS[item.layout]]) != row["qty_pcs"]:
            found.append(("qty_pcs berbeda dari kolom pcs di file", ""))
        if item.layout in FILE_NET and abs((number(raw.cells[FILE_NET[item.layout]]) or 0) - row["net_price"]) > 1:
            found.append(("net berbeda dari kolom net di file", ""))
        rows.append(row)
        numbers.append(raw.number)
        issues += [(kind, example, raw.number) for kind, example in found]
    if errors:
        raise RunError(errors[0] + (f" (dan {len(errors) - 1} baris lain)" if len(errors) > 1 else ""))
    totals = [d.value for d in dropped if d.reason == "total" and d.value]  # the last one is the grand total
    return SourceResult(item.source, item.layout, rows, numbers, sorted(dropped, key=lambda d: d.number),
                        len(source.rows), raw_value(source, item.layout), totals[-1] if totals else None, issues)
