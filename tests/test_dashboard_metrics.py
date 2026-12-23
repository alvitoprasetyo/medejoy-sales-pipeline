"""Dashboard numbers: small made-up tables for behavior, the repo data for agreement with the CSV."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from dashboard.metrics import (ISSUES, REASONS, Data, Units, channels, cube, distributor, far_prices, load, new_stores, outlets, products,
                               quality, return_rate, units)

DATA = Path(__file__).resolve().parents[1] / "data"
SALES = DATA / "output" / "sales-all.csv"


def sale(source="D01", type="I", qty_pcs=100, weight_gram=6, flavor="SPICY", dpp=1000.0, discount=0.0, **more):
    return {"source": source, "distributor": source, "area": "Jatim", "customer_number": "C1", "channel": "GT", "salesman_name": "A", "weight_gram": weight_gram,
            "flavor": flavor, "qty_pcs": qty_pcs, "discount": discount, "dpp": dpp, "vat": dpp * 0.11,
            "net_price": dpp * 1.11, "type": type} | more


def data(*sales, dropped=(), issues=()):
    return Data(
        pd.DataFrame(sales),
        pd.DataFrame([{"source": "D01", "raw_rows": 3, "output_rows": 2, "dropped_rows": 1, "difference": 0.0,
                       "match": True}]),
        pd.DataFrame(dropped, columns=["source", "row", "reason", "value"]),
        pd.DataFrame(issues, columns=["issue", "source", "example", "first_row", "rows"]))


def test_units_subtract_returns_and_add_bonus():
    rows = pd.DataFrame([sale(), sale(type="R", qty_pcs=-10), sale(type="B", qty_pcs=5)])
    assert units(rows) == Units(sold=100, returned=10, bonus=5, net=95)


def test_return_rate_skips_sources_without_returns():
    rows = pd.DataFrame([sale(), sale(type="R", qty_pcs=-10), sale("D02", qty_pcs=900)])
    assert return_rate(rows) == pytest.approx(0.10)


def test_return_rate_without_any_return_is_none():
    assert return_rate(pd.DataFrame([sale()])) is None


def test_product_return_rate_uses_every_source_that_records_returns():
    # D01 returned another product, so its 100 sold pcs of this one count; D02 records no returns at all
    rows = pd.DataFrame([sale(), sale(flavor="HONEY"), sale(flavor="HONEY", type="R", qty_pcs=-10),
                         sale("D02", qty_pcs=900)])
    rates = products(rows).set_index("flavor").return_rate
    assert rates["HONEY"] == pytest.approx(0.10)
    assert rates["SPICY"] == 0


def test_product_sold_only_where_returns_are_not_recorded_has_no_rate():
    rows = pd.DataFrame([sale("D02"), sale(flavor="HONEY"), sale(flavor="HONEY", type="R", qty_pcs=-10)])
    assert products(rows).set_index("flavor").return_rate.isna()["SPICY"]


def test_share_is_within_one_weight():
    table = products(pd.DataFrame([sale(qty_pcs=25, flavor="HONEY"), sale("D02", qty_pcs=75),
                                   sale(qty_pcs=3, weight_gram=1000)]))
    assert list(table.weight_gram) == [6, 6, 1000]
    assert list(table.flavor) == ["SPICY", "HONEY", "SPICY"]
    assert list(table.share) == [0.75, 0.25, 1.0]


def test_distributors_that_only_returned_a_product_do_not_sell_it():
    table = products(pd.DataFrame([sale(), sale("D02", type="R", qty_pcs=-10)]))
    assert list(table.distributors) == [1]


def test_outlets_count_buyers_once_per_distributor():
    rows = pd.DataFrame([
        sale(), sale(flavor="HONEY"), sale(weight_gram=54),  # one outlet, three products
        sale("D02"),  # same code at another distributor is another outlet
        sale(customer_number="C2", weight_gram=54, type="R", qty_pcs=-1),  # only returned
        sale(customer_number="C3", weight_gram=54, type="B"),  # only got a bonus
        sale(customer_number="C4", flavor=None, qty_pcs=0)])  # only a price deduction
    assert outlets(rows) == (2, 1)
    assert [n for d in cube(rows).values() for _, n in d["outlets"]] == [1, 1]


def test_channels_count_customers_per_distributor_and_end_with_new_stores():
    rows = pd.DataFrame([sale(channel="kosong"), sale("D02", channel="kosong"), sale(customer_number="C2"),
                         sale(customer_number="C2"), sale("D02", customer_number="C3", channel="MTI")])
    assert channels(rows) == [("GT", 1, 2), ("MTI", 1, 1), ("kosong", 2, 2)]


def test_new_stores_are_counted_per_area():
    rows = pd.DataFrame([sale(channel="kosong"), sale(channel="kosong", flavor="HONEY"), sale(customer_number="C2"),
                         sale("D02", channel="kosong", type="R", qty_pcs=-10)])
    assert new_stores(rows) == [("Jatim", 2, 190)]  # the same code at two distributors is two stores
    assert [len(d["new"]) for d in cube(rows).values()] == [1, 1]


def test_far_price_finds_its_sales_row():
    d = data(sale(), sale(customer_number="C2"), dropped=[("D01", 1, "judul", 0)],
             issues=[("harga per pcs jauh dari median", "D01", "60.50 per pcs, median 10.00", 3, 1)])
    (row, number, price, median), = far_prices(d)
    assert (row["customer_number"], number, price, median) == ("C2", 3, 60.5, 10)


def test_deduction_rows_count_in_dpp_only():
    d = data(sale(), sale(qty_pcs=0, flavor=None, dpp=-50.0, discount=50.0))
    assert distributor(d, "D01")["dpp_net"] == 950
    assert list(products(d.sales).net_pcs) == [100]


def test_distributor_amounts():
    d = distributor(data(sale(discount=250.0), sale(type="R", qty_pcs=-10, dpp=-100.0, flavor="HONEY"),
                         sale("D02", dpp=7.0)), "D01")
    assert (d["dpp_sold"], d["dpp_returned"], d["dpp_net"]) == (1000, 100, 900)
    assert d["net"] == pytest.approx(999)
    assert d["discount_rate"] == pytest.approx(0.2)
    assert (d["rows"], d["customers"], d["salespeople"]) == (2, 1, 1)
    assert list(d["top_products"].flavor) == ["SPICY", "HONEY"]


def test_no_discount_is_none():
    assert distributor(data(sale(discount=0.4)), "D01")["discount_rate"] is None


def test_notes_name_what_applies():
    issue = [("belum Terkirim, tetap dihitung", "D12", "Kirim", 1, 1500)]
    notes = " ".join(distributor(data(sale("D12"), issues=issue), "D12")["notes"])
    assert "11%" in notes and "nama toko" in notes and "1,500" in notes
    assert distributor(data(sale("D01")), "D01")["notes"] == []


def test_unknown_reason_keeps_its_own_text():
    q = quality(data(sale(), dropped=[("D01", 1, "unlisted reason", 0)], issues=[("unlisted issue", "D01", "", 1, 2)]))
    assert q["dropped_reasons"] == [("unlisted reason", 1)]
    assert q["issues"] == [("unlisted issue", 2, 1)]


@pytest.fixture(scope="module")
def repo():
    return load(DATA)


@pytest.fixture(scope="module")
def by_hand():
    """Totals per distributor name, added up without pandas and without metrics.py."""
    totals, customers = defaultdict(lambda: defaultdict(Decimal)), defaultdict(set)
    with SALES.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            t = totals[row["distributor"]]
            t["rows"] += 1
            t["pcs " + row["type"]] += Decimal(row["qty_pcs"])
            customers[row["distributor"]].add(row["customer_number"])
            for column in ("dpp", "vat", "net_price", "qty_pcs"):
                t[column] += Decimal(row[column])
    for name, codes in customers.items():
        totals[name]["customers"] = Decimal(len(codes))
    with (DATA / "raw" / "manifest.csv").open(encoding="utf-8", newline="") as f:
        return {row["source"]: totals[row["distributor"]] for row in csv.DictReader(f)}


def test_every_current_reason_and_issue_is_translated(repo):
    assert set(repo.dropped.reason) <= set(REASONS)
    assert set(repo.issues.issue) <= set(ISSUES)


def test_repo_totals(repo, by_hand):
    u, q = units(repo.sales), quality(repo)
    assert u == Units(6_495_437, 103_218, 42, 6_392_261)
    assert u.net == sum(t["qty_pcs"] for t in by_hand.values())
    assert u.returned == -sum(t["pcs R"] for t in by_hand.values())
    assert (q["sources"], q["matched"], q["raw_rows"], q["output_rows"], q["dropped_rows"]) == (
        31, 31, 61_077, 60_279, 798)
    assert q["output_rows"] == sum(t["rows"] for t in by_hand.values()) == len(repo.sales)
    assert sum(n for _, n in q["dropped_reasons"]) == q["dropped_rows"]
    recording = [t for t in by_hand.values() if t["pcs R"]]
    assert len(recording) == 20
    by_hand_rate = -sum(t["pcs R"] for t in recording) / sum(t["pcs I"] for t in recording)
    assert return_rate(repo.sales) == pytest.approx(float(by_hand_rate))
    assert round(return_rate(repo.sales), 4) == 0.0265
    assert products(repo.sales).net_pcs.sum() == u.net


def test_every_distributor_equals_the_csv(repo, by_hand):
    assert len(by_hand) == 31
    for source, t in by_hand.items():
        d = distributor(repo, source)
        assert (d["rows"], d["customers"]) == (t["rows"], t["customers"])
        assert d["units"].net == t["qty_pcs"]
        for key, column in (("dpp_net", "dpp"), ("vat", "vat"), ("net", "net_price")):
            assert abs(Decimal(d[key]) - t[column]) <= Decimal("0.01"), (source, key)
        assert d["dpp_sold"] - d["dpp_returned"] == pytest.approx(d["dpp_net"], abs=0.01)


def write_output(root, sales):
    (root / "output" / "quality").mkdir(parents=True)
    (root / "raw").mkdir()
    (root / "output" / "sales-all.csv").write_text(sales, encoding="utf-8")
    for name in ("reconciliation", "dropped_rows", "issues"):
        (root / "output" / "quality" / f"{name}.csv").write_text("source\n", encoding="utf-8")
    (root / "raw" / "manifest.csv").write_text("source,distributor\nD01,CV. UJI\n", encoding="utf-8")


def test_unknown_distributor_stops(tmp_path):
    write_output(tmp_path, "distributor,customer_number\nCV. LAIN,1\n")
    with pytest.raises(ValueError):
        load(tmp_path)


def test_unknown_product_stops_but_a_deduction_does_not(tmp_path):
    head = "distributor,customer_number,qty,flavor\nCV. UJI,1,0,\n"
    write_output(tmp_path, head)
    assert len(load(tmp_path).sales) == 1
    (tmp_path / "output" / "sales-all.csv").write_text(head + "CV. UJI,1,2,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="1 row has an unknown product"):
        load(tmp_path)


def test_name_that_looks_like_a_missing_value_is_kept(tmp_path):
    write_output(tmp_path, "distributor,customer_number,salesman_name,qty,flavor\nCV. UJI,NA,None,,SPICY\n")
    row = load(tmp_path).sales.iloc[0]
    assert (row.customer_number, row.salesman_name) == ("NA", "None")
    assert pd.isna(row.qty)
