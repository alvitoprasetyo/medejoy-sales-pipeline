"""Turn the dashboard numbers into one HTML page that needs no server and no internet.

The texts are Indonesian. Numbers and months are still written the English way here: english.py makes both pages from this one."""
import json
from calendar import month_name
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template

import pandas as pd
from openpyxl.utils import get_column_letter

from dashboard.metrics import (FOCUS_WEIGHT, NEW_STORE, REACH_TARGET, REVENUE_TARGETS, channels, cube,
                               distributor, far_prices, new_stores, outlets, output_row, products, quality, return_rate, units)

TEMPLATE = Path(__file__).with_name("template.html")

# what makes each previewed file hard to read, checked by hand against data/raw
QUIRKS = {
    "D12": ("Toko dan alamat dalam satu sel", (
        "Ada empat baris judul di atas header.",
        "Setiap kolom kedua kosong. Pratinjau ini tidak menampilkannya.",
        "Tanggalnya berupa teks, dan nilainya sudah termasuk pajak.")),
    "D02": ("Satu header, 42 kolom", (
        "Penjualan dan retur tercampur, dibedakan oleh kata JUAL atau RETUR.",
        "Jumlah, isi kemasan, dan satuan ada di kolom terpisah.",
        "Pajak punya kolom sendiri. Di file lain pajak tersembunyi di dalam total.")),
    "D30": ("Header tersebar di tiga baris", (
        "Tiap kelompok dibuka baris nama produk dan ditutup subtotal.",
        "Jumlah muncul tiga kali: dalam pcs, pak, dan karton.",
        "Retur ditulis dalam kurung di satu kolom dan dengan minus di kolom lain.")),
    "D10": ("Retur terlihat seperti penjualan", (
        "Jumlah retur juga positif. Hanya TOTAL yang menjadi negatif.",
        "Header memakai singkatan seperti NMBRG dan SAT.",
        "Satu nama produk memuat dua ukuran: 1000 dan 6X20X24GR.")),
}
TRACED = ("D12", 6)  # the raw row the page follows from file to table
FINAL_ROWS = (TRACED, ("D12", 7), ("D02", 2), ("D02", 3), ("D30", 9), ("D30", 12), ("D10", 5), ("D10", 6))


# every number is written with thousands separators: a long digit run could equal a real code in the leak check
def _pct(rate):
    if rate == 0:
        return "0%"
    return "&lt;0.1%" if 0 < rate < 0.0005 else f"{rate:.1%}"


def _rupiah(value):
    return f"Rp {value:,.0f}"


def _short(value):
    """Rupiah short enough for a headline. The page script has the same rule."""
    for size, word in ((1e9, "billion"), (1e6, "million")):
        if abs(value) >= size:
            return f"Rp {value / size:,.2f} {word}"
    return _rupiah(value)


def _weight(grams):
    return f"{grams // 1000} kg" if grams % 1000 == 0 else f"{grams} g"


def _bar(share):
    return f'<span class="track"><span class="bar" style="width:{min(max(share, 0), 1):.1%}"></span></span>'


def _row(head, *cells, attrs=""):
    return f'<tr{attrs}><th scope="row">{head}</th>' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _codes(codes):
    codes = list(codes)
    return " and ".join([", ".join(codes[:-1]), codes[-1]]) if len(codes) > 1 else "".join(codes)


def _product_rows(table):
    parts = []
    for grams, group in table.groupby("weight_gram"):
        parts.append(f'<tbody data-weight="{grams}"><tr class="group"><th scope="rowgroup" colspan="5">{_weight(grams)}</th></tr>')
        for p in group.itertuples():
            rate = "tidak tercatat" if pd.isna(p.return_rate) else _pct(p.return_rate)
            parts.append(_row(escape(p.flavor.capitalize()), f"{_bar(p.share)} <span>{_pct(p.share)}</span>",
                              f"{p.net_pcs:,}", p.distributors, rate, attrs=f' data-flavor="{escape(p.flavor)}"'))
        parts.append("</tbody>")
    return "\n".join(parts)


def _billion(value):
    return f"Rp {value / 1e9:g} billion"


def _flag(met):
    return f'<span class="flag {"met" if met else "below"}">{"Tercapai" if met else "Belum tercapai"}</span>'


def _goal_bar(value, goal):
    scale = max(value, goal)
    return (f'<span class="track goal"><span class="bar" style="width:{max(value, 0) / scale:.1%}"></span>'
            f'<span class="mark" style="left:{goal / scale:.1%}"></span></span>')


