"""Find real identities in the public repo. Reports locations and kinds, never values."""
import re
from collections import defaultdict
from pathlib import PurePath

from anonymize.layouts import LAYOUTS, Layout

PATTERNS = {
    "nomor HP": r"(?<!\d)(?<!\d\.)(?:\+?62|0)[ -]?8(?:[ -]?\d){7,11}(?!\d|\.\d)",
    "16 digit (KTP)": r"(?<!\d)(?<!\d\.)(?!99)\d{16}(?!\d)",
    "NPWP": r"(?<!\d)(?<!\d\.)(?:\d\d\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}|\d{15})(?!\d)",
}
PATTERNS = {kind: re.compile(p) for kind, p in PATTERNS.items()}
PARTS = re.compile(r" - |[/|\n()]")
CODE = re.compile(r"[A-Z0-9](?:[A-Z0-9./#_-]*[A-Z0-9])?")
# "01/May/2026" must not look like a source code called "may"
DATE = re.compile(r"\b\d{1,2}([/ -])(?:JAN|FEB|MAR|APR|MEI|MAY|JUN|JUL|AGU|AUG|SEP|OKT|OCT|NOV|DES|DEC)\1\d{4}\b")

UNITS = {"GR", "GRAM", "GRM", "G", "KG"}
MONTHS = "JAN FEB MAR APR MEI MAY JUN JUL AGU AUG SEP OKT OCT NOV DES DEC".split()
PLACE_TITLES = {"area", "kota", "sales district", "wilayah", "sales area"}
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
    public_words = {t for w, v in words.items() if v == "=" for t in tokens(w)} | {"X", *UNITS, *MONTHS}
    public_texts = {clean(t) for layout in layouts.values()
                    for t in [*filter(None, layout.header), *layout.titles.values(), layout.sheet]}
    texts, places, own = set(), set(), {}

    def add(value, code=False):
        text = clean(value)
        if code:
            if sum(c.isdigit() for c in text) >= 4 or not NUMERIC.fullmatch(text):
                texts.add(text)
            return
        whole = {text, clean(PATTERNS["nomor HP"].sub(" ", text))}
        for t in whole | set(PARTS.split(text)):
            t = clean(t).strip(" -.,()|*")
            if t and t not in public_texts and _is_identity(t, public_words, t in whole):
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
                codes[clean(record["code"])] = sorted(clean(record[t]) for t in ("kota", "sales district") if record[t])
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
        own[item["source"]] = codes.get(clean(item["code"]), [])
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
                    if v is not None:
                        _add_cell(add, v, kinds.get(col, set()))

    return {"texts": sorted(texts - places), "strict": sorted(map(clean, private["strict"])), "own": own,
            "flavors": sorted(w for w, v in words.items() if v != "=" and w not in map(clean, private["strict"])),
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
