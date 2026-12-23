"""The dashboard page: what it says, what it must not say, and the command that writes it."""
import csv
import json
import re
import shutil
from pathlib import Path

import pytest
from test_dashboard_metrics import data, sale

from anonymize.anonymize import DISTRIBUTORS
from anonymize.leak_check import PATTERNS
from dashboard.__main__ import main
from dashboard.english import english, indonesian, untranslated
from dashboard.metrics import (ASSUMED_VAT, FOCUS_WEIGHT, NAME_AS_CUSTOMER, REACH_TARGET, REVENUE_TARGETS, distributor, load,
                               new_stores, outlets, output_row, products, quality, units)
from dashboard.render import FINAL_ROWS
from dashboard.render import render as render_page

REPO = Path(__file__).resolve().parents[1]
SOURCES = [f"D{n:02d}" for n in range(1, 32)]
SECTION = re.compile(r'<section data-source="(D\d\d)".*?</section>', re.S)


def render(numbers):
    """The English page, which most tests read."""
    return english(render_page(numbers))


def sale_in_april(*args, **changes):
    return sale(*args, **changes) | {"year": 2025, "month": 4}


@pytest.fixture(scope="module")
def repo_data():
    return load(REPO / "data")


@pytest.fixture(scope="module")
def source_page(repo_data):
    return render_page(repo_data)


@pytest.fixture(scope="module")
def page(source_page):
    return english(source_page)


@pytest.fixture(scope="module")
def other(source_page):
    return indonesian(source_page)


@pytest.fixture(scope="module")
def sections(page):
    return {m[1]: m[0] for m in SECTION.finditer(page)}


def test_page_shows_the_csv_numbers(page):
    for text in ("6,392,261", "6,495,437", "103,218", "61,077", "60,279", "798", "31 of 31", "2.7%", "April 2025",
                 "1,128"):
        assert text in page, text


def test_every_distributor_shows_its_own_amounts(repo_data, sections):
    assert list(sections) == SOURCES
    for source, html in sections.items():
        d = distributor(repo_data, source)
        for value in (d["dpp_sold"], d["dpp_net"], d["vat"], d["net"]):
            assert f"Rp {value:,.0f}" in html, source
        assert f"{d['units'].net:,}" in html
        assert "Do not compare them with another distributor" in html


def test_revenue_is_only_shown_against_a_target(page, repo_data):
    """Every distributor has its own secret price factor, so amounts are never ranked, and the total says so."""
    body = SECTION.sub("", page).split('id="cube"')[0]
    dpp = repo_data.sales.groupby("area")["dpp"].sum()
    assert set(re.findall(r"Rp [\d.,]+ \w+", body)) == {
        *(f"Rp {v / 1e9:,.2f} billion" for v in (*dpp, dpp.sum())),
        *(f"Rp {v / 1e9:g} billion" for v in (*REVENUE_TARGETS.values(), sum(REVENUE_TARGETS.values())))}
    assert "the amounts are disguised" in body.split('class="card goals"')[1].split("<ul>")[0]


def test_missed_targets_are_marked(page):
    flags = dict(re.findall(r'<h4>(\w+) <span class="flag (\w+)">', page))
    assert flags == {"Balnus": "below", "Jateng": "met", "Jatim": "met"}
    assert 'id="revenue-flag"><span class="flag met">' in page and 'id="reach-flag"><span class="flag met">' in page
    assert f"Target {REACH_TARGET:.0%}" in page
    poor = render(data(sale_in_april()))
    assert 'id="revenue-flag"><span class="flag below">' in poor and 'id="reach-flag"><span class="flag below">' in poor


def test_missing_returns_and_discounts_are_worded(page, sections, repo_data):
    without = [s for s in SOURCES if distributor(repo_data, s)["return_rate"] is None]
    assert len(without) == 11
    sentence = re.search(r"<p[^>]*>[^<]*no returns recorded[^<]*</p>", page)[0]
    assert re.findall("|".join(DISTRIBUTORS), sentence) == [distributor(repo_data, s)["name"] for s in without]
    for source in without:
        assert "not recorded" in sections[source]
    assert "not recorded" in re.search(r"Discount.*?</tr>", sections["D14"], re.S)[0]
    assert not re.search(r"\bnan\b|\bNone\b|-0\.0%|-0\b(?!\.\d)", page)


