"""Find real identities in the public repo. Reports locations and kinds, never values."""
import argparse
import csv
import json
import os
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path, PurePath
from typing import NamedTuple

from anonymize.excel_io import read_sheets
from anonymize.layouts import LAYOUTS, Layout

PATTERNS = {
    "nomor HP": r"(?<!\d)(?<!\d\.)(?:\+?62[ -]?|0[ -]?)8(?:[ .-]?\d){7,11}(?!\d|\.\d)",
    "16 digit (KTP)": r"(?<!\d)(?<!\d\.)(?!99)(?:\d{16}|\d{4}([ .-])\d{4}\1\d{4}\1\d{4})(?!\d)",
    "NPWP": r"(?<!\d)(?<!\d\.)(?:\d\d\.\d{3}\.\d{3}\.\d[.-]\d{3}\.\d{3}|\d{15})(?!\d)",
}
PATTERNS = {kind: re.compile(p) for kind, p in PATTERNS.items()}
PARTS = re.compile(r" - |[/|\n()]")
CODE = re.compile(r"[A-Z0-9](?:[A-Z0-9./#_-]*[A-Z0-9])?")
# "01/May/2026" must not look like a source code called "may"
DATE = re.compile(r"\b\d{1,2}([/ -])(?:JAN|FEB|MAR|APR|MEI|MAY|JUN|JUL|AGU|AUG|SEP|OKT|OCT|NOV|DES|DEC)\1\d{4}\b")

UNITS = {"GR", "GRAM", "GRM", "G", "KG"}
MONTHS = "JAN FEB MAR APR MEI MAY JUN JUL AGU AUG SEP OKT OCT NOV DES DEC".split()
PLACE_TITLES = {"area", "kota", "sales district", "wilayah", "sales area"}
MASTER_TITLES = "product_id product_name packaging gramasi varian pcs_per_crt pack_per_crt pcs_per_pack".split()
CHANNELS = ("GT", "MTI", "MTI 2", "NKA", "SUBDIST")  # sales channels, the same words at every company
CODE_ROLES = {"cust", "code", "invoice", "pcode"}
VALUE_ROLES = {"num", "money", "disc", "date", "word"}
NUMERIC = re.compile(r"[\d.,:/ +%#()*-]+")
PLAIN_NUMBER = re.compile(r"\d{4}-\d\d(-\d\d)?|\d\d[-/]\d\d[-/]\d{4}|\d+[.,]\d{1,3}|\d+:\d+(:\d+)?")


def clean(text):
    return " ".join(str(text).upper().split())


def tokens(text):
    return tuple(re.findall(r"[^\W_]+", text.upper()))


def _any_word(words):
    if not words:
        return None
    alt = "|".join(r"\s+".join(map(re.escape, w.split())) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![^\W\d_])(?:{alt})(?![^\W\d_])")


