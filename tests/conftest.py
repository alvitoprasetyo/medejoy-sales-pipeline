"""Shared fixtures. All data here is made up."""
import pytest

from anonymize.anonymize import Faker
from anonymize.leak_check import Index

KEY = b"k" * 32
PRIVATE = {
    "words": {"MEREKX": "MEDEJOY", "LATTE": "ROASTED", "CLT": "RSTD", "GREEN TEA": "SALTED",
              "KEJU": "=", "PCS": "=", "CTN": "=", "JUAL": "="},
    "weights": {"60": "54", "30": "24", "20": "12", "2000": "1000"},
    "counts": [6, 10, 20, 48],
    "strict": ["MEREKX"],
}


@pytest.fixture
def faker():
    return Faker(KEY, Index({}), PRIVATE)
