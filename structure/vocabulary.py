"""Canonical terms for enumerated fields and controlled vocabularies (rules/vocabularies.yaml)."""

from functools import lru_cache

from common.rules import term_key, vocabularies


@lru_cache(maxsize=None)
def _synonyms(field: str) -> dict[str, str]:
    table = {}
    for canonical, spellings in (vocabularies().get(field) or {}).items():
        for spelling in [canonical, *spellings]:
            table[term_key(spelling)] = canonical
    return table


def has_vocabulary(field: str) -> bool:
    """Return True when rules/vocabularies.yaml lists terms for the field."""
    return bool(vocabularies().get(field))


def canonical_term(field: str, value: str) -> str | None:
    """Return the canonical term for a reported value, or None when no term matches."""
    return _synonyms(field).get(term_key(value))
