"""The dashboard page: what it says, what it must not say, and the command that writes it."""
import re
import shutil
from pathlib import Path

import pytest
from test_dashboard_metrics import data, sale

from anonymize.leak_check import PATTERNS
from dashboard.__main__ import main
from dashboard.metrics import ASSUMED_VAT, NAME_AS_CUSTOMER, distributor, load, quality, units
from dashboard.render import render

REPO = Path(__file__).resolve().parents[1]
SOURCES = [f"D{n:02d}" for n in range(1, 32)]
SECTION = re.compile(r'<section data-source="(D\d\d)".*?</section>', re.S)


def sale_in_april(*args, **changes):
    return sale(*args, **changes) | {"year": 2025, "month": 4}


@pytest.fixture(scope="module")
def repo_data():
    return load(REPO / "data")


@pytest.fixture(scope="module")
def page(repo_data):
    return render(repo_data)


@pytest.fixture(scope="module")
def sections(page):
    return {m[1]: m[0] for m in SECTION.finditer(page)}


def test_page_shows_the_csv_numbers(page):
    for text in ("6,393,070", "6,496,379", "103,351", "61,077", "60,355", "722", "31 of 31", "2.7%", "April 2025",
                 "1,128", "15 cancelled"):
        assert text in page, text


def test_every_distributor_shows_its_own_amounts(repo_data, sections):
    assert list(sections) == SOURCES
    for source, html in sections.items():
        d = distributor(repo_data, source)
        for value in (d["dpp_sold"], d["dpp_net"], d["vat"], d["net"]):
            assert f"Rp {value:,.0f}" in html, source
        assert f"{d['units'].net:,}" in html
        assert "Do not compare them with another distributor" in html


def test_rupiah_only_inside_distributor_sections(page):
    assert "Rp" not in SECTION.sub("", page)


def test_missing_returns_and_discounts_are_worded(page, sections, repo_data):
    without = [s for s in SOURCES if distributor(repo_data, s)["return_rate"] is None]
    assert len(without) == 11
    sentence = re.search(r"<p[^>]*>[^<]*no returns recorded[^<]*</p>", page)[0]
    assert re.findall(r"D\d\d", sentence) == without
    for source in without:
        assert "none recorded" in sections[source]
    assert "none recorded" in re.search(r"Discount.*?</tr>", sections["D14"], re.S)[0]
    assert not re.search(r"\bnan\b|\bNone\b|-0\.0%|-0\b", page)


def test_zero_and_tiny_rates_differ():
    page = render(data(sale_in_april(qty_pcs=100_000), sale_in_april(type="R", qty_pcs=-10),
                       sale_in_april(flavor="HONEY")))
    assert "&lt;0.1%" in page and "<td>0%</td>" in page


def test_no_long_digit_runs(page):
    assert not re.search(r"\d{6}", page)


def test_no_leak_patterns(page):
    assert [kind for kind, p in PATTERNS.items() if p.search(page)] == []


def test_nothing_is_loaded_from_outside(page):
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


def test_command_writes_page_without_opening(tmp_path, monkeypatch, capsys, page):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    shutil.copytree(REPO / "data" / "output", tmp_path / "data" / "output", ignore=shutil.ignore_patterns("*.xlsx"))
    (tmp_path / "data" / "raw").mkdir()
    shutil.copy(REPO / "data" / "raw" / "manifest.csv", tmp_path / "data" / "raw")
    assert main(["--no-open"], root=tmp_path) == 0
    target = tmp_path / "docs" / "index.html"
    assert target.read_bytes() == page.encode("utf-8")
    assert "index.html" in capsys.readouterr().out and opened == []
    assert main([], root=tmp_path) == 0
    assert opened == [target.as_uri()]


def test_missing_output_says_what_to_run(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.html").write_text("old", encoding="utf-8")
    assert main(["--no-open"], root=tmp_path) == 1
    assert 'Run "python -m pipeline" first' in capsys.readouterr().out
    assert (tmp_path / "docs" / "index.html").read_text(encoding="utf-8") == "old"


def test_committed_page_is_current(page):
    """Run "python -m dashboard" after the pipeline or the page changes."""
    assert (REPO / "docs" / "index.html").read_text(encoding="utf-8") == page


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
    assert re.search(r"-25\.0%</td><td>-20<", page)