def _weights(grams):
    grams = sorted(map(int, grams), reverse=True)
    if not grams:
        return None
    kilos = [g // 1000 for g in grams if g % 1000 == 0]
    alts = [rf"(?:{'|'.join(map(str, grams))})\s*(?:GRAM|GRM|GR|G)"]
    if kilos:
        alts.append(rf"(?:{'|'.join(map(str, kilos))})\s*KG")
    return re.compile(rf"(?<![\d.,])(?:{'|'.join(alts)})(?![A-WYZ])")


class Index:
    """Search structure for {"texts", "strict", "flavors", "weights"}, all optional."""

    def __init__(self, identities):
        self.strict = _any_word([clean(w) for w in identities.get("strict", ())])
        self.flavors = _any_word([clean(w) for w in identities.get("flavors", ())])
        self.weights = _weights(identities.get("weights", ()))
        self.whole, self.codes, self.phrases = set(), set(), defaultdict(set)
        for text in map(clean, identities.get("texts", ())):
            self.whole.add(text)
            words = tokens(text)
            if len(text) >= 6 and re.search(r"\d", text) and CODE.fullmatch(text):
                self.codes.add(text)
            elif len(words) > 1:
                self.phrases[words[:2]].add(words)
        self.own = {source: {k: tokens(v) for k, v in places.items()}
                    for source, places in identities.get("own", {}).items()}
        self._cache = {}

    def find(self, text, cell):
        """Return the kinds of identity in text. cell: text is a value in a data file."""
        key = (text, cell)
        if key not in self._cache:
            self._cache[key] = self._find(text, cell)
        return self._cache[key]

    def _find(self, text, cell):
        kinds = [kind for kind, p in PATTERNS.items() if p.search(text)]
        upper = text.upper()
        if self.strict and self.strict.search(upper):
            kinds.append("kata terlarang")
        if self._has_phrase(tokens(upper)):
            kinds.append("teks asli")
        if self._has_code(upper):
            kinds.append("kode asli")
        if cell:
            if self.flavors and self.flavors.search(upper):
                kinds.append("rasa asli")
            if self.weights and self.weights.search(upper):
                kinds.append("berat asli")
            undated = DATE.sub(" ", upper)
            if any(clean(p) in self.whole for p in [undated, *PARTS.split(undated)]):
                kinds.append("sel asli")
        return kinds

    def _has_phrase(self, words):
        return any(words[i:i + len(phrase)] == phrase
                   for i in range(len(words) - 1)
                   for phrase in self.phrases.get(words[i:i + 2], ()))

    def _has_code(self, upper):
        return any(part in self.codes
                   for token in CODE.findall(upper)
                   for part in {token, *token.split("/")})


def collect(manifest, tables, private, layouts=LAYOUTS):
    """Gather every real text from the private tables, minus the reviewed public words."""
    words = {clean(w): v for w, v in private["words"].items()}
    public_words = {t for w, v in words.items() for t in tokens(w if v == "=" else v)} | {"X", *UNITS, *MONTHS}
    # compared by words, like the phrase search: "KD_BARANG" and "KD BARANG" are the same title
    public_texts = {tokens(t) for layout in layouts.values()
                    for t in [*filter(None, layout.header), *layout.titles.values(), layout.sheet]}
    public_texts |= set(map(tokens, [*private.get("public", ()), *MASTER_TITLES, *CHANNELS, *(i["area"] for i in manifest)]))
    texts, places, own, seen = set(), set(), {}, set()

    def add(value, code=False):
        text = clean(value)
        if tokens(text) in public_texts:
            return
        if code:
            if sum(c.isdigit() for c in text) >= 4 or not NUMERIC.fullmatch(text):
                texts.add(text)
            return
        whole = {text, clean(PATTERNS["nomor HP"].sub(" ", text))}
        for t in whole | set(PARTS.split(text)):
            t = clean(t).strip(" -.,()|*")
            if t and tokens(t) not in public_texts and _is_identity(t, public_words, t in whole):
                texts.add(t)

    codes = {}
    for sheet, rows in tables["masterdata_distributor.xlsx"]:
        titles = [str(t).strip().lower() for t in rows[0]] if rows else []
        for row in rows[1:]:
            record = dict(zip(titles, row))
            places.update(clean(v) for t, v in record.items() if t in PLACE_TITLES and v)
            if record.get("distributor"):
                add(record["distributor"])
                bare = re.sub(r"\b(CV|PT|UD|TB)\b|\(.*", " ", clean(record["distributor"]))
                add(re.sub(r"[.,]", " ", bare))
            if record.get("code"):
                codes[clean(record["code"])] = {"city": clean(record["kota"] or ""),
                                                "district": clean(record["sales district"] or "")}
    for sheet, rows in tables["masterdata_products.xlsx"]:
        for row in rows[1:]:
            for v in row:
                if isinstance(v, str):
                    add(v)
    for sheet, rows in tables["unique_nama_barang.xlsx"]:
        for row in rows[1:]:
            for v in filter(None, row[:2]):
                add(v)

    for item in manifest:
        own[item["source"]] = codes.get(clean(item["code"]), {})
        stem = PurePath(item["file"]).stem
        texts.update(map(clean, [item["file"], stem, stem.split("-")[-1], item["code"]]))
        layout = layouts[item["layout"]]
        for number, (sheet, rows) in enumerate(tables[item["file"]]):
            if sheet and not re.fullmatch(r"SHEET ?\d*", clean(sheet)):
                add(sheet)
            roles = layout.roles if number == 0 else {}
            kinds = {c: set(Layout.fields(r)) for c, r in roles.items()}
            for row in rows:
                for col, v in enumerate(row):
                    key = (item["file"], number, col, type(v), v)
                    if v is not None and key not in seen:  # most cells repeat, and this is the slow part
                        seen.add(key)
                        _add_cell(add, v, kinds.get(col, set()))

    # real places appear in the public master table, swapped, so their names and spellings are allowed
    place_words = [tokens(p) for p in places]
    texts = {t for t in texts if not (tokens(t) and any(contains(p, tokens(t)) for p in place_words))}
    return {"texts": sorted(texts), "strict": sorted(map(clean, private["strict"])), "own": own,
            # a replaced number such as a retail price is also an ordinary quantity, so it is not searched
            "flavors": sorted(w for w, v in words.items()
                              if v != "=" and not w.isdigit() and w not in map(clean, private["strict"])),
            "weights": sorted(private["weights"], key=int)}


def _is_identity(text, public_words, whole):
    if len(text) < 2:
        return False
    if NUMERIC.fullmatch(text):
        return sum(c.isdigit() for c in text) >= 6 and not PLAIN_NUMBER.fullmatch(text)
    pieces = re.findall(r"[^\W\d_]+|\d+", text)
    if all(p in public_words or (p.isdigit() and len(p) <= 4) for p in pieces):
        return False
    # half a value ("RT 02" out of an address) says nothing unless it holds a real word or code
    return whole or any(len(p) >= 4 and p not in public_words for p in pieces)


def _add_cell(add, v, kinds):
    if isinstance(v, bool):
        return
    if isinstance(v, int):
        if kinds & CODE_ROLES or (not kinds and v >= 10 ** 8):
            add(v, code=True)
    elif isinstance(v, str) and v.strip():
        if kinds and kinds <= CODE_ROLES:
            add(v, code=True)
        elif not (kinds and kinds <= VALUE_ROLES and NUMERIC.fullmatch(v)):
            add(v)


SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
XLSX_PARTS = re.compile(r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(app|core)\.xml|xl/(workbook|styles|sharedStrings)\.xml"
                        r"|xl/_rels/workbook\.xml\.rels|xl/theme/theme1\.xml|xl/worksheets/sheet\d+\.xml")
AMOUNT = re.compile(r"[\d.,#+%()-]+")
DECIMAL = re.compile(r"-?(?:0|[1-9]\d*)\.\d{1,8}")
# number columns of the files the pipeline writes to data/output
OUTPUT_AMOUNTS = set("""year month weight_gram qty qty_pcs unit_price discount dpp vat net_price raw_rows output_rows
    dropped_rows raw_value output_value dropped_value difference row value first_row rows""".split())


class CheckError(Exception):
    """Safe to print: never holds a real value."""


class Finding(NamedTuple):
    path: str
    location: str
    kind: str


def scan(root, index, skip=()):
    """Search every file under root; skip holds relative folders to leave out."""
    root, findings = Path(root), []
    layouts = _output_layouts(root)
    number = 0
    for folder, dirs, files in os.walk(root):
        here = Path(folder).relative_to(root)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and (here / d).as_posix() not in skip)
        for name in sorted(files):
            number += 1
            path, rel = Path(folder) / name, here / name
            label = rel.as_posix()
            name_kinds = {k for part in rel.parts for text in (part, PurePath(part).stem)
                          for k in index.find(text, cell=True)}
            if name_kinds:
                label = f"file #{number}"
                findings += [Finding(label, "nama file", k) for k in sorted(name_kinds)]
            findings += [Finding(label, where, kind)
                         for where, kind in _scan_file(path, rel, index, layouts.get(name))]
    return findings


