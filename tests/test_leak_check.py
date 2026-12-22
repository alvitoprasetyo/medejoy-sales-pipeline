import json
import os
import zipfile

import openpyxl
import pytest

from anonymize import leak_check
from anonymize.excel_io import write_tab, write_xlsx
from anonymize.leak_check import Index, scan

SECRET = "Toko Rahasia Uji"
IDENTITIES = {
    "texts": [SECRET, "KODE99123", "5501234"], "strict": ["MEREKX"], "flavors": ["LATTE"], "weights": ["60"],
    "own": {"D01": {"city": "KOTA UJI", "district": "DISTRIK UJI"}, "D02": {"city": "KOTA LAIN", "district": "X UJI"}},
}


@pytest.fixture
def clean_repo(repo, tmp_path):
    raw = repo / "data" / "raw"
    raw.mkdir(parents=True)
    (repo / "data" / "master").mkdir()
    write_xlsx(raw / "jateng-D01.xlsx", "Sheet1", [["Tanggal", "Toko"], ["1", "TOKO BARIMA"]])
    write_tab(raw / "jateng-D02.xls", [["01-02-2020", "TOKO BARIMA", "5501234"]])
    (raw / "manifest.csv").write_text("source,file,layout\nD01,jateng-D01.xlsx,L20\n", encoding="utf8")
    write_xlsx(repo / "data" / "master" / "distributor.xlsx", "Sheet1", [["kota", "code"], ["KOTA LAIN", "D01"]])
    write_tab(raw / "jateng-D02.xls", [["01-02-2020", "TOKO BARIMA"]])
    private = tmp_path / "private"
    private.mkdir()
    (private / "identities.json").write_text(json.dumps(IDENTITIES), encoding="utf8")
    return repo


def check(repo):
    return leak_check.main(["--private", str(repo.parent / "private"), "--repo", str(repo)])


def plant_leak(repo, plant, text):
    book = repo / "data" / "raw" / "jateng-D01.xlsx"
    if plant in ("cell", "header", "sheet_name", "metadata", "comment"):
        wb = openpyxl.load_workbook(book)
        ws = wb.active
        if plant == "cell":
            ws["B2"] = f"C1 - {text}"
        elif plant == "header":
            ws["A1"] = text
        elif plant == "sheet_name":
            ws.title = text
        elif plant == "metadata":
            wb.properties.creator = text
        else:
            ws["A1"].comment = openpyxl.comments.Comment("halo", "x")
        wb.save(book)
    elif plant == "file_name":
        (repo / f"{text}.txt").write_text("x")
    elif plant == "folder_name":
        (repo / text).mkdir()
        (repo / text / "a.txt").write_text("x")
    elif plant == "python_code":
        (repo / "code" / "run.py").write_text(f'STORES = {{"{text.lower()}": 1}}\n')
    elif plant == "two_lines":
        (repo / "README.md").write_text(text.replace(" ", "\n"))
    elif plant == "csv":
        (repo / "data" / "master" / "x.csv").write_text(f"a,b\n1,{text}\n")
    elif plant == "tab_text":
        write_tab(repo / "data" / "raw" / "jateng-D02.xls", [["1", text]])


@pytest.mark.parametrize("plant", [
    "cell", "header", "sheet_name", "file_name", "metadata", "python_code", "csv",
    "comment", "folder_name", "two_lines", "tab_text"])
def test_planted_leak_is_found_without_showing_it(clean_repo, plant, capsys):
    plant_leak(clean_repo, plant, SECRET)
    assert check(clean_repo) == 1
    output = capsys.readouterr()
    assert "rahasia" not in (output.out + output.err).lower() and "temuan" in output.out


def test_clean_repo_passes(clean_repo, capsys):
    assert check(clean_repo) == 0
    assert "0 temuan" in capsys.readouterr().out


def _kinds(repo):
    return {f.kind for f in scan(repo, Index(IDENTITIES))}


@pytest.mark.parametrize("value, found", [
    ("DI KOTA UJI", 1), ("DISTRIK UJI", 1), ("KOTA LAIN", 0), (5501234, 1), (5501235, 0),
    ("KODE99123", 1), ("LATTE", 1), ("48X60 GR", 1), ("0812" + "34567890", 1), (33010123 * 10**8 + 45678901, 1)])
def test_values_in_own_file(clean_repo, value, found):
    write_xlsx(clean_repo / "data" / "raw" / "jateng-D01.xlsx", "Sheet1", [["Tanggal", "Toko"], [None, value]])
    assert bool(_kinds(clean_repo)) == bool(found)


