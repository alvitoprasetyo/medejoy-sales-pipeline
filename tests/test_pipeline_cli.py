import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_read import cells, make_public

from anonymize.excel_io import read_sheets, write_xlsx
from anonymize.layouts import LAYOUTS
from pipeline import __main__ as cli
from pipeline import process
from pipeline.check import check
from pipeline.enrich import COLUMNS
from pipeline.read import Item

REPO = Path(__file__).parents[1]
HEAD = list(LAYOUTS["L11"].header)


def line(n, **change):
    """A row of the 10 column layout: 12 pieces for 111000 including tax."""
    base = {0: "BUDI", 1: f"C{n} - TOKO {n}", 2: "JL. CONTOH", 3: "KITA", 4: f"F{n}", 5: "26/04/2025",
            6: "SNACK MEDEJOY SALTED 100GR X 48PCS", 7: "12 PCS", 8: "0.000", 9: "111000.000"}
    return cells(len(HEAD), base | {int(k[1:]): v for k, v in change.items()})


def folder(tmp_path, rows):
    root = make_public(tmp_path / "data")
    shutil.copy(REPO / "data" / "product_rules.json", root)
    write_xlsx(root / "master" / "products-jateng.xlsx", "Sheet1", [
        ["product_id", "product_name", "packaging", "gramasi", "varian", "pcs_per_crt", "pack_per_crt", "pcs_per_pack"],
        ["SAL-100", "MEDEJOY SALTED 100 GR", "POUCH", "100 GR", "SALTED", 48, "-", "-"]])
    (root / "raw" / "manifest.csv").write_text(
        "source,file,area,distributor,layout,principal_match\nD01,jateng-D01.xlsx,jateng,CV. A,L11,KITA\n", encoding="utf8")
    write_xlsx(root / "raw" / "jateng-D01.xlsx", "Sheet1", [HEAD, *rows])
    return root


def table(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_one_command_builds_all_outputs(tmp_path, capsys):
    root = folder(tmp_path, [line(1), line(2, c7="-1 PCS", c9="-9250.000"), line(3, c3="LAIN"),
                             line(4, c7="0 PCS", c9="0"), line(5, c6="KERIPIK BARU")])
    assert cli.main(["--data", str(root)]) == 0
    out = root / "output"
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.*")) == [
        "quality/dropped_rows.csv", "quality/issues.csv", "quality/reconciliation.csv", "sales-all.csv",
        "sales-jateng.xlsx"]
    rows = table(out / "sales-all.csv")
    assert list(rows[0]) == COLUMNS and [r["type"] for r in rows] == ["I", "R", "I"]
    assert (rows[0]["date"], rows[0]["dpp"], rows[0]["net_price"], rows[0]["product_code"]) == (
        "2025-04-26", "100000", "111000", "SAL-100")
    sheet = read_sheets(out / "sales-jateng.xlsx")[0][1]
    assert sheet[0] == COLUMNS and len(sheet) == 4
    assert [(r["row"], r["reason"]) for r in table(out / "quality" / "dropped_rows.csv")] == [
        ("1", "judul"), ("4", "principal lain"), ("5", "qty dan nilai nol")]
    screen = capsys.readouterr().out
    assert "D01: mentah 6, hasil 3, dibuang 3, cocok" in screen and "produk tidak dikenal: 1 baris" in screen


