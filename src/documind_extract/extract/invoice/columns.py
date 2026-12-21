"""Check column interpretations against multiple independent printed products."""

import re
from decimal import Decimal

from ...schemas import Table
from ..layout import Line, text
from ..semantics import predict
from .totals import parse_amount

ROLES = {
    "description": "service or item description",
    "quantity": "quantity",
    "unit_price": "price per unit",
    "amount": "line amount (quantity multiplied by rate)",
}
RESERVED = {
    "tax",
    "net_amount",
    "discount",
    "fees",
    "schedule",
    "source_page",
    "sheet",
    "memo",
    "freight",
    "storage",
    "handling",
    "transfer",
    "fuel",
}


def supported(table: Table, columns: list[str]) -> bool:
    """Require repeated source relationships. Never construct a cell from a prediction."""
    hits = 0
    distinct = set()
    currencies: set[str] = set()
    for row in table.rows:
        data = {k: c.raw for k, c in zip(columns, row, strict=True) if c}
        if not re.search(r"[a-zA-Z]{2}", data.get("description", "")):
            continue
        qty = data.get("quantity", "")
        price, code = parse_amount(data.get("unit_price", ""))
        amount, other = parse_amount(data.get("amount", ""))
        currencies.update(c for c in (code, other) if c)
        if len(currencies) > 1:
            return False
        if not re.fullmatch(r"\d{1,9}(?:\.\d{1,4})?", qty) or price is None or amount is None:
            continue
        if price and Decimal(qty) * price == amount:
            hits += 1
            distinct.add((price, amount))
    return len(distinct) >= 2 and hits * 3 >= len(table.rows) * 2


def infer(table: Table, columns: list[str]) -> tuple[str, ...]:
    """Require both a unique role assignment and repeated numerical evidence."""
    missing = ROLES.keys() - set(columns)
    if len(missing) >= 3:
        return joint(table, columns)
    if not missing or len(table.rows) < 2 or len(columns) > 16 or RESERVED.intersection(columns):
        return ()
    proposed = columns.copy()
    for i, key in enumerate(columns):
        if key in ROLES or "_" not in key:
            continue
        guess = predict(table.headers[i].raw)
        if guess and guess.role in missing:
            proposed[i] = guess.role
    if any(proposed.count(role) != 1 for role in ROLES):
        return ()
    if not supported(table, proposed):
        return ()
    # A second plausible amount with an identical product is ambiguous.
    for role in missing:
        for i, other in enumerate(proposed):
            if other in ROLES or other in {
                "unit",
                "sku",
                "line_number",
                "lot",
                "term",
                "air_waybill",
            }:
                continue
            alternative = proposed.copy()
            alternative[proposed.index(role)] = "unused"
            alternative[i] = role
            if supported(table, alternative):
                return ()
    return tuple(proposed)


_EXCLUDE = re.compile(
    r"\b(?:tax|vat|rebate|code|ref|reference|balance|discount|date|id|deposit|paid|"
    r"credit|debit|estimate|estimated|previous|forecast|fee|fees|surcharge|net|gross|"
    r"outstanding|refund|due|optional|adjustment|example|proposed|sample)\b",
    re.I,
)


def eligible(heading: str) -> bool:
    return bool(
        re.fullmatch(r"[a-zA-Z][a-zA-Z ./-]{1,35}", heading) and not _EXCLUDE.search(heading)
    )


def by_subtotal(table: Table, columns: list[str], footer: Line) -> tuple[str, ...]:
    """Recover an unseen amount heading using two independent constraints.

    A simple four-column grid must have known operands, repeated products,
    and every printed amount must sum to the immediately following subtotal.
    No similar-text match, assumption about column order or global total.
    """
    if len(columns) == 4 and len(table.rows) >= 3 and len(ROLES.keys() - set(columns)) >= 3:
        return _partial(table, columns, footer)
    if len(columns) != 4 or len(table.rows) < 3 or ROLES.keys() - set(columns) != {"amount"}:
        return ()
    index = next(i for i, role in enumerate(columns) if role not in ROLES)
    if columns[index] in RESERVED | {
        "line_number",
        "unit",
        "lot",
        "term",
        "sku",
        "air_waybill",
    } or not eligible(table.headers[index].raw):
        return ()
    match = re.fullmatch(r"sub ?total *:? *(.+)", text(footer), re.I)
    if not match:
        return ()
    subtotal, code = parse_amount(match[1])
    if subtotal is None:
        return ()
    proposed = columns.copy()
    proposed[index] = "amount"
    total = Decimal(0)
    currencies = {code} if code else set()
    price_index = columns.index("unit_price")
    for row in table.rows:
        price = row[price_index]
        if price and (unit_currency := parse_amount(price.raw)[1]):
            currencies.add(unit_currency)
        cell = row[index]
        amount, currency = parse_amount(cell.raw) if cell else (None, None)
        if amount is None:
            return ()
        if currency:
            currencies.add(currency)
        total += amount
    if total != subtotal or len(currencies) > 1 or not supported(table, proposed):
        return ()
    return tuple(proposed)


