import csv
import json
import re

import pytest

from anonymize import anonymize, leak_check
from anonymize.excel_io import read_sheets, write_xlsx
from anonymize.layouts import LAYOUTS


def run(private, repo, *extra):
    return anonymize.main(["--private", str(private), "--repo", str(repo), *extra])


def cells(repo):
    return {p.relative_to(repo).as_posix(): p.read_text(encoding="utf8") if p.suffix == ".csv" else read_sheets(p)
            for p in sorted((repo / "data").rglob("*")) if p.is_file()}


def test_full_run(private, repo, capsys):
    assert run(private, repo) == 0
    out = capsys.readouterr().out
    assert "0 temuan" in out and "MAKMUR" not in out.upper()
    got = cells(repo)
    assert set(got) == {"data/raw/jateng-D01.xlsx", "data/raw/jateng-D02.xlsx", "data/raw/jateng-D03.xls",
                        "data/raw/manifest.csv", "data/master/customers.xlsx", "data/master/distributor.xlsx", "data/master/products-jateng.xlsx"}
    assert not re.search(r"\b(UJI|ASLI|MEREKX|CONTOH)\b", str(got).upper())  # whole words: a fake name may hold "UJI"
    assert len(got["data/raw/jateng-D01.xlsx"][0][1]) == 41
    assert leak_check.main(["--private", str(private), "--repo", str(repo)]) == 0


def test_same_store_has_the_same_name_in_every_source(private, repo):
    run(private, repo)
    got = cells(repo)
    names = [{r[c] for r in got[f"data/raw/jateng-{f}"][0][1][skip:]}
             for f, c, skip in (("D01.xlsx", 3, 1), ("D02.xlsx", 3, 1), ("D03.xls", 2, 0))]
    assert names[0] == names[1] == names[2] and len(names[0]) == 3


def test_customer_list_uses_the_same_fake_customers(private, repo):
    run(private, repo)
    got = cells(repo)
    raw = got["data/raw/jateng-D01.xlsx"][0][1]
    by_store = {r[3]: r[2] for r in raw[1:]}
    head, first, second, *rest = got["data/master/customers.xlsx"][0][1]
    assert head == ["distributor", "customer_number", "customer_name", "channel"]
    assert by_store[first[2]] == first[1] and first[3] == "MTI 2"  # known by its number
    assert second[1] is None and second[2] in by_store and second[3] == "NKA"  # known by its name only
    # the store without a sale is left out, and a channel that is not a known word is never copied
    assert [r[3] for r in rest] == [None, "GT"]


def test_public_manifest(private, repo):
    run(private, repo)
    rows = list(csv.DictReader((repo / "data" / "raw" / "manifest.csv").open(encoding="utf8")))
    master = read_sheets(repo / "data" / "master" / "distributor.xlsx")[0][1]
    assert [(r["source"], r["file"], r["layout"]) for r in rows][2] == ("D03", "jateng-D03.xls", "L21")
    assert [r["distributor"] for r in rows] == [r[1] for r in master[1:]]


def test_two_runs_give_same_cells(private, repo, capsys):
    run(private, repo)
    first = cells(repo)
    assert run(private, repo, "--check-same") == 0
    assert "sama" in capsys.readouterr().out.splitlines()
    run(private, repo)
    assert cells(repo) == first


def test_check_same_counts_differences_and_changes_nothing(private, repo, capsys):
    run(private, repo)
    path = repo / "data" / "raw" / "jateng-D01.xlsx"
    (sheet, rows), = read_sheets(path)
    rows[1][3], rows[2][16] = "X", 1
    write_xlsx(path, sheet, rows)
    before = cells(repo)
    capsys.readouterr()
    assert run(private, repo, "--check-same") == 1
    assert "2 sel berbeda" in capsys.readouterr().out and cells(repo) == before