def _output_layouts(root):
    manifest = root / "data" / "raw" / "manifest.csv"
    if not manifest.exists():
        return {}
    with manifest.open(encoding="utf-8", newline="") as f:
        return {r.get("file"): LAYOUTS.get(r.get("layout")) for r in csv.DictReader(f)}


def _scan_file(path, rel, index, layout):
    blob = path.read_bytes()
    output = rel.parts[:2] == ("data", "output")
    sources = re.findall(r"D\d\d", rel.name)
    if blob.startswith(b"PK"):
        yield from _scan_zip(path, index)
        for number, (sheet, rows) in enumerate(read_sheets(path), 1):
            for kind in index.find(sheet, cell=True):
                yield f"nama sheet {number}", kind
            yield from _scan_rows(rows, f"sheet {number} ", index, sources, layout, output)
    elif b"\0" in blob:
        yield "isi", "file biner tidak dikenal"
    elif rel.parts[0] == "data":
        text = blob.decode("cp1252" if rel.suffix == ".xls" else "utf-8", errors="replace")
        rows = csv.reader(text.splitlines(), delimiter="\t" if rel.suffix == ".xls" else ",")
        yield from _scan_rows(rows, "", index, sources, layout, output)
    else:
        text = blob.decode("utf-8", errors="replace")
        seen = set()
        for number, line in enumerate(text.splitlines(), 1):
            for kind in index.find(line, cell=False):
                seen.add(kind)
                yield f"baris {number}", kind
        for kind in set(index.find(text, cell=False)) - seen:
            yield "beberapa baris", kind


