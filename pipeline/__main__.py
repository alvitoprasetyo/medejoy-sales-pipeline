"""python -m pipeline: raw files in, standard sales tables and a quality report out."""
import argparse
import csv
import shutil
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from anonymize.anonymize import RunError, guard
from anonymize.excel_io import write_xlsx
from pipeline.check import check
from pipeline.enrich import COLUMNS, Matcher
from pipeline.process import try_source  # not defined here: worker processes cannot import __main__
from pipeline.read import load_folder

REPO = Path(__file__).resolve().parents[1]


def _write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([header, *rows])


def _swap(new, target):
    """Replace a folder; the old one stays when a file in it is open."""
    old = target.with_name(target.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    try:
        if target.exists():
            target.rename(old)
        try:
            new.rename(target)
        except OSError:
            if old.exists():
                old.rename(target)
            raise
    except OSError:
        raise RunError(f"{target.name}/ tidak bisa diganti, tutup file yang sedang dibuka") from None
    shutil.rmtree(old, ignore_errors=True)


def _write_quality(folder, results, report):
    folder.mkdir()
    for name, frame in (("reconciliation", report.reconciliation), ("issues", report.issues)):
        frame.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\r\n")
    _write_csv(folder / "dropped_rows.csv", ["source", "row", "reason", "value"],
               ([r.source, d.number, d.reason, d.value] for r in results for d in r.dropped))


def _print_report(results, report):
    for res, line in zip(results, report.reconciliation.to_dict("records")):
        state = "cocok"
        if not line["match"]:
            share = abs(line["difference"]) / max(abs(res.raw), 1)
            state = f"TIDAK COCOK, selisih nilai {share:.4%}"
        print(f"{res.source}: mentah {res.raw_rows}, hasil {len(res.rows)}, dibuang {len(res.dropped)}, {state}")
    counts = Counter()
    for issue in report.issues.to_dict("records"):
        counts[issue["issue"]] += issue["rows"]
    for kind, n in sorted(counts.items()):
        print(f"{kind}: {n} baris")


def _run(root):
    folder = load_folder(root)
    output, staging = root / "output", root / ".output.new"
    if folder.private and output.resolve().is_relative_to(REPO.resolve()):
        raise RunError("data privat tidak boleh diolah di dalam repo publik")
    matcher = Matcher(folder.rules, folder.products)
    job = partial(try_source, matcher=matcher, distributors=folder.distributors)
    pool = ProcessPoolExecutor(4) if len(folder.items) > 4 else None  # not worth it for a few files
    try:
        results = list((pool.map if pool else map)(job, folder.items))
        broken = [r for r in results if isinstance(r, RunError)]
        results = [r for r in results if not isinstance(r, RunError)]
        report = check(results)
        if matcher.conflicts:
            print(f"kode produk dipakai lebih dari satu produk: {len(matcher.conflicts)}")
        _print_report(results, report)
        if broken:
            print(*broken, "Ada sumber yang gagal dibaca, hasil lama tidak diganti.", sep="\n")
            return 1
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        _write_quality(staging / "quality", results, report)
        if not report.ok:
            output.mkdir(exist_ok=True)
            _swap(staging / "quality", output / "quality")
            print("Pemeriksaan gagal, file sales-* tidak diganti. Lihat output/quality.")
            return 1
        areas = {}
        for item, res in zip(folder.items, results):
            areas.setdefault(item.area, []).extend(list(r.values()) for r in res.rows)
        _write_csv(staging / "sales-all.csv", COLUMNS, (row for rows in areas.values() for row in rows))
        jobs = [(staging / f"sales-{area}.xlsx", "Sales", [COLUMNS, *rows]) for area, rows in areas.items()]
        list((pool.map if pool else map)(write_xlsx, *zip(*jobs)))
        _swap(staging, output)
        print(f"Selesai: {sum(map(len, areas.values()))} baris di {output.name}/")
        return 0
    finally:
        if pool:
            pool.shutdown()
        shutil.rmtree(staging, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m pipeline", description="Gabungkan data penjualan semua distributor")
    parser.add_argument("--data", type=Path, default=REPO / "data", help="folder data (bawaan: data/)")
    args = parser.parse_args(argv)
    try:
        with guard("gagal"):
            return _run(args.data)
    except RunError as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
