"""Turn the dashboard numbers into one HTML page that needs no server and no internet."""
from calendar import month_name
from html import escape
from pathlib import Path
from string import Template

import pandas as pd

from dashboard.metrics import ASSUMED_VAT, NAME_AS_CUSTOMER, distributor, products, quality, return_rate, units

TEMPLATE = Path(__file__).with_name("template.html")


# every number is written with thousands separators: a long digit run could equal a real code in the leak check
def _pct(rate):
    if rate == 0:
        return "0%"
    return "&lt;0.1%" if 0 < rate < 0.0005 else f"{rate:.1%}"


def _rupiah(value):
    return f"Rp {value:,.0f}"


def _weight(grams):
    return f"{grams // 1000} kg" if grams % 1000 == 0 else f"{grams} g"


def _bar(share, kind):
    return f'<span class="track"><span class="bar {kind}" style="width:{max(share, 0):.1%}"></span></span>'


def _row(head, *cells):
    return f'<tr><th scope="row">{head}</th>' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _count(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


def _codes(codes):
    codes = list(codes)
    return " and ".join([", ".join(codes[:-1]), codes[-1]]) if len(codes) > 1 else "".join(codes)


def _product_rows(table):
    parts = []
    for grams, group in table.groupby("weight_gram"):
        parts.append(f'<tbody><tr class="group"><th scope="rowgroup" colspan="5">{_weight(grams)}</th></tr>')
        for p in group.itertuples():
            rate = "not recorded" if pd.isna(p.return_rate) else _pct(p.return_rate)
            parts.append(_row(escape(p.flavor.capitalize()), f"{_bar(p.share, 'sold')} {_pct(p.share)}",
                              f"{p.net_pcs:,}", p.distributors, rate))
        parts.append("</tbody>")
    return "\n".join(parts)


def _return_rows(details):
    found = [d for d in details if d["return_rate"] is not None]
    longest = max((d["return_rate"] for d in found), default=1)
    return "\n".join(_row(d["source"], escape(d["area"]),
                          f"{_bar(d['return_rate'] / longest, 'returned')} {_pct(d['return_rate'])}",
                          f"{d['units'].returned:,}") for d in found)


def _distributor(d):
    u = d["units"]
    none = "none recorded"
    returned = none if d["return_rate"] is None else f"- {_rupiah(d['dpp_returned'])}"
    discount = none if d["discount_rate"] is None else f"{_pct(d['discount_rate'])} of the price before discount"
    rate = none if d["return_rate"] is None else f"{_pct(d['return_rate'])} of units sold"
    top = "".join(_row(f"{escape(p.flavor.capitalize())} {_weight(p.weight_gram)}", f"{p.net_pcs:,}")
                  for p in d["top_products"].itertuples())
    notes = "".join(f"<li>{escape(n)}</li>" for n in d["notes"])
    return f"""<section data-source="{d['source']}" aria-labelledby="h-{d['source']}">
<h3 id="h-{d['source']}">{d['source']}, {escape(d['area'])}</h3>
<p>{_count(d['rows'], "row", "rows")}, {_count(d['customers'], "customer", "customers")}, \
{_count(d['salespeople'], "salesperson", "salespeople")}.</p>
<div class="split">
<div>
<table class="ledger">
<caption>Value before VAT (DPP) and after. These amounts are scaled by a secret factor. \
Do not compare them with another distributor's. Rounded to whole rupiah.</caption>
<tbody>
{_row("Sold", _rupiah(d['dpp_sold']))}
{_row("Returned", returned)}
<tr class="sum"><th scope="row">Net before VAT</th><td>{_rupiah(d['dpp_net'])}</td></tr>
{_row("VAT", _rupiah(d['vat']))}
<tr class="sum"><th scope="row">Net with VAT</th><td>{_rupiah(d['net'])}</td></tr>
</tbody>
</table>
</div>
<div>
<table class="ledger">
<caption>Best-selling products, in units after returns.</caption>
<tbody>
{top}
<tr class="sum"><th scope="row">All products, after returns</th><td>{u.net:,}</td></tr>
{_row("Units returned", rate)}
{_row("Discount", discount)}
</tbody>
</table>
</div>
</div>
{f'<ul class="notes">{notes}</ul>' if notes else ''}
</section>"""


def render(data) -> str:
    q, u, sales = quality(data), units(data.sales), data.sales
    sources = sorted(sales["source"].unique())
    details = [distributor(data, s) for s in sources]
    without = [d["source"] for d in details if d["return_rate"] is None]
    areas = {d["source"]: d["area"] for d in details}
    rate = return_rate(sales)
    checks = data.reconciliation.sort_values("source")
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        period=" and ".join(f"{month_name[m]} {y}" for y, m in sorted(set(zip(sales["year"], sales["month"])))),
        sources=q["sources"], matched=q["matched"],
        raw_rows=f"{q['raw_rows']:,}", dropped_rows=f"{q['dropped_rows']:,}", output_rows=f"{q['output_rows']:,}",
        max_difference=f"{q['max_difference']:.2f}",
        sold=f"{u.sold:,}", returned=f"{u.returned:,}", bonus=f"{u.bonus:,}", net=f"{u.net:,}",
        return_rate="not recorded" if rate is None else _pct(rate),
        recording=len(sources) - len(without),
        reasons="\n".join(_row(escape(k), f"{n:,}") for k, n in q["dropped_reasons"]),
        issues="\n".join(_row(escape(k), f"{n:,}", files) for k, n, files in q["issues"]),
        reconciliation="\n".join(
            _row(r.source, escape(areas.get(r.source, "")), f"{r.raw_rows:,}", f"{r.dropped_rows:,}",
                 f"{r.output_rows:,}", "Matches" if r.match else "<strong>Does not match</strong>")
            for r in checks.itertuples()),
        products=_product_rows(products(sales)),
        returns=_return_rows(details),
        without=f"{_codes(without)}: no returns recorded. Their files have no return rows, and the data cannot tell "
                "whether nothing came back or nobody wrote it down." if without else "",
        options="".join(f'<option value="{s}">{s}, {escape(areas[s])}</option>' for s in sources),
        distributors="\n".join(map(_distributor, details)),
        assumed_vat=_codes(ASSUMED_VAT), name_as_customer=_codes(NAME_AS_CUSTOMER),
        undelivered=f"{q['undelivered']:,}", cancelled=q["cancelled"],
        deductions=f"{int(sales['flavor'].isna().sum()):,}",
    )