def _area_goals(sales):
    values = sales.groupby("area")["dpp"].sum()
    return "\n".join(f"""<li data-goal="{area}"><h4>{area} {_flag(values[area] >= goal)}</h4>
<strong class="value">{_short(values[area])}</strong>
{_goal_bar(values[area], goal)}
<p class="small quiet versus">{_pct(values[area] / goal)} dari target {_billion(goal)}</p></li>"""
                     for area, goal in REVENUE_TARGETS.items() if area in values)


def _chart(sales, key, label=str, ranked=True):
    """One bar per value of a column, in units after returns."""
    pcs = sales[sales["flavor"].notna()].groupby(key)["qty_pcs"].sum()
    if ranked:
        pcs = pcs.sort_values(ascending=False)
    longest, whole = max(pcs.max(), 1), pcs.sum()
    return "\n".join(_row(escape(label(k)), _bar(n / longest), f"{n:,}", _pct(n / whole if whole else 0),
                          attrs=f' data-key="{escape(str(k))}"') for k, n in pcs.items())


def _new_stores(sales):
    found = new_stores(sales)
    return "\n".join((*(_row(escape(area), f"{n:,}", f"{pcs:,}", attrs=f' data-new="{escape(area)}"') for area, n, pcs in found),
                      '<tr class="sum" id="new-total"><th scope="row">Semua area</th>'
                      f"<td>{sum(n for _, n, _ in found):,}</td><td>{sum(pcs for *_, pcs in found):,}</td></tr>"))


def _return_rows(details):
    found = sorted((d for d in details if d["return_rate"] is not None), key=lambda d: -d["return_rate"])
    longest = max((d["return_rate"] for d in found), default=1)
    return "\n".join(_row(escape(d["name"]), escape(d["area"]),
                          f"{_bar(d['return_rate'] / longest)} <span>{_pct(d['return_rate'])}</span>",
                          f"{d['units'].returned:,}", attrs=f' data-returns="{d["source"]}"') for d in found)


def _cell(v):
    """A value the way Excel would show it."""
    if v is None or v == "" or pd.isna(v):
        return ""
    if isinstance(v, datetime):
        return f"{v:%Y-%m-%d}"
    if isinstance(v, (int, float)):
        return f"{v:,.2f}".removesuffix(".00")
    return escape(str(v).strip())


def _cells(values):
    return "".join(f'<td class="num">{_cell(v)}</td>' if isinstance(v, (int, float)) else f'<td translate="no">{_cell(v)}</td>' if isinstance(v, str) else f"<td>{_cell(v)}</td>"
                   for v in values)


def _preview(p, name):
    title, quirks = QUIRKS[p.source]
    rows, previous = [], None
    for number, cells in p.rows:
        if previous and number != previous + 1:
            rows.append(f'<tr class="gap"><th scope="row">...</th><td colspan="{len(p.columns)}"></td></tr>')
        mark = ' class="traced"' if (p.source, number) == TRACED else ""
        rows.append(f'<tr{mark}><th scope="row">{number}</th>{_cells(cells)}</tr>')
        previous = number
    letters = "".join(f'<th scope="col">{get_column_letter(c + 1)}</th>' for c in p.columns)
    return f"""<div class="file card" id="file-{p.source}">
<p class="file-name"><strong>{escape(name)}</strong> <span>{escape(p.file)}</span> <span>{p.height:,} baris, {p.width} kolom</span>
<span class="lock"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">\
<path d="M3 7h10v7H3zM5 7V5a3 3 0 0 1 6 0v2"/></svg>Dianonimkan</span></p>
<div class="scroll" tabindex="0" role="region" aria-label="Pratinjau {escape(p.file)}">
<table class="sheet"><thead><tr><th scope="col"><span class="sr">Baris</span></th>{letters}</tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
</div>
<div class="quirks"><h3>{title}</h3><ul>{"".join(f"<li>{q}</li>" for q in quirks)}</ul></div>
</div>"""


