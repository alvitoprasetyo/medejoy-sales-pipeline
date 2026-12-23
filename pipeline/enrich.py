"""Match products, convert units to pieces and build the 24 output columns."""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import median

from anonymize.anonymize import is_blank, store_key
from anonymize.leak_check import clean
from pipeline.sources import INCL, number

COLUMNS = ("area distributor customer_number channel city sales_district salesman_name date year month product_code "
           "product_name packaging weight_gram flavor qty uom qty_pcs unit_price discount dpp vat net_price type").split()
UNITS = {u: std for std, names in {"PCS": "PCS PCH POUCH BAG", "PACK": "PACK PAK", "CRT": "CRT CTN KARTON KRT DUS",
                                   "PACK/CRT": "PACK/CRT"}.items() for u in names.split()}
CARTON_BY_PRICE = "satuan diubah ke karton karena harganya"
NEW_STORE = "kosong"  # channel of a customer that is not in the customer list yet
WEIGHT = re.compile(r"(?<![\d.,])(\d+)\s*(KG|GRAM|GRM|GR|G)(?![A-WYZ])")


@dataclass(frozen=True)
class Product:
    code: str | None
    name: str
    packaging: str | None = None
    weight_gram: int | None = None
    flavor: str | None = None
    pcs_per_crt: float | None = None
    pcs_per_pack: float | None = None
    deduction: bool = False


class Matcher:
    """Find the product behind a messy name. All words and weights come from product_rules.json."""

    def __init__(self, rules, products_by_area):
        self.price_marks = [re.compile(p) for p in rules["price_marks"]]
        self.patterns = [(re.compile(rf"(?<!\d)(?:{pack})(?!\d)"), int(grams)) for pack, grams in rules["patterns"]]
        self.weights = {written: int(w) for w, group in rules["weights"].items() for written in group}
        self.flavors = [(re.compile(rf"(?<![A-Z]){re.escape(clean(a))}(?![A-Z])"), flavor)
                        for flavor, aliases in rules["flavors"].items() for a in aliases]
        self.default_flavor = {int(w): f for w, f in rules["default_flavor"].items()}
        self.deduction_word = clean(rules["deduction_word"])
        self.deductions, groups = {}, defaultdict(list)
        for rows in products_by_area.values():
            for r in rows:
                if self.deduction_word in clean(r["product_name"]):
                    self.deductions.setdefault(clean(r["product_name"]), Product(
                        r["product_id"], r["product_name"], r["packaging"], self._weight(clean(r["gramasi"])),
                        deduction=True))
                else:
                    key = self._weight(clean(r["gramasi"])), self._flavor(clean(r["varian"])) or clean(r["varian"])
                    groups[key].append(r)
        # the areas disagree on some codes: every product gets the values most areas use
        self.products = {(w, f): Product(_most(g, "product_id"), _most(g, "product_name"), _most(g, "packaging"), w, f,
                                         number(_most(g, "pcs_per_crt")), number(_most(g, "pcs_per_pack")))
                         for (w, f), g in groups.items()}
        codes = Counter(p.code for p in self.products.values())
        self.conflicts = [c for c, n in codes.items() if n > 1]

    def match(self, text):
        text = clean(text)
        if self.deduction_word in text:
            return self.deductions.get(text) or Product(None, "*" + text, deduction=True)
        for mark in self.price_marks:
            text = mark.sub(" ", text)
        weight = self._weight(text)
        return self.products.get((weight, self._flavor(text) or self.default_flavor.get(weight)))

    def _weight(self, text):
        for pattern, weight in self.patterns:
            if pattern.search(text):
                return weight
        for n, unit in WEIGHT.findall(text):
            grams = int(n) * (1000 if unit == "KG" else 1)
            if grams in self.weights:
                return self.weights[grams]
        # a bare 1000 or 2000 is a price
        return next((self.weights[int(n)] for n in re.findall(r"\d+", text) if len(n) < 4 and int(n) in self.weights), None)

    def _flavor(self, text):
        """The flavor written first wins, for example CHEESE in "CHEESE 100GR 48/ROASTED"."""
        found = [(m.start(), flavor) for pattern, flavor in self.flavors if (m := pattern.search(text))]
        return min(found)[1] if found else None


