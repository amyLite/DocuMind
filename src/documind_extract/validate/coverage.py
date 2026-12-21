"""Describe the limits of the scan separately from detected discrepancies."""

import re
from collections.abc import Sequence

from ..schemas import Check, Coverage, Table
from .common import Item


def coverage(
    items: Sequence[Item],
    tables: Sequence[Table],
    checks: Sequence[Check],
    warnings: Sequence[str],
    fields: Item,
) -> Coverage:
    checked = {
        int(m[1])
        for c in checks
        if c.outcome != "unknown"
        and (m := re.match(r"item_(\d+)_", c.id))
        and int(m[1]) <= len(items)
    }
    gaps = []
    unresolved = {
        int(m[1])
        for c in checks
        if c.outcome == "unknown"
        and not c.id.endswith("__product")
        and (m := re.match(r"item_(\d+)_.*__", c.id))
    }
    if any(c.outcome == "unknown" and c.id.endswith("__product") for c in checks):
        gaps.append("A limit or adjustment may explain a printed calculation. Check the agreement.")
    if unresolved:
        checked.difference_update(unresolved)
        gaps.append("Verify lot, period, units and matching contract terms for unresolved rows.")

    conditions = [c for c in checks if c.id.startswith("condition_") and c.outcome == "unknown"]
    if conditions:
        count = len(conditions)
        gaps.append(
            f"{count} billing condition{'s' if count != 1 else ''} unresolved. "
            "Review the agreement and affected charges."
        )
    unknown = sum(c.outcome == "unknown" for c in checks)
    unexplained = sum(t.role == "unclassified" for t in tables)
    observed = sum(len(t.rows) for t in tables if t.role == "charges")
    if not any((amount := r.get("amount")) and amount.value is not None for r in items):
        gaps.append("No readable charge amounts. Verify the original invoice.")
    elif observed > len(items):
        gaps.append("Some detected table rows were not mapped to line items.")
    if items and len(checked) < len(items):
        gaps.append("Some rows have no individual arithmetic or contract check.")
    if any(
        any(
            not (v := r.get(k)) or v.value is None
            for k in ("quantity", "unit_price", "amount")
            if k in r
        )
        for r in items
    ):
        gaps.append("Some charge cells are missing or unreadable. Check the printed rows.")
    if any(
        len(r) >= 4
        and "amount" in r
        and "quantity" not in r
        and "unit_price" not in r
        and i not in checked
        for i, r in enumerate(items, 1)
    ):
        gaps.append("The amount is visible but the quantity and rate columns are unclear.")
    if unexplained:
        gaps.append("Some tables could not be classified. Inspect their original columns.")
    if any(w.endswith("_no_readable_text") for w in warnings):
        gaps.append("OCR could not read part of this document.")
    if unknown:
        gaps.append("Some checks lack enough evidence to reach a result.")
    for warning in warnings:
        if warning.startswith("local_ai_") and not warning.startswith("local_ai_mapped_"):
            gaps.append(
                {
                    "local_ai_timeout": "Local AI timed out. Check unresolved terms.",
                    "local_ai_unavailable": "Local AI is unavailable. Check unresolved terms.",
                    "local_ai_unverified": "The local AI proposal could not be verified.",
                }.get(warning, "Verify the contract terms.")
            )
    if "tariff_heading" in fields:
        from .tariff import PATTERNS

        if any(
            k.startswith("tariff_") and k[7:] not in {*PATTERNS, "heading", "order"} for k in fields
        ):
            gaps.append("Some tariff terms are unsupported. Review the printed schedule.")
    supported = (
        {"carriage", "freight", "screening", "documentation", "settlement"}
        if any("shipment" in row for row in items)
        else set()
    )
    if any("__" in c.id for c in checks):
        supported.update(
            {
                "screening",
                "freight",
                "labour",
                "hire",
                "purchase",
                "filing",
                "exchange",
                "journal",
                "deposit",
            }
        )
    if any(
        k.startswith("terms_")
        and k[6:] not in supported
        and k[6:]
        not in {
            "base_freight",
            "fuel",
            "handling",
            "storage",
            "transfer",
            "special_services",
            "credits",
            "advance",
        }
        for k in fields
    ):
        gaps.append("Some contract clauses have no supported rule.")
    if any(not (v := fields.get(k)) or v.value is None for k in ("currency", "total")):
        gaps.append("Verify the currency and printed invoice total.")
    return Coverage(
        charge_rows=len(items),
        checked_rows=len(checked),
        unresolved_checks=unknown,
        unclassified_tables=unexplained,
        gaps=tuple(gaps),
    )


def check_counts(checks: Sequence[Check]) -> dict[str, dict[str, int]]:
    """Report distinct dimensions without changing the persisted v1 draft format."""
    counts = {
        k: dict(applicable=0, tested=0, failed=0, unresolved=0)
        for k in ("arithmetic", "contract", "reconciliation")
    }
    for c in checks:
        if c.id in {
            "corrected_payable",
            "corrected_total",
        }:  # Net impact, not another independent issue.
            continue
        if c.id.endswith(("__sum", "__product")):
            group = "arithmetic"
        elif "__" in c.id and (
            c.id.startswith(("condition_", "item_")) or c.id == "amount_paid__deposit"
        ):
            group = "contract"
        elif c.id.startswith("item_"):
            group = "arithmetic" if c.id.endswith(("_amount", "_gross")) else "contract"
        else:
            group = "reconciliation"
        tally = counts[group]
        tally["applicable"] += 1
        tally["tested"] += int(c.outcome != "unknown")
        tally["failed"] += int(c.outcome == "fail")
        tally["unresolved"] += int(c.outcome == "unknown")
    return counts
