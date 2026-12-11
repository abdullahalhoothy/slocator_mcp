"""Category names: the platform's vocabulary, and exact-match validation.

backend2 prices and searches by canonical category names and rejects anything
else. This module does not try to guess what a user's wording means. Instead
the real vocabulary is published through the ``list_categories`` tool, and a
search must use a name that exists in it.

Mapping everyday language onto a canonical name is the model's job: it has the
language understanding, and ``list_categories`` gives it the ground truth.
Guessing on the server means an ever-growing word list that silently maps to
the wrong category the moment a term is not covered.
"""

from __future__ import annotations

import re
from typing import Any

from fastmcp.exceptions import ToolError

from .context import ToolContext, unwrap

_OPERATORS = {"and", "or", "not", "but"}
_TOKEN = re.compile(r"@[^@]+@|[()]|\b[\w\-']+\b", re.IGNORECASE)

_CATEGORY_CACHE: set[str] | None = None


async def known_categories(ctx: ToolContext) -> set[str] | None:
    """The platform's canonical categories, cached after the first success.

    ``None`` means the list could not be fetched; callers treat that as "no
    validation available" rather than failing the search.
    """
    global _CATEGORY_CACHE
    if _CATEGORY_CACHE is not None:
        return _CATEGORY_CACHE
    try:
        payload = unwrap(
            await ctx.call_raw(
                "/fastapi/nearby_categories", {}, message="Categories", method="GET"
            )
        )
        terms = flatten_category_dict(payload)
        if terms:
            _CATEGORY_CACHE = terms
            return terms
    except ToolError:
        pass
    return None


def flatten_category_dict(payload: Any) -> set[str]:
    """Flatten backend2's ``nearby_categories`` payload to canonical terms."""
    terms: set[str] = set()
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, list):
                terms.update(str(v).lower() for v in value)
            elif isinstance(value, dict):
                terms.update(flatten_category_dict(value))
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, str):
                terms.add(item.lower())
            elif isinstance(item, dict):
                terms.update(flatten_category_dict(item))
    return terms


def normalise_category(term: str) -> str:
    """Canonical spelling: lower case, spaces become underscores."""
    return re.sub(r"\s+", "_", term.strip().lower())


def validate_category(boolean_query: str, vocabulary: set[str] | None) -> str:
    """Return the query with canonical spelling, or raise a helpful ToolError.

    Only exact names are accepted. When one is missing, the error names the
    offending term and points at ``list_categories``, so the model can look up
    the real name instead of the server guessing at it.
    """
    if vocabulary is None:
        return boolean_query

    whole = normalise_category(boolean_query)
    if whole in vocabulary:
        return whole

    atoms = [match.group(0) for match in _TOKEN.finditer(boolean_query)]
    terms = [
        atom
        for atom in atoms
        if atom not in "()"
        and not atom.startswith("@")
        and atom.lower() not in _OPERATORS
    ]
    unknown = [
        term for term in terms if normalise_category(term) not in vocabulary
    ]
    if not unknown:
        return " ".join(normalise_category(t) if t in terms else t for t in atoms)

    hints: list[str] = []
    for term in unknown:
        needle = normalise_category(term)
        close = [name for name in sorted(vocabulary) if needle in name][:4]
        hints.append(
            f"'{term}'" + (f" (contains: {', '.join(close)})" if close else "")
        )

    raise ToolError(
        f"Unknown category: {'; '.join(hints)}. Call list_categories to see "
        "the exact category names this platform accepts."
    )