def _scan_rows(rows, where, index, file_sources, layout, output):
    amounts = {c for c, role in layout.roles.items() if role in VALUE_ROLES - {"word"}} if layout else set()
    for r, row in enumerate(rows, 1):
        if output and r == 1:
            type_col = row.index("type") if "type" in row else None
            amounts = {c for c, title in enumerate(row) if title in OUTPUT_AMOUNTS}
        row_sources = [v for v in row if isinstance(v, str) and v in index.own]
        for c, v in enumerate(row):
            if not isinstance(v, (str, int)) or isinstance(v, bool) or v == "":
                continue
            text = str(v)
            if output and (text == "date" if r == 1 else c == type_col and text in ("I", "R", "B")):
                continue  # words of the output format that are also real cells somewhere
            if output and c in amounts and DECIMAL.fullmatch(text):  # calculated, never a phone number
                kinds = []
            elif c in amounts and AMOUNT.fullmatch(text):  # an amount may equal a real code by chance
                kinds = [k for k, p in PATTERNS.items() if p.search(text)]
            else:
                kinds = index.find(text, cell=True)
            words = tokens(text)
            if any(contains(words, place) for s in file_sources for place in index.own.get(s, {}).values()) or any(
                    contains(words, index.own[s]["city"]) for s in row_sources):
                kinds = [*kinds, "kota sendiri"]
            for kind in kinds:
                yield f"{where}baris {r} kolom {c}", kind


def contains(words, place):
    return bool(place) and any(words[i:i + len(place)] == place for i in range(len(words) - len(place) + 1))


def _scan_zip(path, index):
    with zipfile.ZipFile(path) as z:
        for number, name in enumerate(z.namelist(), 1):
            if not XLSX_PARTS.fullmatch(name):
                yield f"bagian {number}", "bagian xlsx tidak dikenal"
                continue
            if name.endswith(("styles.xml", "theme1.xml", "sharedStrings.xml")):
                continue
            xml = re.sub(r"<sheetData>.*</sheetData>", "", z.read(name).decode("utf-8", errors="replace"), flags=re.S)
            for text in re.findall(r">([^<>]+)<|=\"([^\"]*)\"", xml):
                for kind in index.find("".join(text), cell=name.startswith("docProps")):
                    yield PurePath(name).name, kind


def load_index(private_dir):
    """Read identities.json, refusing one that is older than the files it was built from."""
    path = Path(private_dir) / "identities.json"
    if not path.exists():
        raise CheckError("identities.json belum ada, jalankan anonymize dulu")
    inputs = [p for p in [*Path(private_dir).iterdir(), *Path(private_dir, "mentah").rglob("*")]
              if p.suffix in (".xls", ".xlsx") and not p.name.startswith("~$")
              or p.name in ("manifest.csv", "private_words.json")]
    if any(p.stat().st_mtime > path.stat().st_mtime for p in inputs):
        raise CheckError("identities.json lebih lama dari file mentah, jalankan anonymize dulu")
    return Index(json.loads(path.read_text(encoding="utf-8")))


def report(findings, limit=50):
    for f in findings[:limit]:
        print(f"  {f.path}: {f.location}: {f.kind}")
    if len(findings) > limit:
        print(f"  ... dan {len(findings) - limit} lagi")
    print(f"{len(findings)} temuan")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Cari identitas asli di repo publik")
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    try:
        findings = scan(args.repo, load_index(args.private))
    except CheckError as e:
        print(e)
        return 1
    except Exception as e:  # the message could hold a real value
        print(f"gagal: {type(e).__name__}")
        return 1
    report(findings)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
