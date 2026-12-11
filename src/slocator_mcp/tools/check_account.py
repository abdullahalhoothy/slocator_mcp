"""check_account: payment readiness and cost estimates before anything bills.

A full analysis used to fail with "No payment method attached" only at the
moment of the call. This read-only tool reports whether a payment method is
attached, the wallet balance, and — when a category/city or intelligence set
is given — what the run would cost, so the user can plan first.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .categories import known_categories, validate_category
from .context import DEFAULT_COUNTRY, ToolContext, require_city, unwrap
from .districts import ensure_covered_city

_INTELLIGENCE_NAMES = {
    "population": "Population",
    "income": "Income",
    "real_estate": "Real Estate",
}


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Check Account"))
    async def check_account(
        category: str = "",
        city_name: str = "",
        intelligences: list[str] | None = None,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Check the signed-in account before running anything billed.

        Reports whether a payment method is attached and the wallet balance.
        Optionally estimates cost: give ``category`` + ``city_name`` for a
        place-dataset estimate, and/or ``intelligences`` (any of
        ``population``, ``income``, ``real_estate``) for an analysis estimate.
        Read-only — nothing is charged.
        """
        user_id = ctx.user_id

        methods_payload = unwrap(
            await ctx.call_raw(
                "/fastapi/list_stripe_payment_methods",
                {"user_id": user_id},
                message="Payment methods",
                method="GET",
            )
        )
        methods = methods_payload if isinstance(methods_payload, list) else []
        has_payment_method = len(methods) > 0

        wallet_payload = unwrap(
            await ctx.call_raw(
                "/fastapi/fetch_wallet",
                {"user_id": user_id},
                message="Wallet balance",
                method="GET",
            )
        )
        wallet = wallet_payload if isinstance(wallet_payload, dict) else {}
        # Account identifiers belong to the token, not to the model.
        for key in ("user_id", "customer_id"):
            wallet.pop(key, None)

        result: dict[str, Any] = {
            "has_payment_method": has_payment_method,
            "payment_method_count": len(methods),
            "wallet": wallet,
            "can_run_billed_analysis": has_payment_method,
            "note": (
                None
                if has_payment_method
                else "No payment method attached: billed analyses will fail. "
                "Add one in the S Locator web app under billing settings."
            ),
        }

        unknown = [
            name for name in (intelligences or []) if name not in _INTELLIGENCE_NAMES
        ]
        if unknown:
            raise ToolError(
                f"Unknown intelligence {unknown[0]!r}. Use any of: "
                + ", ".join(sorted(_INTELLIGENCE_NAMES))
                + "."
            )
        requested_intelligences = [
            _INTELLIGENCE_NAMES[name] for name in (intelligences or [])
        ]

        estimate: dict[str, Any] | None = None
        estimate_note: str | None = None
        if category:
            # backend2 prices a search by its category name, so an unknown one
            # would silently estimate zero rather than tell the user why.
            category = validate_category(category, await known_categories(ctx))

        if category or requested_intelligences:
            # A price depends on the city, so never invent one: defaulting to
            # Riyadh would quote a cost for a city the user never mentioned.
            try:
                estimate_city = require_city(city_name)
                await ensure_covered_city(ctx, estimate_city, country_name)
            except ToolError as error:
                estimate_note = str(error)
            else:
                cart: dict[str, Any] = {
                    "user_id": user_id,
                    "city_name": estimate_city,
                    "country_name": country_name,
                    "dataset_credits": 0,
                    "intelligences": requested_intelligences,
                    "report": "",
                    "report_potential_business_type": "",
                    "promotion_code": "",
                }
                try:
                    cost = unwrap(
                        await ctx.call_raw(
                            "/fastapi/calculate_cart_cost",
                            cart,
                            message="Cost estimate",
                        )
                    )
                except ToolError as error:
                    estimate_note = f"Cost estimate failed: {error}"
                else:
                    if isinstance(cost, dict):
                        for key in ("user_id", "customer_id"):
                            cost.pop(key, None)
                        if category:
                            cost["category_query"] = category
                        estimate = cost
                        if not cost.get("total_cost"):
                            estimate_note = (
                                "The estimate priced nothing, so this run may "
                                "be free or matched no billable items."
                            )
                    else:
                        estimate_note = "The cost estimate returned no data."

        if not category and not requested_intelligences:
            estimate_note = (
                "No category or intelligences were given, so no cost estimate "
                "was requested."
            )
        result["estimate_query"] = {
            "category": category,
            "intelligences": requested_intelligences,
        }
        result["estimate"] = estimate
        result["estimate_note"] = estimate_note

        return ctx.finish(result)