def test_zero_and_tiny_rates_differ():
    page = render(data(sale_in_april(qty_pcs=100_000), sale_in_april(type="R", qty_pcs=-10),
                       sale_in_april(flavor="HONEY")))
    assert "&lt;0.1%" in page and "<td>0%</td>" in page


def test_every_step_says_the_data_is_disguised(page):
    assert page.count("in this data are disguised") == 3  # the page header, the final table and the dashboard
    assert "Anonymized before publishing" in page


def test_every_text_has_english(source_page, repo_data):
    """Run "python -m dashboard" to see the texts to add to dashboard/english.py."""
    flavors = repo_data.sales["flavor"].dropna().unique()
    assert untranslated(source_page, flavors) == []
    changed = source_page.replace("Lewati ke isi", "Langsung ke isi").replace('say("miliar")', 'say("milyar")')
    assert untranslated(changed, flavors) == ["Langsung ke isi", "milyar"]


def test_words_in_the_data_are_not_translated():
    row = '<td translate="no">Jumlah</td><th>Jumlah</th><p>2 baris, 1 pelanggan, 1,000 salesman.</p>'
    assert english(row) == '<td translate="no">Jumlah</td><th>Quantity</th><p>2 rows, 1 customer, 1,000 salespeople.</p>'


def test_indonesian_page_shows_the_same_numbers(page, other):
    for text in ("6.392.261", "13.608", "50,5%", "Rp 13,26 miliar", "31 dari 31", "April 2025", "Belum tercapai", "disamarkan"):
        assert text in other, text
    assert 'content: " pcs"' in other and 'content: " pieces"' not in other
    assert '<html lang="id">' in other and 'href="id.html" aria-current="true"' in other
    cubes = [re.search(r'id="cube">(.*?)</script>', p, re.S)[1] for p in (page, other)]
    assert cubes[0] == cubes[1]
    assert not re.search(r"\d{6}|{\d}", re.sub(r"<script>.*?</script>", "", other, flags=re.S))
    assert [kind for kind, p in PATTERNS.items() if p.search(other)] == []


def test_a_far_price_is_explained_with_its_numbers():
    source = render_page(data(sale_in_april(product_name="CONTOH 24 GR", qty=1, uom="PACK"), issues=[("harga per pcs jauh dari median", "D01", "10929.88 per pcs, median 1821.62", 1, 1)]))
    far = english(source)
    part = far.split('class="far"')[1].split("</div>\n</div>")[0]
    assert all(text in part for text in ("D01 row 1", "10,930", "1,822", "6.0 times"))
    assert all(text in indonesian(source) for text in ("D01 baris 1", "10.930", "6,0 kali", "Apa arti"))
    assert 'class="far"' not in render(data(sale_in_april()))


def test_the_carton_found_by_its_price_is_listed(page, other):
    assert "Unit changed to carton, because the price is a carton price" in page
    assert "Satuan diubah ke karton, karena harganya harga karton" in other


def test_brief_is_the_first_step(page):
    assert re.findall(r'<li class="s[0-4]"><a href="#(\w+)"', page) == ["brief", "raw", "processing", "table", "dashboard"]
    assert re.findall(r'<section class="step" id="(\w+)"', page) == ["brief", "raw", "processing", "table", "dashboard"]
    assert "Net amount differs" not in page


def test_distributor_names_are_the_same_in_both_languages(page, other, repo_data):
    names = dict(zip(repo_data.sales["source"], repo_data.sales["distributor"]))
    assert [names[s] for s in SOURCES] == DISTRIBUTORS
    for html in (page, other):
        assert re.findall(r'<option value="(D\d\d)" data-area="\w+">([^,<]+),', html) == list(zip(SOURCES, DISTRIBUTORS))
        text = re.sub(r"<script.*?</script>|<[^>]+>", " ", html, flags=re.S)
        assert not re.search(r"(?<!-)\bD\d\d\b", text)  # codes are left only in file names


def test_no_long_digit_runs(page):
    assert not re.search(r"\d{6}", page)


def test_no_leak_patterns(page):
    assert [kind for kind, p in PATTERNS.items() if p.search(page)] == []


