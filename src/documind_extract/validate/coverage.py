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
    unknown = sum(c.outcome == "unknown" for c in checks)
    unexplained = sum(t.role == "unclassified" for t in tables)
    observed = sum(len(t.rows) for t in tables if t.role == "charges")
    if not any((amount := r.get("amount")) and amount.value is not None for r in items):
        gaps.append("No readable charge amounts. Verify the original invoice.")
    elif observed > len(items):
        gaps.append("Some detected table rows were not mapped to line items.")
    if items and len(checked) < len(items):
        gaps.append("Some rows have no individual arithmetic or contract check.")
    if unexplained:
        gaps.append("Some tables could not be classified. Inspect their original columns.")
    if any(w.endswith("_no_readable_text") for w in warnings):
        gaps.append("OCR could not read part of this document.")
    if unknown:
        gaps.append("Some checks lack enough evidence to reach a result.")
    if any(
        k.startswith("terms_")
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
