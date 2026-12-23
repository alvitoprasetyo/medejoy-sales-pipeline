"""One rule per layout: which columns hold quantity, value and tax.

Columns count from 0. dpp = value without tax. gross = value before discount, without tax;
None when it follows from the discount text and the product (see enrich).
"""
import hashlib
import math
import re
from collections import namedtuple
from datetime import datetime

from anonymize.anonymize import RunError, is_blank, is_number, parse_date, split_role, store_key
from anonymize.layouts import LAYOUTS, Layout

VAT = 0.11
INCL = 1 + VAT
ZERO = "qty dan nilai nol"
Amounts = namedtuple("Amounts", "qty unit dpp vat gross disc", defaults=(None,))
Value = namedtuple("Value", "column with_vat")

# raw column that must add up to the result, for the reconciliation
SOURCE_VALUE = {
    "L01": Value(24, True), "L02": Value(39, False), "L03": Value(16, True), "L04": Value(12, True),
    "L05": Value(54, False), "L06": Value(17, True), "L07": Value(19, True), "L08": Value(18, True),
    "L09": Value(8, True), "L10": Value(6, True), "L11": Value(9, True), "L12": Value(10, True),
    "L13": Value(39, True), "L14": Value(38, False), "L15": Value(43, True), "L16": Value(24, True),
    "L17": Value(21, False), "L18": Value(11, True), "L19": Value(13, True), "L20": Value(16, False),
    "L21": Value(17, True), "L22": Value(13, True)}
ALT_VALUE = 39  # L15, second column order


def value_of(cells, layout_name, alt=False):
    """Money of a raw row, 0 when its value column holds no number."""
    return number(cells[ALT_VALUE if alt else SOURCE_VALUE[layout_name].column]) or 0.0


def number(v):
    """Return a float, or None when v is not one clear number."""
    if is_number(v):
        return float(v)
    text = str(v or "").strip()
    if m := re.fullmatch(r"\((.+)\)", text):  # accounting style minus
        text = "-" + m[1]
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d+|-?\d+,(\d{1,2}|\d{4,})", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+\.\d+", text):
        text = text.replace(",", "")
    return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else None


def standardize(row, layout_name):
    """Return the standard record of a data row, or the reason to drop it."""
    layout, cells = LAYOUTS[layout_name], row.cells

    def num(c, v=None):
        value = number(cells[c] if v is None else v)
        if value is None:
            raise RunError(f"baris {row.number} kolom {c}: bukan angka")
        return value

    a = RULES[layout_name](cells, num, row.alt)
    if a.qty == 0 and a.dpp == 0 and a.vat == 0:
        return ZERO
    customer = _field(layout, cells, "cust")
    if customer is None:  # no customer code in this layout: derive one from the store name
        name = _field(layout, cells, "name")
        customer = "N" + hashlib.sha256(store_key(name).encode()).hexdigest()[:10].upper()
    status = None
    date_col = layout.date_col
    if layout_name == "L13":
        status = None if str(cells[65]).strip() == "Terkirim" else str(cells[65]).strip()
        if is_blank(cells[8]):
            date_col = 7  # not invoiced yet: use the order date
    return {"customer_number": customer, "store": _field(layout, cells, "name"), "salesman_name": _field(layout, cells, "person"),
            "date": _date(layout, cells, date_col, row.number), "raw_product": _field(layout, cells, "product"),
            "qty": a.qty, "unit": str(a.unit or "").strip(), "gross": a.gross, "dpp": a.dpp, "vat": a.vat,
            "disc": a.disc, "status": status}


def _field(layout, cells, field):
    """Return the text of a field; a product spread over several columns is joined."""
    found, present = [], False
    for c, role in layout.roles.items():
        if field not in Layout.fields(role):
            continue
        present = True
        v = cells[c]
        if is_blank(v):
            continue
        if "{" in role:
            parts = split_role(role, v)
            if parts:
                v = parts[field]
            elif field == "name":
                v = str(v).split(" /")[0]  # address without its closing mark, or no address
        found.append(" ".join(str(v).split()))
    return " ".join(found) if present else None


def _date(layout, cells, col, row_number):
    v = cells[col]
    if "{" in layout.roles[col]:
        v = (split_role(layout.roles[col], v) or {}).get("date")
    if not isinstance(v, datetime):
        v = (parse_date(str(v)) or [None])[0]
    if v is None:
        raise RunError(f"baris {row_number} kolom {col}: bukan tanggal")
    return v.date()


