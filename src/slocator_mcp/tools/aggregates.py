"""Aggregate statistics over place records.

The place-stat tools return a summary of the places a search matched: how
many there are, the rating profile, review volume, price-level mix and the
three highest-rated names. backend2 returns full feature rows, so the
aggregation happens here and the rows themselves never reach the model.

Only fields the backend already records are summarised. Every figure states
how many records it is based on: places without a rating are excluded from
the mean rather than counted as zero.
"""

from __future__ import annotations

from typing import Any

TOP_RATED_LIMIT = 3

# (label, exclusive upper bound) — ratings sit on Google's 1..5 star scale.
_RATING_BUCKETS = (
    ("1-2", 2.0),
    ("2-3", 3.0),
    ("3-4", 4.0),
    ("4-4.5", 4.5),
    ("4.5-5", None),
)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _property_value(properties: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in properties and properties[name] is not None:
            return properties[name]
    return None


def _rating_bucket(rating: float) -> str:
    for label, upper_bound in _RATING_BUCKETS:
        if upper_bound is None or rating < upper_bound:
            return label
    return _RATING_BUCKETS[-1][0]


def _top_rated_places(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Highest-rated named places; equal ratings go to the more-reviewed one.

    A 5.0 from 4 reviews should not outrank a 5.0 from 800, so review volume
    orders places that share a rating and is shown beside each rating.
    """
    ranked = []
    for feature in features:
        properties = feature.get("properties") or {}
        name = properties.get("name")
        rating = _number(properties.get("rating"))
        if not name or rating is None:
            continue
        review_count = _number(
            _property_value(properties, "user_ratings_total", "userRatingCount")
        )
        ranked.append((rating, review_count or 0.0, str(name)))
    ranked.sort(key=lambda entry: (-entry[0], -entry[1], entry[2]))
    top_places = []
    for rating, review_count, name in ranked[:TOP_RATED_LIMIT]:
        top_places.append(
            {
                "name": name,
                "rating": round(rating, 2),
                "reviews": int(review_count),
            }
        )
    return top_places


def summarise_places(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Ratings, review volume and price levels across the matched places."""
    ratings = []
    review_counts = []
    price_levels: dict[str, int] = {}
    price_level_unknown = 0

    for feature in features:
        properties = feature.get("properties") or {}
        rating = _number(properties.get("rating"))
        if rating is not None:
            ratings.append(rating)
        review_count = _number(
            _property_value(properties, "user_ratings_total", "userRatingCount")
        )
        if review_count is not None:
            review_counts.append(review_count)
        price_level = _property_value(properties, "priceLevel", "price_level")
        price_level_is_blank = isinstance(price_level, str) and not price_level.strip()
        if price_level is None or price_level_is_blank:
            price_level_unknown += 1
        else:
            label = str(price_level)
            price_levels[label] = price_levels.get(label, 0) + 1

    summary: dict[str, Any] = {
        "places_counted": len(features),
        "rating": None,
        "reviews": None,
        "price_level": {"counts": price_levels, "unknown": price_level_unknown},
        "top_rated": _top_rated_places(features),
    }
    if ratings:
        distribution = {label: 0 for label, _ in _RATING_BUCKETS}
        for rating in ratings:
            distribution[_rating_bucket(rating)] += 1
        summary["rating"] = {
            "rated": len(ratings),
            "mean": round(sum(ratings) / len(ratings), 2),
            "min": round(min(ratings), 2),
            "max": round(max(ratings), 2),
            "distribution": distribution,
        }
    if review_counts:
        summary["reviews"] = {
            "counted": len(review_counts),
            "total": int(sum(review_counts)),
            "mean": round(sum(review_counts) / len(review_counts), 2),
        }
    return summary