def _most(rows, field):
    return Counter(r[field] for r in rows).most_common(1)[0][0]


def enrich(rec, item, matcher, distributors):
    """Return the output row and its problems as (kind, example) pairs."""
    issues = []
    product = matcher.match(rec["raw_product"])
    if product is None or product.code is None:
        issues.append(("produk tidak dikenal", rec["raw_product"]))
        product = product or Product(None, "*" + rec["raw_product"])
    qty, dpp, vat = rec["qty"], _money(rec["dpp"]), _money(rec["vat"])
    uom, qty_pcs = _pieces(qty, rec["unit"], product, issues)
    if product.deduction:  # a price cut booked as an item: no goods moved
        qty, uom, qty_pcs = 0, None, 0
    gross = rec["gross"]
    if gross is None:
        gross = _undo_discount(rec["dpp"], rec["qty"], rec["disc"], product, issues)
    unit_price = round(gross / qty, 8) if qty else None
    if product.deduction:
        kind = "I"
    else:
        kind = "R" if qty < 0 or dpp < 0 else "B" if dpp == 0 else "I"
    master = distributors[item.source]
    channels = master["channels"]
    channel = (channels.get(("number", clean(rec["customer_number"])))
               or channels.get(("name", store_key(rec["store"])), NEW_STORE))
    values = [item.area.capitalize(), master["distributor"], rec["customer_number"], channel, master["city"],
              master["sales_district"], rec["salesman_name"], rec["date"], rec["date"].year, rec["date"].month, product.code, product.name,
              product.packaging, product.weight_gram, product.flavor, _tidy(qty), uom, _tidy(qty_pcs), _tidy(unit_price),
              _money(qty * (unit_price or 0) - dpp), dpp, vat, _money(dpp + vat), kind]
    return dict(zip(COLUMNS, values)), issues


def _pieces(qty, unit, product, issues):
    """Return (standard unit, quantity in pieces)."""
    uom = UNITS.get(clean(unit))
    if uom is None:
        issues.append(("satuan tidak dikenal", unit or "(kosong)"))
        return None, None
    if uom == "PACK/CRT":
        uom = "PACK" if product.pcs_per_pack else "CRT"
    elif uom == "PACK" and product.code and not product.pcs_per_pack:
        uom = "PCS"
    size = {"PCS": 1, "PACK": product.pcs_per_pack, "CRT": product.pcs_per_crt}[uom]
    return uom, None if size is None else round(qty * size, 4)


def cartons_by_price(rows, matcher):
    """Rows counted per pack only because their file has no unit: one that costs a full carton is a carton.

    Changes those rows and returns them. The money stays the same."""
    sizes = {p.code: p for p in matcher.products.values()}
    priced = defaultdict(list)
    for row in rows:
        if row["uom"] == "PACK" and row["unit_price"]:
            priced[row["product_code"]].append(row)
    changed = []
    for code, group in priced.items():
        product = sizes[code]
        if not product.pcs_per_crt:
            continue
        carton = median(r["unit_price"] for r in group) * product.pcs_per_crt / product.pcs_per_pack
        for row in group:
            if math.isclose(row["unit_price"], carton, rel_tol=0.01) and product.pcs_per_crt > product.pcs_per_pack:
                row["uom"], row["qty_pcs"] = "CRT", _tidy(round(row["qty"] * product.pcs_per_crt, 4))
                changed.append(row)
    return changed


def _undo_discount(dpp, qty, disc, product, issues):
    """Value before discount. "#N+P" = N rupiah per carton with tax, then P percent."""
    if is_blank(disc) or not qty:
        return dpp
    price = dpp / qty
    for part in reversed(str(disc).split("+")):
        value = number(part.strip().lstrip("#"))
        if value is None or ("#" in part and not product.pcs_per_crt) or ("#" not in part and not 0 <= value < 100):
            issues.append(("diskon tidak terbaca", str(disc)))
            return dpp
        price = price + value / INCL / product.pcs_per_crt if "#" in part else price / (1 - value / 100)
    return price * qty


def _money(v):
    return _tidy(round(v, 4))


def _tidy(v):
    """Whole numbers without ".0"; also turns -0.0 into 0."""
    return int(v) if v is not None and math.isfinite(v) and v == int(v) else v