def test_nothing_is_loaded_from_outside(page):
    """Except the two web fonts. Offline the page falls back to system fonts. The link to the code loads nothing."""
    page = page.replace('<a href="https://github.com/alvitoprasetyo/medejoy-sales-pipeline">', "")
    assert (REPO / "docs" / "favicon.ico").exists()
    page = page.replace('<link rel="icon" href="favicon.ico">', "")  # a file beside the page
    page = re.sub(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts\.(?:googleapis|gstatic)\.com[^>]*>', "", page)
    assert not re.search(r"\bsrc=|@import|url\(|<link|https?:", page)


def test_text_is_escaped():
    page = render(data(sale_in_april(flavor="<i>"), dropped=[("D01", 1, "<b>", 0)]))
    assert "&lt;b&gt;" in page and "<b>" not in page
    assert "&lt;i&gt;" in page.lower() and "<i>" not in page.lower()


def test_all_sections_visible_without_script(page):
    assert not re.search(r"<[^>]*\shidden\b", page)


def test_a_source_that_does_not_match_is_not_shown_as_fine():
    d = data(sale_in_april())
    d.reconciliation["match"] = False
    page = render(d)
    assert "0 of 1" in page and "Does not match" in page


def test_quality_counts_undelivered(repo_data):
    q = quality(repo_data)
    assert (q["undelivered"], q["cancelled"]) == (1128, 15)


def test_command_writes_page_without_opening(tmp_path, monkeypatch, capsys, page, other, repo_data):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    shutil.copytree(REPO / "data" / "output", tmp_path / "data" / "output", ignore=shutil.ignore_patterns("*.xlsx"))
    (tmp_path / "data" / "raw").mkdir()
    for name in ("manifest.csv", *(p.file for p in repo_data.previews)):
        shutil.copy(REPO / "data" / "raw" / name, tmp_path / "data" / "raw")
    assert main(["--no-open"], root=tmp_path) == 0
    target = tmp_path / "docs" / "index.html"
    assert target.read_bytes() == page.encode("utf-8")
    assert target.with_name("id.html").read_bytes() == other.encode("utf-8")
    out = capsys.readouterr().out
    assert "index.html" in out and "No English yet" not in out and opened == []
    assert main([], root=tmp_path) == 0
    assert opened == [target.as_uri()]


def test_missing_output_says_what_to_run(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.html").write_text("old", encoding="utf-8")
    assert main(["--no-open"], root=tmp_path) == 1
    assert 'Run "python -m pipeline" first' in capsys.readouterr().out
    assert (tmp_path / "docs" / "index.html").read_text(encoding="utf-8") == "old"


def test_unknown_product_is_a_message_and_keeps_the_page(tmp_path, monkeypatch, capsys):
    def stop(root):
        raise ValueError("1 row has an unknown product")

    monkeypatch.setattr("dashboard.__main__.load", stop)
    assert main(["--no-open"], root=tmp_path) == 1
    assert "unknown product" in capsys.readouterr().out and not (tmp_path / "docs").exists()


def test_committed_page_is_current(page, other):
    """Run "python -m dashboard" after the pipeline or the page changes."""
    assert (REPO / "docs" / "index.html").read_text(encoding="utf-8") == page
    assert (REPO / "docs" / "id.html").read_text(encoding="utf-8") == other


def test_one_salesperson_is_singular(sections):
    assert "1 salesperson." in sections["D01"] and "2 customers," in sections["D01"]


@pytest.fixture(scope="module")
def readme():
    return (REPO / "README.md").read_text(encoding="utf-8")


def test_readme_numbers_match_output(readme, repo_data):
    q, u = quality(repo_data), units(repo_data.sales)
    for number in (q["sources"], q["raw_rows"], q["dropped_rows"], q["output_rows"], q["undelivered"], u.net,
                   len(repo_data.sales.columns) - 1):  # without the source code added by load
        assert re.search(rf"(?<![\d,]){number:,}(?![\d,])", readme), number
    assert f"{q['cancelled']} cancelled" in readme
    assert f"{q['matched']} of {q['sources']}" in readme


def test_readme_lists_assumptions(readme):
    limits = readme.split("## Assumptions and limits")[1]
    for codes in (ASSUMED_VAT, NAME_AS_CUSTOMER):
        assert ", ".join(codes[:-1]) + " and " + codes[-1] in limits
    assert "fictional" in readme.split("##")[0]


def test_readme_is_short(readme):
    main_part = re.sub(r"```.*?```", "", readme.split("## Assumptions and limits")[0], flags=re.S)
    assert len(main_part.split()) <= 300


def test_product_returned_more_than_sold_has_no_bar():
    page = render(data(sale_in_april(), sale_in_april(flavor="HONEY", qty_pcs=10),
                       sale_in_april(flavor="HONEY", type="R", qty_pcs=-30)))
    assert "width:0.0%" in page and "width:-" not in page
    assert re.search(r"-25\.0%</span></td><td>-20<", page)


def test_filter_data_adds_up_to_the_product_table(page, repo_data):
    cube = json.loads(re.search(r'id="cube">(.*?)</script>', page, re.S)[1])
    totals = {}
    for d in cube.values():
        for weight, flavor, *counts, _, _ in d["rows"]:
            sold, returned, bonus = (int((n or "0").replace(",", "")) for n in counts)
            totals[weight, flavor] = totals.get((weight, flavor), 0) + sold - returned + bonus
    assert totals == {(p.weight_gram, p.flavor): p.net_pcs for p in products(repo_data.sales).itertuples()}
    assert [s for s in SOURCES if not cube[s]["records"]] == [
        s for s in SOURCES if distributor(repo_data, s)["return_rate"] is None]


def test_filter_data_adds_up_to_the_headline_numbers(page, repo_data):
    cube = json.loads(re.search(r'id="cube">(.*?)</script>', page, re.S)[1])
    amount = sum(int(n.replace(",", "")) for d in cube.values() for n in (d["deductions"], *(r[5] for r in d["rows"])))
    assert abs(amount - repo_data.sales["dpp"].sum()) < 500  # each part is rounded to whole rupiah
    active = sum(n for d in cube.values() for _, n in d["outlets"])
    focus = sum(n for d in cube.values() for basket, n in d["outlets"]
                if any(d["rows"][i][0] == FOCUS_WEIGHT for i in basket))
    assert (active, focus) == outlets(repo_data.sales)
    assert f'id="active">{active:,}<' in page and f"{focus:,} of {active:,} active outlets" in page


def test_channel_contribution_and_new_stores_match_the_csv(page, repo_data):
    pcs = repo_data.sales.groupby("channel")["qty_pcs"].sum()
    chart = page.split('data-chart="channel"')[1].split("</table>")[0]
    assert set(re.findall(r'data-key="(\w+)"', chart)) == set(pcs.index)
    assert all(f"<td>{n:,}</td>" in chart for n in pcs) and "New outlet" in chart
    found = new_stores(repo_data.sales)
    stores, pieces = sum(n for _, n, _ in found), sum(n for *_, n in found)
    assert (stores, pieces) == (19, pcs["kosong"])
    assert f"All areas</th><td>{stores}</td><td>{pieces:,}</td>" in page
    cube = json.loads(re.search(r'id="cube">(.*?)</script>', page, re.S)[1])
    assert {area: sum(len(d["new"]) for d in cube.values() if d["area"] == area) for area, *_ in found} == {
        area: n for area, n, _ in found}


def test_final_rows_come_from_the_raw_rows_beside_them(repo_data):
    raw = {(p.source, n): cells for p in repo_data.previews for n, cells in p.rows}
    for source, number in FINAL_ROWS:
        row, cells = output_row(repo_data, source, number), raw[source, number]
        value = row["dpp"] if source in ("D02", "D30") else row["net_price"]
        assert any(isinstance(c, (int, float)) and abs(c - value) < 0.01 for c in cells), (source, number)
        assert row["salesman_name"] in cells


def test_fixed_words_match_the_rules(readme):
    with (REPO / "data" / "raw" / "manifest.csv").open(encoding="utf-8", newline="") as f:
        assert f"{len({r['layout'] for r in csv.DictReader(f)})} layouts" in readme
    rules = json.loads((REPO / "data" / "product_rules.json").read_text(encoding="utf-8"))
    assert ["10\\s*X\\s*20", 6] in rules["patterns"]
