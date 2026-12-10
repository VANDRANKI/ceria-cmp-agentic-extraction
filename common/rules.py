"""Access to the rule tables in rules/.

The cleaning rules (chemical forms, roles, units, aliases and vocabularies) are kept as data
files rather than code.
"""

import csv
import re
import unicodedata
from functools import lru_cache

import yaml

from common.config import REPO_ROOT

RULES_DIR = REPO_ROOT / "rules"

SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-")
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
DASHES = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2010": "-", "\u2011": "-"})


def _yaml(name: str) -> dict:
    with open(RULES_DIR / name, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _csv(name: str) -> list[dict]:
    with open(RULES_DIR / name, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@lru_cache(maxsize=None)
def key_aliases() -> dict:
    """Raw paths and figure labels mapped to canonical paths (rules/key_aliases.yaml)."""
    return _yaml("key_aliases.yaml")


@lru_cache(maxsize=None)
def unit_rules() -> dict:
    """Unit spellings and the fields converted to canonical units (rules/unit_conversions.yaml)."""
    return _yaml("unit_conversions.yaml")


@lru_cache(maxsize=None)
def vocabularies() -> dict:
    """Synonyms of enumerated and controlled-vocabulary values (rules/vocabularies.yaml)."""
    return _yaml("vocabularies.yaml")


@lru_cache(maxsize=None)
def canonical_forms() -> list[dict]:
    """Reported chemical forms and their canonical forms (rules/canonical_forms.csv)."""
    return _csv("canonical_forms.csv")


@lru_cache(maxsize=None)
def entity_roles() -> dict[str, dict]:
    """Chemical class, host precursor group and PubChem name per canonical form."""
    return {row["canonical"]: row for row in _csv("entity_roles.csv")}


@lru_cache(maxsize=None)
def atomic_weights() -> dict[str, float]:
    """Standard atomic weights in g/mol (rules/atomic_weights.csv)."""
    return {row["symbol"]: float(row["weight"]) for row in _csv("atomic_weights.csv")}


def plain_text(text: str) -> str:
    """Return text with subscripts, superscripts and dashes written as ASCII digits and '-'."""
    return text.translate(SUBSCRIPTS).translate(SUPERSCRIPTS).translate(DASHES)


def term_key(text: str) -> str:
    """Matching key for vocabulary terms: case-folded, hyphens and underscores read as spaces."""
    text = unicodedata.normalize("NFKC", plain_text(str(text))).casefold()
    return re.sub(r"[\s_-]+", " ", text).strip()