def _incl(value):
    """Split a value that includes tax into (dpp, vat)."""
    return value / INCL, value - value / INCL


def _strip_or_pcs(product):
    """Strips ("renceng") are counted per pack, everything else per piece."""
    return "PACK" if "RENCENG" in str(product).upper() else "PCS"


def _l01(c, n, alt):
    # shortcut: cartons unless a pouch, which enrich counts per pack when it has packs
    unit = "PACK/CRT" if "POUCH" in str(c[20]).upper() else "CRT"
    return Amounts(n(21), unit, *_incl(n(24)), n(21) * n(22) / INCL)


def _l04(c, n, alt):
    per_unit = 0 if is_blank(c[11]) else sum(n(11, part) for part in str(c[11]).split(","))
    return Amounts(n(8), c[9], *_incl(n(12)), (n(12) + n(8) * per_unit) / INCL)


def _l11(c, n, alt):
    parts = split_role(LAYOUTS["L11"].roles[7], c[7]) or {"num": "?", "word": ""}
    return Amounts(n(7, parts["num"]), parts["word"], *_incl(n(9)), (n(9) + n(8)) / INCL)


def _l13(c, n, alt):
    dpp = n(17) - n(20)
    return Amounts(n(19), "PCS", dpp, n(39) - dpp, n(17))


def _l15(c, n, alt):
    value, price = (ALT_VALUE, 31) if alt else (43, 35)
    return Amounts(n(29), c[30], *_incl(n(value)), n(29) * n(price) / INCL)


def _l19(c, n, alt):
    qty = math.copysign(n(9), n(13)) if n(13) else n(9)  # returns: total is negative, quantity is not
    return Amounts(qty, c[10], *_incl(n(13)), qty * n(11) / INCL)


def _l20(c, n, alt):
    left = math.prod(1 - n(i) / 100 for i in range(10, 15))
    gross = (n(16) + n(15)) / left if left else None
    return Amounts(n(8), c[9], n(16), n(16) * VAT, gross)


RULES = {
    "L01": _l01,
    "L02": lambda c, n, alt: Amounts(n(23), c[24], n(39), n(40), n(28)),
    "L03": lambda c, n, alt: Amounts(n(12), "PCS", n(15), n(16) - n(15), n(15) + n(13) + n(14)),
    "L04": _l04,
    "L05": lambda c, n, alt: Amounts(n(39), _strip_or_pcs(c[12]), n(54), n(55), n(43)),
    "L06": lambda c, n, alt: Amounts(n(10), c[14], *_incl(n(17)), n(10) * n(15)),
    "L07": lambda c, n, alt: Amounts(n(4), c[5], n(19) - n(18), n(18), n(4) * n(8)),
    "L08": lambda c, n, alt: Amounts(n(4), c[5], n(18) - n(17), n(17), n(4) * n(8)),
    "L09": lambda c, n, alt: Amounts(n(5), "PCS", n(7), n(8) - n(7), None, c[6]),
    "L10": lambda c, n, alt: Amounts(n(3), c[4], n(5), n(6) - n(5), n(5)),
    "L11": _l11,
    "L12": lambda c, n, alt: Amounts(n(7), "PCS", n(9), n(10) - n(9), None, c[8]),
    "L13": _l13,
    "L14": lambda c, n, alt: Amounts(n(21), _strip_or_pcs(c[17]), n(38), n(39), n(20) * n(21)),
    "L15": _l15,
    "L16": lambda c, n, alt: Amounts(n(17), c[18], *_incl(n(24)), n(17) * n(19) / INCL),
    "L17": lambda c, n, alt: Amounts(n(13), "PCS", n(21), n(21) * VAT, n(11) * n(13) / INCL),
    "L18": lambda c, n, alt: Amounts(n(8), c[9], n(10), n(11) - n(10), n(10)),
    "L19": _l19,
    "L20": _l20,
    "L21": lambda c, n, alt: Amounts(n(11), c[10], *_incl(n(17)), n(11) * n(12) / INCL),
    "L22": lambda c, n, alt: Amounts(n(11), "PCS", *_incl(n(13)), n(13) / INCL),
}
