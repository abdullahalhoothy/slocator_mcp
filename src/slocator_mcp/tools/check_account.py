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
from .context import DEFAULT_COUNTRY, ToolContext, require_city, unwrap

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

        requested_intelligences = [
            _INTELLIGENCE_NAMES[i]
            for i in (intelligences or [])
            if i in _INTELLIGENCE_NAMES
        ]
        if category or requested_intelligences:
            # A price depends on the city, so never invent one: defaulting to
            # Riyadh would quote a cost for a city the user never mentioned.
            try:
                estimate_city = require_city(city_name)
            except ToolError as error:
                result["estimate_error"] = str(error)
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
                    result["estimate"] = cost
                    if category:
                        result["estimate"]["category_query"] = category
                except ToolError as error:
                    result["estimate_error"] = str(error)

        return ctx.finish(result)