def test_amount_equal_to_a_real_code_is_not_a_leak(clean_repo):
    row = [None] * 20
    row[16] = 5501234  # money column of L20
    write_xlsx(clean_repo / "data" / "raw" / "jateng-D01.xlsx", "Sheet1", [row])
    assert not _kinds(clean_repo)
    row[16], row[2] = None, 5501234  # customer code column
    write_xlsx(clean_repo / "data" / "raw" / "jateng-D01.xlsx", "Sheet1", [row])
    assert _kinds(clean_repo)


def test_distributor_with_its_own_city_in_master_is_a_leak(clean_repo):
    path = clean_repo / "data" / "master" / "distributor.xlsx"
    write_xlsx(path, "Sheet1", [["kota", "d", "code"], ["KOTA UJI", "DISTRIK UJI", "D01"]])
    assert _kinds(clean_repo)


def test_binary_and_extra_zip_parts_are_findings(clean_repo):
    (clean_repo / "gambar.bin").write_bytes(b"\0\1\2")
    assert _kinds(clean_repo) == {"file biner tidak dikenal"}
    (clean_repo / "gambar.bin").unlink()
    with zipfile.ZipFile(clean_repo / "data" / "raw" / "jateng-D01.xlsx", "a") as z:
        z.writestr("xl/pivotCache/pivotCacheRecords1.xml", "<x/>")
    assert _kinds(clean_repo) == {"bagian xlsx tidak dikenal"}


def test_git_and_venv_are_skipped(clean_repo):
    for name in (".git", ".venv"):
        (clean_repo / name).mkdir()
        (clean_repo / name / "a.txt").write_text(SECRET)
    assert check(clean_repo) == 0


@pytest.mark.parametrize("place", ["baru.xlsx", "mentah/jateng/baru.xlsx"])
def test_refuses_old_identities(clean_repo, capsys, place):
    raw = clean_repo.parent / "private" / place
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(b"x")
    os.utime(raw, (4e9, 4e9))
    assert check(clean_repo) == 1
    assert "identities.json" in capsys.readouterr().out


def test_missing_identities_is_an_error(repo, tmp_path, capsys):
    assert leak_check.main(["--private", str(tmp_path), "--repo", str(repo)]) == 1
    assert "identities.json" in capsys.readouterr().out


def test_pipeline_amounts_may_equal_a_code_but_other_columns_may_not(tmp_path):
    out = tmp_path / "data" / "output"
    out.mkdir(parents=True)
    index = Index({"texts": ["516500"]})
    (out / "sales-all.csv").write_text("customer_number,dpp\nC1,516500\n", encoding="utf8")
    write_xlsx(out / "sales-jateng.xlsx", "Sheet1", [["customer_number", "dpp"], ["C1", 516500]])
    assert scan(tmp_path, index) == []
    (out / "sales-all.csv").write_text("customer_number,dpp\n516500,1\n", encoding="utf8")
    write_xlsx(out / "sales-jateng.xlsx", "Sheet1", [["customer_number", "dpp"], [516500, 1]])
    assert {f.location for f in scan(tmp_path, index)} == {"baris 2 kolom 0", "sheet 1 baris 2 kolom 0"}


def test_decimal_amount_is_not_a_phone_number(tmp_path):
    out = tmp_path / "data" / "output"
    out.mkdir(parents=True)
    path = out / "sales-all.csv"
    amount, phone = "62" + "8998.2899", "62" + "81234567890"  # split, or the check finds this file
    path.write_text(f"customer_number,dpp\nC1,{amount}\nC1,-{amount}\n", encoding="utf8")
    assert scan(tmp_path, Index({})) == []
    path.write_text(f"customer_number,dpp\n{amount},1\nC1,{phone}\nC1,0{phone[2:5]}.{phone[5:]}\n", encoding="utf8")
    assert len(scan(tmp_path, Index({}))) == 3


def test_fixed_output_words_are_allowed_only_in_their_place(tmp_path):
    out = tmp_path / "data" / "output"
    out.mkdir(parents=True)
    index = Index({"texts": ["DATE", "B"]})
    path = out / "sales-all.csv"
    path.write_text("city,date,type\nX,2025-04-01,B\n", encoding="utf8")
    assert scan(tmp_path, index) == []
    path.write_text("city,date,type\nB,DATE,DATE\n", encoding="utf8")
    assert [f.location for f in scan(tmp_path, index)] == [f"baris 2 kolom {c}" for c in range(3)]
