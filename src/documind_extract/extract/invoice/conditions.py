"""Retain potentially charge-affecting prose outside structured schedules."""

import re

from ...schemas import Span
from ..layout import Line, cell, text

_SIGNAL = re.compile(
    r"\b(?:complimentary|free(?: of charge)?|at no (?:cost|charge)|included (?:in|with)|"
    r"waived|capped|cap of|minimum|maximum|per (?:started|commenced)|"
    r"discounted|allowance|no fee|without charge|on the house|"
    r"(?:see|separate|attached|external|subject to) (?:the )?(?:separate )?"
    r"(?:agreement|contract|tariff|rate card))\b",
    re.I,
)
_CONTEXT = re.compile(
    r"\b(?:hours?|days?|visits?|minutes?|units?|services?|rates?|fees?|charges?|"
    r"costs?|prices?|billing|billable|invoice|tariff|rate card|shipment|delivery|"
    r"storage|screening|freight|shipping|[A-Z]{3} +\d+)\b",
    re.I,
)
_CONTINUE = re.compile(
    r"^(?:(?:all |any )?(?:remaining|additional|subsequent|extra)|except|unless|"
    r"subject to|only|provided|if |valid |effective |excluding |applies |but |for |"
    r"on this |is |are |and |from |until |when |otherwise )",
    re.I,
)


_NUMBERED = re.compile(r"^[A-Z]?\d{1,3}[.)]? +[A-Za-z]")
_SCHEDULE = re.compile(
    r"\b(?:agreement|contract|pricing|agreed charges|billing terms|rate card)\b", re.I
)


def discover(lines: list[Line], clauses: list[tuple[Span, ...]]) -> None:
    """Keep wrapped qualifiers with their evidence, including a following page."""
    previous: Line = []
    last_clause = False
    schedule = False
    for line in lines:
        body = text(line)
        numbered = schedule and bool(_NUMBERED.match(body))
        schedule = numbered or bool(_SCHEDULE.search(body))
        signal = numbered or _SIGNAL.search(body)
        continuation = bool(
            clauses
            and _CONTINUE.match(body)
            and (last_clause or clauses[-1][-1].page + 1 == line[0].span.page)
        )
        last_clause = False
        if not (signal or continuation) or len(body) > 1200 or not (span := cell(line)):
            previous = line
            continue
        if continuation:
            clauses[-1] += (span,)
            last_clause = True
        else:
            parts: tuple[Span, ...] = (span,)
            if (
                (prior := cell(previous))
                and not prior.raw.endswith(".")
                and (
                    _CONTINUE.match(body)
                    or re.search(
                        r"\b(?:draft|expired|effective|valid|only|except|unless)\b",
                        prior.raw,
                        re.I,
                    )
                )
            ):
                parts = (prior, span)
            if numbered or _CONTEXT.search(" ".join(p.raw for p in parts)):
                clauses.append(parts)
                last_clause = True
        previous = line