def test_second_file_of_one_source(private, repo):
    raw = private / "mentah" / "jateng"
    (raw / "jateng-2-aaa.xlsx").write_bytes((raw / "jateng-1-aaa.xlsx").read_bytes())
    with (private / "manifest.csv").open("a", encoding="utf8") as f:
        f.write("D01,jateng-2-aaa.xlsx,jateng,aaa,L20,,ALFA UJI\n")
    assert run(private, repo) == 0
    got = cells(repo)
    assert got["data/raw/jateng-D01.xlsx"] == got["data/raw/jateng-D01-2.xlsx"]


def test_unknown_words_stop_the_run_and_go_to_a_private_file(private, repo, capsys):
    words = json.loads((private / "private_words.json").read_text())
    del words["words"]["CLT"]
    (private / "private_words.json").write_text(json.dumps(words))
    assert run(private, repo) == 1
    assert "CLT" not in capsys.readouterr().out and not (repo / "data").exists()
    assert (private / "unknown_words.txt").read_text(encoding="utf8").split() == ["CLT"]


def _break(private, monkeypatch, how):
    if how == "crash":
        monkeypatch.setattr(anonymize.Faker, "person", lambda self, v: int(v))
    elif how == "header":
        head = list(LAYOUTS["L20"].header)
        head[3] = "RAHASIA"
        write_xlsx(private / "mentah" / "jateng" / "jateng-1-bbb.xlsx", "Sheet1", [head])
    elif how == "words":
        (private / "private_words.json").write_text('{"RAHASIA": ')
    elif how == "missing":
        (private / "mentah" / "jateng" / "jateng-1-bbb.xlsx").unlink()


@pytest.mark.parametrize("how, message", [
    ("crash", "D01: ValueError"), ("header", "D02: judul kolom 3"), ("words", "private_words.json: JSONDecodeError"),
    ("missing", "D02: file tidak ada")])
def test_error_hides_value_and_leaves_data_untouched(private, repo, monkeypatch, capsys, how, message):
    run(private, repo)
    before = cells(repo)
    _break(private, monkeypatch, how)
    capsys.readouterr()
    assert run(private, repo) == 1
    output = capsys.readouterr()
    text = output.out + output.err
    assert message in text and "RAHASIA" not in text and "SALES CONTOH" not in text and "bbb" not in text
    assert cells(repo) == before


def test_locked_file_message(private, repo, monkeypatch, capsys):
    real = anonymize.read_sheets

    def locked(path):
        if "bbb" in str(path):
            raise PermissionError(13, "denied", str(path))
        return real(path)
    monkeypatch.setattr(anonymize, "read_sheets", locked)
    assert run(private, repo) == 1
    out = capsys.readouterr().out
    assert "D02: file sedang dibuka, tutup Excel" in out and "bbb" not in out


def test_leak_in_repo_blocks_publishing(private, repo, capsys):
    (repo / "README.md").write_text("contoh: toko satu uji")
    assert run(private, repo) == 1
    assert "README.md" in capsys.readouterr().out and not (repo / "data").exists()


def test_leak_in_output_blocks_publishing(private, repo, monkeypatch, capsys):
    monkeypatch.setattr(anonymize.Faker, "person", lambda self, v: v)
    assert run(private, repo) == 1
    assert "jateng-D01.xlsx" in capsys.readouterr().out and not (repo / "data").exists()


def test_key_is_kept_between_runs(private, repo):
    run(private, repo)
    key = (private / "secret.key").read_bytes()
    run(private, repo)
    assert len(key) == 32 and (private / "secret.key").read_bytes() == key


def test_check_same_needs_an_existing_key(private, repo):
    assert run(private, repo, "--check-same") == 1 and not (private / "secret.key").exists()


def test_bad_manifest_layout(private, repo, capsys):
    text = (private / "manifest.csv").read_text().replace("L21", "L99")
    (private / "manifest.csv").write_text(text)
    assert run(private, repo) == 1
    assert "D03: templat tidak dikenal" in capsys.readouterr().out
