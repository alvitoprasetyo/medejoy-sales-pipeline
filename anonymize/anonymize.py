"""Turn the private raw files into consistent fake ones."""
import hashlib
import hmac
import re

from anonymize.leak_check import UNITS

SYLLABLES = [c + v for c in "BDGJKLMNPRSTW" for v in "AIUEO"]
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STORE_PREFIXES = ["TOKO", "TK", "UD", "WARUNG", "CV"]
MAX_TRIES = 5000
PHONE = re.compile(r"(?:\+?62|0)[ .-]?8(?:[ .-]?\d){7,11}")


class UnknownWord(Exception):
    """A product word nobody has reviewed yet. The message never contains it."""

    def __init__(self):
        super().__init__("kata produk belum terdaftar")


class Faker:
    def __init__(self, key, index, private):
        self.key, self.index = key, index
        self.words = {" ".join(k.upper().split()): v for k, v in private["words"].items()}
        self.weights = {int(k): int(v) for k, v in private["weights"].items()}
        self.counts = set(map(int, private["counts"]))
        self.unknown = set()
        self._memo, self._used = {}, set()
        words = sorted(self.words, key=len, reverse=True)
        known = "|".join(r"\s+".join(map(re.escape, w.split())) for w in words)
        self._token = re.compile(
            (rf"(?<![^\W\d_])(?P<known>{known})(?:(?=X\d)|(?![^\W\d_]))|" if known else "")
            + r"(?P<number>\d+(?:[.,]\d+)?)|(?P<word>[^\W\d_]+?(?=X\d)|[^\W\d_]+)", re.I)

    def digest(self, *parts):
        return hmac.new(self.key, "|".join(map(str, parts)).encode(), hashlib.sha256).digest()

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
        return self._unique("name", "", _identity(v), lambda d, _: f"{_pick(STORE_PREFIXES, d[9])} {_word(d, 3)}")

    def person(self, v):
        return self._unique("person", "", _identity(v), lambda d, _: _word(d, 3))

    def company(self, v):
        return self._unique("company", "", _identity(v), lambda d, _: f"CV. {_word(d, 3)} {_word(d[4:], 2)}")

    def addr(self, v):
        return self._unique("addr", "", _identity(v), lambda d, _: f"JL {_word(d, 3)} {d[9] % 200 + 1}")

    def code(self, v, scope):
        """Letters become letters, digits become digits, the rest stays."""
        text = " ".join(str(v).upper().split())

        def build(digest, extra):
            stream = _byte_stream(digest)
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


def _identity(v):
    """Same store, same key: ignore case, spacing, phone numbers and trailing marks."""
    text = PHONE.sub(" ", str(v).upper())
    return " ".join(re.sub(r"[()|*]", " ", text).split()).strip(" -.,/") or "-"


def _pick(options, byte):
    return options[byte % len(options)]


def _word(digest, syllables):
    return "".join(_pick(SYLLABLES, b) for b in digest[:syllables])


def _byte_stream(digest):
    while True:
        yield from digest
        digest = hashlib.sha256(digest).digest()
