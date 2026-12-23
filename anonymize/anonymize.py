"""Turn the private raw files into consistent fake ones."""
import argparse
import csv
import hashlib
import hmac
import json
import re
import secrets
import shutil
import sys
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from anonymize.excel_io import read_sheets, write_tab, write_xlsx
from anonymize.layouts import LAYOUTS, Layout, LayoutError, find_headers
from anonymize.leak_check import CHANNELS, CODE_ROLES, UNITS, Index, clean, collect, contains, report, scan, tokens

SYLLABLES = [c + v for c in "BDGJKLMNPRSTW" for v in "AIUEO"]
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STORE_PREFIXES = ["TOKO", "TK", "UD", "WARUNG", "CV"]
# the fake name of each distributor, D01 first. Always Indonesian, also on the English page
DISTRIBUTORS = [f"Dist. {fruit}" for fruit in (
    "Alpukat Anggur Apel Belimbing Ceri Delima Duku Durian Jambu Jeruk Kedondong Kelapa Kelengkeng Kurma Leci Lemon "
    "Mangga Manggis Markisa Melon Nanas Nangka Pepaya Persik Pir Pisang Rambutan Salak Sawo Semangka Sirsak").split()]
MAX_TRIES = 5000
FAKE_PRINCIPAL = "MEDEJOY"
MONTHS = {"id": "Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des".split(),
          "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()}
MONTH_NUMBER = {"AGT": 8} | {n.upper(): i for names in MONTHS.values() for i, n in enumerate(names, 1)}
PHONE = re.compile(r"(?:\+?62|0)[ .-]?8(?:[ .-]?\d){7,11}")


class UnknownWord(Exception):
    """A product word nobody has reviewed yet. The message never contains it."""

    def __init__(self):
        super().__init__("kata produk belum terdaftar")


def digest(key, *parts):
    return hmac.new(key, "|".join(map(str, parts)).encode(), hashlib.sha256).digest()


class Faker:
    def __init__(self, key, index, private):
        self.key, self.index = key, index
        self.words = {" ".join(k.upper().split()): v for k, v in private["words"].items()}
        self.weights = {int(k): int(v) for k, v in private["weights"].items()}
        self.counts = set(map(int, private["counts"]))
        self.unknown = set()
        self._memo, self._used = {}, set()
        words = sorted((w for w in self.words if not w.isdigit()), key=len, reverse=True)
        known = "|".join(r"\s+".join(map(re.escape, w.split())) for w in words)
        self._token = re.compile(
            (rf"(?<![^\W\d_])(?P<known>{known})(?:(?=X\d)|(?![^\W\d_]))|" if known else "")
            + r"(?P<number>\d+(?:[.,]\d+)?)|(?P<word>[^\W\d_]+?(?=X\d)|[^\W\d_]+)", re.I)

    def digest(self, *parts):
        return digest(self.key, *parts)

    def _unique(self, kind, scope, value, build):
        """Try build(random bytes) until the result is unused and matches no real identity."""
        memo = (kind, scope, value)
        if memo not in self._memo:
            for attempt in range(MAX_TRIES * 3):
                out = build(self.digest(kind, scope, value, attempt), attempt // MAX_TRIES)
                if (kind, scope, out) not in self._used and not self.index.find(out, cell=True):
                    break
            else:
                raise RuntimeError("ruang nilai palsu habis")
            self._used.add((kind, scope, out))
            self._memo[memo] = out
        return self._memo[memo]

    def name(self, v):
        return self._unique("name", "", store_key(v), lambda d, _: f"{_pick(STORE_PREFIXES, d[9])} {_word(d, 3)}")

    def person(self, v):
        return self._unique("person", "", store_key(v), lambda d, _: _word(d, 3))

    def addr(self, v):
        return self._unique("addr", "", store_key(v), lambda d, _: f"JL {_word(d, 3)} {d[9] % 200 + 1}")

    def code(self, v, scope):
        """Letters become letters, digits become digits, the rest stays."""
        text = " ".join(str(v).upper().split())

        def build(seed, extra):
            stream = _byte_stream(seed)
            out = "".join(
                str(next(stream) % 10) if c.isdigit() else _pick(LETTERS, next(stream)) if c.isalpha() else c
                for c in text)
            if text[:1] in set("123456789") and out[0] == "0":
                out = str(next(stream) % 9 + 1) + out[1:]
            out = re.sub(r"(?<!\d)\d\d(\d{14})(?!\d)", r"99\1", out)
            # shortcut: a full code space gets longer codes, fine while the pipeline treats codes as text
            return out + "".join(str(next(stream) % 10) for _ in range(extra))

        out = self._unique("code", scope, text, build)
        return int(out) if isinstance(v, int) else out

    def product(self, v):
        """Replace brand, flavor and weight word by word; stop on anything unknown."""
        text, unknown = str(v), set()

        def swap(m):
            if m["number"]:
                return self._number(m, text, unknown)
            word = " ".join(m[0].upper().split())
            new = self.words.get(word) or ("=" if word == "X" or word in UNITS else None)
            if new is None:
                unknown.add(word)
            return m[0] if new in (None, "=") else new

        out = self._token.sub(swap, text)
        if unknown:
            self.unknown |= unknown
            raise UnknownWord() from None
        return out

    word = product  # units and transaction types follow the same rule: known words only

    def _number(self, m, text, unknown):
        number = m[0]
        if number in self.words:
            return number if self.words[number] == "=" else self.words[number]
        if number.isdigit():
            n = int(number)
            unit = re.match(r"\s*(KG|GRAM|GRM|GR|G)(?![A-WYZ])", text[m.end():], re.I)
            before_x = re.match(r"\s*X\s*\d", text[m.end():], re.I)
            grams = n * 1000 if unit and unit[1].upper() == "KG" else n
            only_weight = n >= 30 and n not in (36, 48) and not before_x
            if grams in self.weights and (unit or only_weight):
                new = self.weights[grams]
                return str(new // 1000 if grams != n else new)
            if n in self.counts and not unit:
                return number
        unknown.add(number)
        return number


def store_key(v):
    """Same store, same key: ignore case, spacing, phone numbers and trailing marks."""
    text = PHONE.sub(" ", str(v).upper())
    return " ".join(re.sub(r"[()|*]", " ", text).split()).strip(" -.,/") or "-"


def _pick(options, byte):
    return options[byte % len(options)]


def distributor_name(source):
    return DISTRIBUTORS[int(source[1:]) - 1]


def _word(digest, syllables):
    return "".join(_pick(SYLLABLES, b) for b in digest[:syllables])


def _byte_stream(digest):
    while True:
        yield from digest
        digest = hashlib.sha256(digest).digest()


@dataclass(frozen=True)
class Context:
    faker: Faker
    factor: float  # price factor of this source
    shift: timedelta
    distributor: str  # fake name
    principal_match: str  # keep only rows whose principal contains this
    drop_rate: float
    source: str
    month: datetime  # any day in the fake month


def is_blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def transform(rows, layout, ctx):
    """Return the fake rows and a count per row kind and per problem."""
    stats, out, width = Counter(), [], len(layout.header)
    title_rows = _title_rows(rows, layout)
    kinds = classify(rows, layout, ctx.principal_match)
    dropped_stores = _pick_stores({key for kind, key in kinds if kind == "data" and key}, ctx)

    grand, part = Counter(), Counter()
    raw_since_total = 0
    for i, (row, (kind, key)) in enumerate(zip(rows, kinds)):
        raw_since_total += kind == "data"
        if kind == "data" and key in dropped_stores:
            kind = "toko contoh"
        stats[kind] += 1
        if kind in ("kosong", "principal lain", "toko contoh"):
            continue
        new = [None] * width
        if kind == "judul":
            new = _title_row(layout, title_rows[i], ctx)
        elif kind == "section":
            new[layout.section_col] = _value("product", row[layout.section_col], ctx, layout, stats)
        elif kind == "total":
            sums = part if raw_since_total else grand  # a total right after another one is the grand total
            for c in layout.total_cols:
                if is_number(row[c]):
                    total = round(sums[c], max(2, _decimals(row[c])))
                    new[c] = int(total) if total == int(total) and isinstance(row[c], int) else total
            part, raw_since_total = Counter(), 0
        elif kind == "data":
            roles = layout.alt[1] if layout.alt and is_blank(row[layout.alt[0]]) else layout.roles
            for c, role in roles.items():
                new[c] = _cell(role, row[c], ctx, layout, stats)
            for c in layout.total_cols:
                if is_number(new[c]):
                    grand[c] += new[c]
                    part[c] += new[c]
        out.append(new)
    return out, stats


def _title_rows(rows, layout):
    """Return {row number: position relative to its header}."""
    below = max([0, *(r for r, _ in layout.titles)])  # extra title lines under the header, never a data row
    return {i: i - head for head in find_headers(layout, rows)
            for i in range(head - layout.header_row, min(head + below + 1, len(rows)))
            if i <= head or is_blank(rows[i][layout.data_col])}


def classify(rows, layout, principal_match):
    """Return (row kind, store key) for every raw row."""
    titles = _title_rows(rows, layout)
    kinds = [("judul", None) if i in titles else None for i in range(len(rows))]
    fields = {f: c for c, r in layout.roles.items() for f in Layout.fields(r)}
    key_field = "cust" if "cust" in fields else "name"
    key_col, last_key = fields[key_field], None
    detail_cols = [layout.date_col, *(c for c, r in layout.roles.items() if "product" in Layout.fields(r))]
    for i, row in enumerate(rows):
        if kinds[i]:
            continue
        if all(v is None for v in row):
            kinds[i] = ("jarak", None)
        elif all(map(is_blank, row)):
            kinds[i] = ("kosong", None)
        elif not is_blank(row[layout.data_col]):
            key = _field(layout.roles[key_col], key_field, row[key_col])
            if key is None and key_col in layout.ffill:
                key = last_key
            last_key = key
            other = (layout.principal_col is not None
                     and clean(principal_match) not in clean(row[layout.principal_col]))
            kinds[i] = ("principal lain" if other else "data", key)
        elif layout.section_col is not None and not is_blank(row[layout.section_col]):
            kinds[i] = ("section", None)
        elif any(is_number(row[c]) for c in layout.total_cols) and all(is_blank(row[c]) for c in detail_cols):
            kinds[i] = ("total", None)
        else:
            kinds[i] = ("tidak dikenal", None)
    return kinds


def _pick_stores(stores, ctx):
    if len(stores) < 20:
        return set()
    ranked = sorted(stores, key=lambda s: ctx.faker.digest("drop", ctx.source, s))
    return set(ranked[:round(len(ranked) * ctx.drop_rate)])


def _title_row(layout, offset, ctx):
    first = ctx.month.replace(day=1)
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    period = " - ".join(f"{d.day:02d} {MONTHS[layout.months][d.month - 1]} {d.year}" for d in (first, last))
    row = list(layout.header) if offset == 0 else [None] * len(layout.header)
    for (r, c), text in layout.titles.items():
        if r == offset:
            row[c] = text.format(distributor=ctx.distributor, period=period)
    return row


def split_role(role, v):
    """Split a combined cell into its fields, or return None when it has another shape."""
    pieces = re.split(r"{(\w+)}", role)
    names, seps = pieces[1::2], pieces[2::2]
    pattern = "".join(f"(.+?){re.escape(s)}" for s in seps[:-1]) + "(.*)"
    m = re.fullmatch(pattern, str(v).strip(), re.S)
    return dict(zip(names, m.groups())) if m else None


def _main_field(role):
    fields = Layout.fields(role)
    return next((f for f in ("name", "person", "product") if f in fields), fields[0])


def _field(role, field, v):
    """Normalized store key taken out of a plain or combined cell."""
    if is_blank(v):
        return None
    if "{" in role:
        parts = split_role(role, v)
        v = parts[field] if parts else v
    return store_key(v) if field == "name" else clean(v)


def _cell(role, v, ctx, layout, stats):
    if is_blank(v):
        return None
    if "{" not in role:
        return _value(role, v, ctx, layout, stats)
    parts = split_role(role, v)
    if parts is None:
        stats["pola lain"] += 1
        return _value(_main_field(role), v, ctx, layout, stats)
    new = {f: "" if is_blank(p) else _value(f, p, ctx, layout, stats) for f, p in parts.items()}
    return None if None in new.values() else role.format(**new)


def _value(role, v, ctx, layout, stats):
    """Replace one value according to its role. Anything unexpected becomes blank and is counted."""
    faker = ctx.faker
    if role in ("num", "money", "disc"):
        new = {"num": num, "money": money, "disc": disc}[role](v, ctx)
        stats["teks di kolom angka"] += new is None
        return new
    if role == "date":
        new = v + ctx.shift if isinstance(v, datetime) else shift_date(str(v), ctx.shift, layout.months)
        stats["tanggal tidak dikenal"] += new is None
        return new
    if role == "principal":
        return FAKE_PRINCIPAL
    if not isinstance(v, (str, int)) or isinstance(v, bool):
        stats["tipe tak terduga"] += 1
        return None
    if role in ("product", "word"):
        try:
            return faker.product(v)
        except UnknownWord:
            return None
    if role in CODE_ROLES:
        return faker.code(v, f"{ctx.source}|{role}")
    return getattr(faker, role)(v)


def num(v, ctx):
    # nine digits or more is a phone or id number, not a quantity
    if is_number(v):
        return v if abs(v) < 10 ** 8 else None
    text = str(v).strip()
    ok = re.fullmatch(r"\(?[-+]?\d[\d.,]*\)?%?", text) and sum(c.isdigit() for c in text) < 9
    return text if ok else None


def money(v, ctx):
    if is_number(v):
        return round(v * ctx.factor) if isinstance(v, int) else round(v * ctx.factor, _decimals(v))
    m = re.fullmatch(r"(-?\d+)(?:([.,])(\d+))?", str(v).strip())
    if not m:
        return None
    whole, sep, digits = m[1], m[2] or "", m[3] or ""
    new = Decimal(f"{whole}.{digits or 0}") * Decimal(repr(ctx.factor))
    return f"{new:.{len(digits)}f}".replace(".", sep)


def disc(v, ctx):
    """Numbers above 100 without % are rupiah, the rest are percentages."""
    if is_number(v):
        return money(v, ctx) if abs(v) > 100 else v
    text = str(v).strip()
    if not re.fullmatch(r"[\d.,+#%() -]*\d[\d.,+#%() -]*", text):
        return None
    if re.search(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?![\d%])", text):  # 2.500: rupiah or a percentage, so not safe
        return None
    return re.sub(r"\d+(?:\.\d+)?(?!\d|\.\d|\s*%)",
                  lambda m: money(m[0], ctx) if float(m[0]) > 100 else m[0], text)


def _decimals(v):
    return max(0, -Decimal(repr(v)).as_tuple().exponent)


def parse_date(text):
    """Return (date, format string), or None when text is not a known date form."""
    text = text.strip()
    if m := re.fullmatch(r"(\d{4})([-/])(\d\d)\2(\d\d)", text):
        year, sep, month, day = m.groups()
        form = "{y}{s}{m}{s}{d}"
    elif m := re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2(\d{4})", text):
        day, sep, month, year = m.groups()
        form = "{d}{s}{m}{s}{y}"
    elif m := re.fullmatch(r"(\d{1,2})([ /-])([A-Za-z]{3,9})\2(\d{4})", text):
        day, sep, month, year = m.groups()
        month = MONTH_NUMBER.get(month[:3].upper(), 0)
        form = "{d}{s}{name}{s}{y}"
    else:
        return None
    try:
        return datetime(int(year), int(month), int(day)), form.replace("{s}", sep)
    except ValueError:
        return None


def shift_date(text, shift, months):
    parsed = parse_date(text)
    if parsed is None:
        return None
    new = parsed[0] + shift
    return parsed[1].format(d=f"{new.day:02d}", m=f"{new.month:02d}", y=new.year, name=MONTHS[months][new.month - 1])


def pick_shift(key, dates):
    """Whole weeks back, so that every date lands in one month other than its own."""
    first, last = min(dates), max(dates)
    options = []
    for weeks in range(1, 105):
        shift = timedelta(weeks=-weeks)
        a, b = first + shift, last + shift
        if (a.year, a.month) == (b.year, b.month) and (a.year, a.month) != (first.year, first.month):
            options.append(shift)
    if not options:
        raise ValueError("tidak ada geseran yang memuat semua tanggal dalam satu bulan")
    return options[int.from_bytes(digest(key, "shift")[:8], "big") % len(options)]


def pick_factor(key, source):
    x = 0.7 * int.from_bytes(digest(key, "factor", source)[:8], "big") / 2 ** 64
    return 0.6 + x if x < 0.35 else 0.7 + x


def swap_cities(key, rows):
    """rows: (code, area, city, district). Shuffle the pairs per area until nobody sees their own city again."""
    out = {}
    for area in sorted({r[1] for r in rows}):
        mine = [r for r in rows if r[1] == area]
        for attempt in range(MAX_TRIES):
            mixed = sorted(mine, key=lambda r: digest(key, "city", area, attempt, r[0]))
            if not any(contains(tokens(place), tokens(old[2]))
                       for old, new in zip(mine, mixed) for place in new[2:4]):
                break
        else:
            raise ValueError("kota tidak bisa ditukar dalam satu area")
        out.update({old[0]: (new[2], new[3]) for old, new in zip(mine, mixed)})
    return out


def build_master(tables, manifest, faker):
    """Return {file stem: rows}: one distributor table and one product table per area."""
    sources = {clean(item["code"]): item["source"] for item in manifest}
    head, *rows = tables["masterdata_distributor.xlsx"][0][1]
    rows = [r for r in rows if r[4] and clean(r[4]) in sources]
    cities = swap_cities(faker.key, [(r[4], r[0], r[2], r[3]) for r in rows])
    fake = [[r[0], distributor_name(sources[clean(r[4])]), *cities[r[4]], sources[clean(r[4])]] for r in rows]
    out = {"distributor": [head[:5], *sorted(fake, key=lambda r: r[4])]}

    listed = tables["unique_nama_barang.xlsx"][0][1][1:]
    known_names = {clean(v) for r in listed for v in r[:2] if v}
    by_type = {(clean(r[2]), clean(r[3])): (r[4], r[5]) for r in listed if r[2] and r[3]}
    areas = {item["area"] for item in manifest}
    for number, (sheet, (head, *rows)) in enumerate(tables["masterdata_products.xlsx"], 1):
        name = sheet.strip().lower() if sheet.strip().lower() in areas else number
        out[f"products-{name}"] = [head[:5] + head[11:14]] + [
            _product_row(r, known_names, by_type, faker) for r in rows if not is_blank(r[1])]
    return out


def build_customers(tables, manifest, faker):
    """The known customers that appear in the raw files, with fake numbers and names and their real channel.

    Must run after the raw files: a store that is in both gets the fake it already has."""
    listed = defaultdict(list)
    for _, rows in tables["masterdata_customers.xlsx"]:
        for r in rows[1:]:
            listed[clean(r[0])].append(r)
    out = {}
    for item in manifest:
        source, layout = item["source"], LAYOUTS[item["layout"]]
        if clean(item["customer_dist"]) not in listed:
            raise RunError(f"{source}: customer_dist tidak ada di masterdata_customers.xlsx")
        rows = tables[item["file"]][0][1]
        data = [r for r, (kind, _) in zip(rows, classify(rows, layout, item["principal_match"])) if kind == "data"]
        seen = {f: {_field(role, f, r[c]) for c, role in layout.roles.items() if f in Layout.fields(role) for r in data}
                for f in ("cust", "name")}
        joined = next((r for r in layout.roles.values() if r.startswith("{name}")), None)
        for _, number, name, _, channel, *_ in listed[clean(item["customer_dist"])]:
            if joined and not is_blank(name) and store_key(name) not in seen["name"]:
                name = (split_role(joined, name) or {"name": name})["name"]  # the list can hold the address too
            known = not is_blank(number) and clean(number) in seen["cust"]
            if known or (not is_blank(name) and store_key(name) in seen["name"]):
                row = (distributor_name(source), faker.code(number, f"{source}|cust") if known else None,
                       None if is_blank(name) else faker.name(name), clean(channel) if clean(channel) in CHANNELS else None)
                out[row] = None  # a dict keeps the order and drops repeats
    return [["distributor", "customer_number", "customer_name", "channel"], *map(list, out)]


def _product_row(row, known_names, by_type, faker):
    def words(v):
        try:
            return None if is_blank(v) else faker.product(v)
        except UnknownWord:
            return None

    name, packaging, grams, flavor = map(words, row[1:5])
    code = faker.code(row[0], "master")
    if clean(row[1]) in known_names:
        name, code = by_type.get((clean(flavor), clean(grams)), (name, code))
    counts = [v if is_number(v) or v == "-" else None for v in row[11:14]]
    return [code, name, packaging, grams, flavor, *counts]


class RunError(Exception):
    """Safe to print: holds a source code and a kind of problem, never a real value or file name."""


MASTER_FILES = ["masterdata_distributor.xlsx", "masterdata_products.xlsx", "masterdata_customers.xlsx",
                "unique_nama_barang.xlsx"]
OUTPUT_DIRS = ("data/raw", "data/master")
DROP_RATE = 0.1


def describe(e):
    if isinstance(e, PermissionError):
        return "file sedang dibuka, tutup Excel"
    if isinstance(e, FileNotFoundError):
        return "file tidak ada"
    if isinstance(e, LayoutError):
        return str(e)
    ours = Path(__file__).parents[1]
    frames = [f for f in traceback.extract_tb(e.__traceback__) if Path(f.filename).parent.parent == ours]
    place = f" di {Path(frames[-1].filename).name} baris {frames[-1].lineno}" if frames else ""
    return type(e).__name__ + place


@contextmanager
def guard(label):
    """Turn any error into a message without its text, which may quote a real cell."""
    try:
        yield
    except RunError:
        raise
    except Exception as e:
        raise RunError(f"{label}: {describe(e)}") from None


def _read_job(job):
    label, path = job
    try:
        return read_sheets(path), None
    except Exception as e:
        return None, f"{label}: {describe(e)}"


def _load_private(folder):
    with guard("private_words.json"):
        private = json.loads((folder / "private_words.json").read_text(encoding="utf-8-sig"))
        private = {"public": []} | private
        private = {k: private[k] for k in ("words", "weights", "counts", "strict", "public")}
    with guard("manifest.csv"):
        with (folder / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
            manifest = [{k: r[k].strip() for k in ("source", "file", "area", "code", "layout", "principal_match", "customer_dist")}
                        for r in csv.DictReader(f)]
    for number, item in enumerate(manifest, 2):
        if not re.fullmatch(r"D\d\d", item["source"]) or not re.fullmatch(r"[a-z]+", item["area"]):
            raise RunError(f"manifest.csv baris {number}: source atau area salah")
        if item["layout"] not in LAYOUTS:
            raise RunError(f"{item['source']}: templat tidak dikenal")
        if LAYOUTS[item["layout"]].principal_col is not None and not item["principal_match"]:
            raise RunError(f"{item['source']}: principal_match kosong")
    jobs = [(i["source"], folder / "mentah" / i["file"].split("-")[0] / i["file"]) for i in manifest]
    jobs += [(name, folder / name) for name in MASTER_FILES]
    if len(jobs) > 8:  # for a few files, starting processes costs more than it saves
        with ProcessPoolExecutor(4) as pool:
            results = list(pool.map(_read_job, jobs))
    else:
        results = list(map(_read_job, jobs))
    problems = [p for _, p in results if p]
    if problems:
        raise RunError("\n".join(problems))
    return private, manifest, {path.name: sheets for (_, path), (sheets, _) in zip(jobs, results)}


def _load_key(folder, create):
    path = folder / "secret.key"
    if not path.exists():
        if not create:
            raise RunError("secret.key belum ada, jalankan tanpa --check-same dulu")
        path.write_bytes(secrets.token_bytes(32))
    key = path.read_bytes()
    if len(key) != 32:
        raise RunError("secret.key rusak")
    return key


def _invoice_dates(rows, layout):
    role = layout.roles[layout.date_col]
    for row in rows:
        v = row[layout.date_col]
        if is_blank(v) or is_blank(row[layout.data_col]):
            continue
        if isinstance(v, datetime):
            yield v
        else:
            parts = split_role(role, v) if "{" in role else {"date": str(v)}
            parsed = parse_date(parts["date"]) if parts else None
            if parsed:
                yield parsed[0]


def _build(private, manifest, tables, key, index):
    """Return ({relative path: (kind of file, rows)}, faker), printing the row counts per source."""
    faker = Faker(key, index, private)
    dates = []
    for item in manifest:
        with guard(item["source"]):
            dates += _invoice_dates(tables[item["file"]][0][1], LAYOUTS[item["layout"]])
    try:
        shift = pick_shift(key, dates)
    except ValueError:
        raise RunError("tanggal invoice tidak muat dalam satu bulan") from None
    codes = {clean(r[4]) for r in tables["masterdata_distributor.xlsx"][0][1][1:] if r[4]}

    outputs, public = {}, [["source", "file", "area", "distributor", "layout", "principal_match"]]
    seen = Counter()
    for item in manifest:
        source, layout = item["source"], LAYOUTS[item["layout"]]
        if clean(item["code"]) not in codes:
            raise RunError(f"{source}: code tidak ada di masterdata")
        with guard(source):
            distributor = distributor_name(source)
            ctx = Context(faker, pick_factor(key, source), shift, distributor, item["principal_match"], DROP_RATE,
                          source, min(dates) + shift)
            rows, stats = transform(tables[item["file"]][0][1], layout, ctx)
        seen[source] += 1
        suffix = f"-{seen[source]}" if seen[source] > 1 else ""
        name = f"{item['area']}-{source}{suffix}.{'xls' if layout.out == 'tab' else 'xlsx'}"
        outputs[f"data/raw/{name}"] = (layout.out, rows)
        public.append([source, name, item["area"], distributor, item["layout"],
                       FAKE_PRINCIPAL if layout.principal_col is not None else ""])
        print(f"{source}{suffix}: " + ", ".join(f"{kind} {n}" for kind, n in stats.items() if n))
    outputs["data/raw/manifest.csv"] = ("csv", public)
    with guard("masterdata"):
        for name, rows in build_master(tables, manifest, faker).items():
            outputs[f"data/master/{name}.xlsx"] = ("xlsx", rows)
        outputs["data/master/customers.xlsx"] = ("xlsx", build_customers(tables, manifest, faker))
    return outputs, faker


def _write(root, outputs):
    if root.exists():
        shutil.rmtree(root)
    for rel, (kind, rows) in outputs.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with guard(path.stem):
            if kind == "tab":
                write_tab(path, rows)
            elif kind == "csv":
                with path.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerows(rows)
            else:
                write_xlsx(path, "Sheet1", rows)


def _differences(old_root, new_root):
    """Count cells that differ between two output trees."""
    def load(root):
        cells = {}
        for folder in OUTPUT_DIRS:
            for path in (root / folder).glob("*"):
                for sheet, rows in read_sheets(path):
                    cells |= {(folder, path.name, sheet, r, c): v
                              for r, row in enumerate(rows) for c, v in enumerate(row) if v is not None}
        return cells

    old, new = load(old_root), load(new_root)
    return sum(old.get(k) != new.get(k) for k in old.keys() | new.keys())


def _publish(staging, repo):
    """Swap in the new folders; put the old ones back if anything fails."""
    done = []
    try:
        for folder in OUTPUT_DIRS:
            target = repo / folder
            new, old = target.with_name(target.name + ".new"), target.with_name(target.name + ".old")
            for leftover in (new, old):
                if leftover.exists():
                    shutil.rmtree(leftover)
            shutil.copytree(staging / folder, new)
            if target.exists():
                target.rename(old)
            done.append((target, old))
            new.rename(target)
    except OSError:
        for target, old in done:
            if old.exists():
                if target.exists():
                    shutil.rmtree(target)
                old.rename(target)
        raise RunError("data/ tidak bisa diganti, tutup file yang sedang dibuka") from None
    for _, old in done:
        shutil.rmtree(old, ignore_errors=True)


def _run(folder, repo, check_same):
    private, manifest, tables = _load_private(folder)
    key = _load_key(folder, create=not check_same)
    with guard("collect"):
        identities = collect(manifest, tables, private)
        index = Index(identities)
    if not check_same:
        (folder / "identities.json").write_text(json.dumps(identities), encoding="utf-8")
    outputs, faker = _build(private, manifest, tables, key, index)
    unknown_file = folder / "unknown_words.txt"
    if faker.unknown:
        unknown_file.write_text("\n".join(sorted(faker.unknown)) + "\n", encoding="utf-8")
        raise RunError(f"{len(faker.unknown)} kata atau angka produk belum terdaftar, lihat unknown_words.txt")
    unknown_file.unlink(missing_ok=True)

    staging = folder / "_staging"
    _write(staging, outputs)
    if check_same:
        with guard("data"):
            count = _differences(repo, staging)
        shutil.rmtree(staging)
        print(f"{count} sel berbeda" if count else "sama")
        return 1 if count else 0
    with guard("scan"):
        findings = scan(staging, index) + scan(repo, index, skip=OUTPUT_DIRS)
    report(findings)
    if findings:
        print("data/ tidak diganti")
        return 1
    _publish(staging, repo)
    shutil.rmtree(staging)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Samarkan data mentah ke data/ di repo publik")
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check-same", action="store_true", help="bandingkan dengan data/ tanpa menggantinya")
    args = parser.parse_args(argv)
    try:
        with guard("gagal"):
            return _run(args.private, args.repo, args.check_same)
    except RunError as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