def _final_table(data):
    if not data.previews:
        return ""
    columns = [c for c in data.sales.columns if c != "source"]
    rows = []
    for source, number in FINAL_ROWS:
        row = output_row(data, source, number)
        mark = ' class="traced"' if (source, number) == TRACED else ""
        cells = "".join(f"<td>{row[c]}</td>" if c in ("year", "month", "weight_gram") else _cells([row[c]])
                        for c in columns)
        rows.append(f'<tr{mark}><th scope="row">{escape(row["distributor"])} baris {number}</th>{cells}</tr>')
    head = "".join(f'<th scope="col" translate="no">{c}</th>' for c in columns)
    return (f'<table class="sheet"><thead><tr><th scope="col">Baris mentah</th>{head}</tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody></table>")


def _trace(data):
    """Texts for the one row the page follows. Empty without raw files, as in the small test tables."""
    if not data.previews:
        return dict.fromkeys("raw_date raw_store raw_product raw_qty raw_total date customer dpp vat net product code "
                             "flavor weight pcs".split(), "")
    source, number = TRACED
    _, date, _, store, product, qty, total = next(
        cells for p in data.previews if p.source == source for n, cells in p.rows if n == number)
    row = output_row(data, source, number)
    return {"raw_date": _cell(date), "raw_store": _cell(store), "raw_product": _cell(product), "raw_qty": _cell(qty),
            "raw_total": _cell(total),             "date": row["date"], "customer": row["customer_number"], "dpp": _cell(row["dpp"]), "vat": _cell(row["vat"]),
            "net": _cell(row["net_price"]), "product": escape(row["product_name"]), "code": row["product_code"],
            "flavor": row["flavor"], "weight": _weight(row["weight_gram"]), "pcs": f"{row['qty_pcs']:,}"}


def _far_prices(data):
    found = far_prices(data)
    if not found:
        return ""
    rows = "\n".join(_row(f"{escape(row['distributor'])} baris {number}", escape(row["product_name"]), f"{_cell(row['qty'])} {row['uom']}",
                          f"{price:,.0f}", f"{median:,.0f}", f"{price / median:.1f} kali") for row, number, price, median in found)
    return f"""<div class="far">
<h4>Apa arti "harga satuan jauh dari median"?</h4>
<p>Median adalah harga tengah per pcs dari satu produk di satu file. Baris ditandai kalau harganya lebih dari 3 kali lebih tinggi atau lebih rendah. \
Penyebab umumnya harga karton tercatat untuk satu pak, atau salah ketik.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Baris dengan harga jauh dari median">
<table>
<thead><tr><th scope="col">Baris mentah</th><th scope="col">Produk</th><th scope="col">Jumlah</th><th scope="col">Rupiah per pcs</th>\
<th scope="col">Median</th><th scope="col">Selisih</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
</div>
</div>"""


def _json(sales):
    """Data for the filters. Numbers keep their separators, and "<" cannot close the script."""
    data = {s: {**d, "deductions": f"{d['deductions']:,}", "rows": [[w, f, *(None if n is None else f"{n:,}" for n in counts), channel]
                                                                       for w, f, *counts, channel in d["rows"]]}
            for s, d in cube(sales).items()}
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def _file_picker(previews, names):
    return "".join(f'<label><input type="radio" name="file" value="{p.source}"{" checked" if i == 0 else ""}>'
                   f'<span><strong>{escape(names[p.source])}</strong> {QUIRKS[p.source][0]}</span></label>' for i, p in enumerate(previews))


def _options(values):
    return "".join(f'<option value="{escape(str(v))}">{escape(text)}</option>' for v, text in values)


def _distributor(d):
    u = d["units"]
    none = "tidak tercatat"
    returned = none if d["return_rate"] is None else f"- {_rupiah(d['dpp_returned'])}"
    discount = none if d["discount_rate"] is None else f"{_pct(d['discount_rate'])} dari harga sebelum diskon"
    rate = none if d["return_rate"] is None else f"{_pct(d['return_rate'])} dari pcs terjual"
    top = "".join(_row(f"{escape(p.flavor.capitalize())} {_weight(p.weight_gram)}", f"{p.net_pcs:,}")
                  for p in d["top_products"].itertuples())
    notes = "".join(f"<li>{escape(n)}</li>" for n in d["notes"])
    return f"""<section data-source="{d['source']}" aria-labelledby="h-{d['source']}">
<h3 id="h-{d['source']}">{escape(d['name'])}, {escape(d['area'])}</h3>
<p>{d['rows']:,} baris, {d['customers']:,} pelanggan, {d['salespeople']:,} salesman.</p>
<div class="split">
<div>
<table class="ledger">
<caption>Semua kemasan dan rasa. Nilai sebelum PPN (DPP) dan sesudahnya. Nilai ini dikalikan faktor rahasia, \
jadi jangan dibandingkan dengan distributor lain. Dibulatkan ke rupiah penuh.</caption>
<tbody>
{_row("Terjual", _rupiah(d['dpp_sold']))}
{_row("Diretur", returned)}
<tr class="sum"><th scope="row">Bersih sebelum PPN</th><td>{_rupiah(d['dpp_net'])}</td></tr>
{_row("PPN", _rupiah(d['vat']))}
<tr class="sum"><th scope="row">Bersih dengan PPN</th><td>{_rupiah(d['net'])}</td></tr>
</tbody>
</table>
</div>
<div>
<table class="ledger">
<caption>Produk terlaris, dalam pcs setelah retur.</caption>
<tbody>
{top}
<tr class="sum"><th scope="row">Semua produk, setelah retur</th><td>{u.net:,}</td></tr>
{_row("Pcs diretur", rate)}
{_row("Diskon", discount)}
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
    without = [d["name"] for d in details if d["return_rate"] is None]
    areas = {d["source"]: d["area"] for d in details}
    names = {d["source"]: d["name"] for d in details}
    rate = return_rate(sales)
    active, focus = outlets(sales)
    revenue, reach = float(sales["dpp"].sum()), focus / active if active else 0
    goal = sum(REVENUE_TARGETS.values())
    highest = max((d["return_rate"] for d in details if d["return_rate"] is not None), default=0)
    checks = data.reconciliation.sort_values("source")
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        period=" and ".join(f"{month_name[m]} {y}" for y, m in sorted(set(zip(sales["year"], sales["month"])))),
        sources=q["sources"], matched=q["matched"],
        raw_rows=f"{q['raw_rows']:,}", dropped_rows=f"{q['dropped_rows']:,}", output_rows=f"{q['output_rows']:,}",
        max_difference=f"{q['max_difference']:.2f}",
        sold=f"{u.sold:,}", returned=f"{u.returned:,}", bonus=f"{u.bonus:,}", net=f"{u.net:,}",
        return_rate="tidak tercatat" if rate is None else _pct(rate),
        reasons="\n".join(_row(escape(k), f"{n:,}") for k, n in q["dropped_reasons"]),
        issues="\n".join(_row(escape(k), f"{n:,}", files) for k, n, files in q["issues"]),
        far_prices=_far_prices(data),
        channels="\n".join(_row("Outlet baru" if name == NEW_STORE else escape(name), f"{customers:,}", f"{n:,}")
                           for name, customers, n in channels(sales)),
        reconciliation="\n".join(
            _row(escape(names.get(r.source, r.source)), escape(areas.get(r.source, "")), f"{r.raw_rows:,}", f"{r.dropped_rows:,}",
                 f"{r.output_rows:,}", "Cocok" if r.match else "<strong>Tidak cocok</strong>")
            for r in checks.itertuples()),
        previews="\n".join(_preview(p, names[p.source]) for p in data.previews),
        file_picker=_file_picker(data.previews, names),
        traced=escape(names.get(TRACED[0], "")), small_pack=escape(names.get("D30", "")),
        final=_final_table(data), columns=len(sales.columns) - 1,
        **{f"t_{k}": v for k, v in _trace(data).items()},
        revenue=_short(revenue), revenue_goal=_billion(goal), revenue_bar=_goal_bar(revenue, goal),
        revenue_flag=_flag(revenue >= goal), revenue_part=_pct(revenue / goal),
        area_goals=_area_goals(sales), goals=json.dumps({a: v / 1e9 for a, v in REVENUE_TARGETS.items()}),
        reach_goal=f"{REACH_TARGET * 100:g}", reach_flag=_flag(reach >= REACH_TARGET),
        average=f"{(rate or 0) / (highest or 1):.4f}",
        active=f"{active:,}", focus=f"{focus:,}",
        focus_weight=FOCUS_WEIGHT, reach=_pct(reach),
        by_source=_chart(sales, "source", lambda s: f"{names[s]} {areas[s]}"), by_area=_chart(sales, "area"),
        by_weight=_chart(sales, "weight_gram", _weight, ranked=False), by_flavor=_chart(sales, "flavor", str.capitalize),
        by_channel=_chart(sales, "channel", lambda c: "Outlet baru" if c == NEW_STORE else c),
        new_stores=_new_stores(sales), new_store=NEW_STORE,
        products=_product_rows(products(sales)),
        cube=_json(sales),
        areas=_options((a, a) for a in sorted(sales["area"].unique())),
        weights=_options((w, _weight(w)) for w in sorted(sales.loc[sales["flavor"].notna(), "weight_gram"].unique())),
        flavors=_options((f, f.capitalize()) for f in sorted(sales["flavor"].dropna().unique())),
        returns=_return_rows(details),
        without=f"{_codes(without)}: tidak ada retur yang tercatat. " if without else "",
        options="".join(f'<option value="{s}" data-area="{escape(areas[s])}">{escape(names[s])}, {escape(areas[s])}</option>' for s in sources),
        distributors="\n".join(map(_distributor, details)),
    )