def joint(table: Table, columns: list[str], *, proposal: bool = False) -> tuple[str, ...]:
    """Look for a unique, independently oriented product in an unfamiliar grid.

    A rate heading fixes operand direction. A second amount consistent with
    those products blocks recovery, even when its heading is less familiar.
    """
    from itertools import product
    from math import prod

    if (
        len(ROLES.keys() - set(columns)) < 3
        or not 4 <= len(columns) <= 16
        or not 3 <= len(table.rows) <= 250
        or (RESERVED - {"tax"}).intersection(columns)
    ):
        return ()
    candidates: dict[str, list[int]] = {role: [] for role in ROLES}
    amounts = set()
    for i, key in enumerate(columns):
        if key in ROLES:
            candidates[key].append(i)
            if key == "amount":
                amounts.add(i)
            continue
        raw = table.headers[i].raw
        if not eligible(raw) or key in {"unit", "sku", "line_number", "lot", "term", "air_waybill"}:
            continue
        cells = [c.raw for r in table.rows if (c := r[i])]
        if len(cells) * 3 < len(table.rows) * 2:
            continue
        numeric = sum(parse_amount(x)[0] is not None for x in cells)
        if not numeric and all(re.search(r"[A-Za-z]{2}", x) for x in cells):
            candidates["description"].append(i)
            continue
        if numeric * 3 < len(cells) * 2:
            continue
        prediction = predict(raw)
        role = prediction.role if prediction else None
        if role == "unit_price" or re.fullmatch(
            r"(?:(?:price|cost|rate) )?(?:per |/ ?)[a-z]{2,16}", raw, re.I
        ):
            candidates["unit_price"].append(i)
            continue
        if role == "amount" or re.search(r"\b(?:amount|charge|total|value|cost)$", raw, re.I):
            amounts.add(i)
        elif all(re.fullmatch(r"\d{1,9}(?:\.\d{1,4})?", x) for x in cells):
            candidates["quantity"].append(i)
        candidates["amount"].append(i)
    for role in ROLES:
        if role in columns and role != "amount":
            candidates[role] = [columns.index(role)]
    sizes = [len(v) for v in candidates.values()]
    if min(sizes) == 0 or max(sizes) > 3 or prod(sizes) > 32:
        return ()
    matches = []
    for indices in product(*candidates.values()):
        if len(set(indices)) != 4:
            continue
        mapped = columns.copy()
        for role, i in zip(ROLES, indices, strict=True):
            mapped[i] = role
        if all(mapped.count(role) == 1 for role in ROLES) and supported(table, mapped):
            matches.append(tuple(mapped))
    if len(matches) != 1:
        return ()
    match = matches[0]
    return match if proposal or match.index("amount") in amounts else ()


def _partial(table: Table, columns: list[str], footer: Line) -> tuple[str, ...]:
    """Keep a supported amount when a product cannot distinguish its operands."""
    if not all(eligible(h.raw) for h in table.headers) or set(columns) & RESERVED:
        return ()
    match = re.fullmatch(r"sub ?total *:? *(.+)", text(footer), re.I)
    if not match:
        return ()
    subtotal, code = parse_amount(match[1])
    if subtotal is None:
        return ()
    descriptions = []
    amounts = []
    for j, h in enumerate(table.headers):
        cells = [c.raw for r in table.rows if (c := r[j])]
        if len(cells) != len(table.rows):
            return ()
        if all(re.search("[a-zA-Z]{2}", v) and parse_amount(v)[0] is None for v in cells):
            descriptions.append(j)
        elif re.search(r"\b(?:total|cost|value|charge|amount)$", h.raw, re.I):
            amounts.append(j)
    if len(amounts) != 1 or len(descriptions) != 1:
        return ()
    amount, description = amounts[0], descriptions[0]
    if amount == description:
        return ()
    values = [parse_amount(c.raw) for r in table.rows if (c := r[amount])]
    if (
        len({c for _, c in [*values, (subtotal, code)] if c}) > 1
        or any(v is None for v, _ in values)
        or sum(v for v, _ in values if v is not None) != subtotal
    ):
        return ()
    left, right = sorted(set(range(4)) - {amount, description})
    if any(columns[i] in ROLES for i in (left, right)):
        return ()
    proposed = columns.copy()
    proposed[amount], proposed[description] = "amount", "description"
    for a, b in ((left, right), (right, left)):
        test = proposed.copy()
        test[a], test[b] = "quantity", "unit_price"
        if not supported(table, test):
            return ()
    return tuple(proposed)