def test_command_with_worker_processes(tmp_path):
    root = folder(tmp_path, [line(1), line(2)])
    raw = root / "raw"
    names = [f"D0{n}" for n in range(1, 6)]
    for name in names[1:]:
        shutil.copy(raw / "jateng-D01.xlsx", raw / f"jateng-{name}.xlsx")
    (raw / "manifest.csv").write_text("source,file,area,distributor,layout,principal_match\n" + "".join(
        f"{n},jateng-{n}.xlsx,jateng,CV. A,L11,KITA\n" for n in names), encoding="utf8")
    write_xlsx(root / "master" / "distributor.xlsx", "Sheet1", [
        ["area", "distributor", "kota", "sales district", "code"], *[["X", "CV. A", "K", "S", n] for n in names]])
    run = subprocess.run([sys.executable, "-m", "pipeline", "--data", str(root)], cwd=REPO, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert len(table(root / "output" / "sales-all.csv")) == 10


def test_two_runs_are_identical(tmp_path):
    root = folder(tmp_path, [line(1), line(2)])
    results = []
    for _ in range(2):
        assert cli.main(["--data", str(root)]) == 0
        results.append([(p.name, read_sheets(p) if p.suffix == ".xlsx" else p.read_bytes())
                        for p in sorted((root / "output").rglob("*.*"))])
    assert results[0] == results[1]


def test_same_result_from_private_folder(tmp_path, private):
    root = folder(tmp_path, [line(1), line(2)])
    shutil.copy(root / "product_rules.json", private)
    write_xlsx(private / "mentah" / "jateng" / "jateng-1-aaa.xlsx", "Data AAA", [HEAD, line(1), line(2)])
    (private / "manifest.csv").write_text(
        "source,file,area,code,layout,principal_match\nD01,jateng-1-aaa.xlsx,jateng,aaa,L11,KITA\n", encoding="utf8")
    before = {p for p in private.rglob("*")}
    assert cli.main(["--data", str(private)]) == cli.main(["--data", str(root)]) == 0
    keep = [c for c in COLUMNS if c not in ("distributor", "city", "sales_district")
            and not c.startswith(("product", "packaging", "weight", "flavor"))]
    a, b = (table(r / "output" / "sales-all.csv") for r in (private, root))
    assert [[r[c] for c in keep] for r in a] == [[r[c] for c in keep] for r in b]
    assert all("output" in p.parts for p in set(private.rglob("*")) - before)


def test_failed_check_keeps_old_sales_files(tmp_path, monkeypatch, capsys):
    root = folder(tmp_path, [line(1)])
    assert cli.main(["--data", str(root)]) == 0
    old = (root / "output" / "sales-all.csv").read_bytes()
    write_xlsx(root / "raw" / "jateng-D01.xlsx", "Sheet1", [HEAD, line(1), line(2)])
    monkeypatch.setattr(process, "raw_value", lambda *a: 5.0)
    assert cli.main(["--data", str(root)]) == 1
    assert (root / "output" / "sales-all.csv").read_bytes() == old
    assert table(root / "output" / "quality" / "reconciliation.csv")[0]["match"] == "False"
    assert "tidak cocok" in capsys.readouterr().out
    assert sorted(p.name for p in root.iterdir()) == ["master", "output", "product_rules.json", "raw"]


def test_locked_output_message(tmp_path, monkeypatch, capsys):
    root = folder(tmp_path, [line(1)])
    assert cli.main(["--data", str(root)]) == 0
    with (root / "output" / "sales-all.csv").open("rb"):  # Windows refuses to move an open file
        monkeypatch.setattr(Path, "rename", _refuse)
        assert cli.main(["--data", str(root)]) == 1
    assert "tutup file yang sedang dibuka" in capsys.readouterr().out
    assert (root / "output" / "sales-all.csv").exists()


def _refuse(self, target):
    raise PermissionError


def test_private_input_cannot_write_into_repo(private, monkeypatch, capsys):
    shutil.copy(REPO / "data" / "product_rules.json", private)
    monkeypatch.setattr(cli, "REPO", private.parent)
    assert cli.main(["--data", str(private)]) == 1
    assert "di dalam repo publik" in capsys.readouterr().out and not (private / "output").exists()


@pytest.mark.parametrize("change", [
    {"c6": "RAHASIA 100GR"}, {"c9": "RAHASIA"}, {"c5": "RAHASIA"}, {"c7": "RAHASIA"}, {"c0": "RAHASIA"},
    {"c1": "RAHASIA"}, {"c9": "7654321.5"}, {"c7": "5 RAHASIA"}])
def test_screen_never_shows_values_or_names(tmp_path, capsys, change):
    cli.main(["--data", str(folder(tmp_path, [line(1), line(2, **change)]))])
    screen = "".join(capsys.readouterr())
    assert not any(word in screen for word in ("RAHASIA", "7654321", "111000", "BUDI", "TOKO", "CV. A"))
    assert "D01" in screen


def test_repeated_rows_are_reported_and_kept(tmp_path, capsys):
    root = folder(tmp_path, [line(1), line(1), line(2)])
    assert cli.main(["--data", str(root)]) == 0
    assert "baris kembar: 1 baris" in capsys.readouterr().out
    assert len(table(root / "output" / "sales-all.csv")) == 3


def test_repo_data():
    """The published result belongs to the published data and passed every check."""
    lines = table(REPO / "data" / "output" / "quality" / "reconciliation.csv")
    assert len(lines) == 31 and all(r["match"] == "True" for r in lines)
    assert sum(int(r["output_rows"]) for r in lines) == 60355
    assert json.loads((REPO / "data" / "product_rules.json").read_text(encoding="utf8"))["flavors"]


def test_last_total_line_is_the_grand_total(tmp_path):
    lay = LAYOUTS["L17"]
    def cut(**kw):
        return cells(len(lay.header), {int(k[1:]): v for k, v in kw.items()})
    def sale(n):
        return cut(c2=f"F{n}", c5="01 Apr 2025", c7="K", c9="SNACK SALTED 100GR", c11=111, c13=1, c21=100, c23=n,
                   c25="TOKO", c29="BUDI")
    path = tmp_path / "a.xlsx"
    write_xlsx(path, "S", [[None]] * lay.header_row + [
        list(lay.header), sale(1), cut(c13=1, c21=100), sale(2), cut(c13=1, c21=100), cut(c13=2, c21=200)])
    data = cli.load_folder(folder(tmp_path, [line(1)]))
    result = process.run_source(Item("D01", "jateng", path, "L17", "", "D01"),
                                cli.Matcher(data.rules, data.products), data.distributors)
    assert result.total == 200 and check([result]).ok


def test_every_broken_source_is_named_in_one_run(tmp_path, capsys):
    root = folder(tmp_path, [line(1), line(2, c9="X"), line(3, c9="Y"), line(4, c5="Z")])
    raw = root / "raw"
    write_xlsx(raw / "b.xlsx", "Sheet1", [["salah"]])
    write_xlsx(raw / "c.xlsx", "Sheet1", [HEAD, line(1)])
    with (raw / "manifest.csv").open("a", encoding="utf8") as f:
        f.write("D02,b.xlsx,jateng,CV. A,L11,KITA\nD03,c.xlsx,jateng,CV. A,L11,KITA\n")
    write_xlsx(root / "master" / "distributor.xlsx", "Sheet1", [
        ["area", "distributor", "kota", "sales district", "code"], *[["X", "CV. A", "K", "S", f"D0{n}"] for n in (1, 2, 3)]])
    assert cli.main(["--data", str(root)]) == 1
    screen = capsys.readouterr().out
    assert "D01 baris 3 kolom 9: bukan angka (dan 2 baris lain)" in screen
    assert "D02: judul kolom 0 tidak cocok" in screen and "D03: mentah 2, hasil 1, dibuang 1, cocok" in screen
    assert not (root / "output").exists()
