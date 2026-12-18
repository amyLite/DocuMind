"""Read shipment facts and explicit PO clauses, keeping their printed evidence."""

import re

from ...ingest.geometry import Token
from .details import Observations, _parts
from .totals import NUMBER

AWB = r"[0-9]{3}[- ]?[0-9]{8}"
WEIGHT = r"[0-9]{1,12}(?:\.[0-9]{1,6})?"
GROUPED = r"[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}(?:\.[0-9]{1,6})?"
_KG = rf"({WEIGHT}|{GROUPED}) *kg"
_RATE = rf"([A-Z]{{3}}) +({NUMBER}) *(?:/ *|per +)kg"
TERMS = {
    "po_weight_basis": r"(?:bill|use) the (?:higher|greater) of gross and volum(?:e|etric) weight",
    "po_kg_charges": r"all (?:per )?kg charges use (?:that )?chargeable weight",
    "po_fuel_surcharge": rf"fuel surcharge(?: rate)? *:? *{_RATE}",
    "po_security_screening": rf"security screening(?: rate)? *:? *{_RATE}",
    "po_documentation": rf"(?:AWB )?documentation +([A-Z]{{3}}) +({NUMBER})"
    r" +once per (?:AWB|air waybill)",
    "po_service_credit": r"service credits (?:reduce|are deducted from) the amount due",
    "po_fuel_discount": (
        rf"(?:for )?shipments (?:exceeding|over) ({WEIGHT}|{GROUPED}) *kg,? "
        r"(?:receive|qualify for|apply) (?:a )?([0-9]{1,2}(?:\.[0-9]{1,2})?)% "
        r"(?:off|discount on) (?:the )?fuel(?: surcharge)?,? excluding refrigerated cargo"
    ),
}
FREIGHT = rf"({NUMBER}) +([A-Z]{{3}}) */ *kg"
REBATE = rf"agreed rebate of +([A-Z]{{3}}) +({NUMBER})(?: +for .+)?"
_COLUMNS = {
    "gross weight": "gross_weight_kg",
    "volume weight": "volume_weight_kg",
    "volumetric weight": "volume_weight_kg",
    "chargeable": "chargeable_weight_kg",
    "chargeable weight": "chargeable_weight_kg",
    "po freight rate": "freight_rate",
}


def discover(layout: list[list[Token]], found: Observations) -> None:
    """Associate weights with their page and clauses with the invoice's PO."""
    for source in ("native", "ocr"):
        lines = [
            _parts(words)
            for row in layout
            if (words := [t for t in row if t.span.source == source])
        ]
        terms_y = memo_y = None
        for i, line in enumerate(lines):
            # Route names are context for a cross-page AWB, never a billing key.
            if len(line) >= 2 and re.fullmatch(r"[A-Z]{3} */ *[A-Z]{3}", line[0].text):
                if re.fullmatch(r".+ to .+", line[1].text, re.I):
                    number = line[1].words[0].span.page
                    found[f"page_{number}_route"].append((line[1].span(),))
            for part in line:
                word = part.words[0]
                page = f"page_{word.span.page}_"
                text = part.text.rstrip(".:")
                if match := re.fullmatch(rf"(?:air waybill|AWB) *:? +({AWB})", text, re.I):
                    found[page + "air_waybill"].append((part.span(match.start(1), match.end(1)),))
                if match := re.fullmatch(r"(?:cargo|shipment) type *: *(.{1,40})", text, re.I):
                    found[page + "cargo_type"].append((part.span(*match.span(1)),))
                key = _COLUMNS.get(text.lower())
                if key and i + 1 < len(lines):
                    for value in lines[i + 1]:
                        if abs(value.left - part.left) > 0.045:
                            continue
                        pattern = FREIGHT if key == "freight_rate" else _KG
                        if match := re.fullmatch(pattern, value.text, re.I):
                            span = (
                                value.span()
                                if key == "freight_rate"
                                else value.span(0, match.end(1))
                            )
                            found[page + key].append((span,))
                if re.fullmatch(r"(?:PO|purchase order) billing terms", text, re.I):
                    terms_y = word.y
                if terms_y is not None and 0 < word.y - terms_y < 0.25:
                    # Keep unsupported conditions as evidence. An incomplete
                    # exclusion must never be applied as an unconditional rate.
                    if "fuel" in text.lower() and ("%" in text or "discount" in text.lower()):
                        found["po_fuel_discount"].append((part.span(),))
                        continue
                    for name, pattern in TERMS.items():
                        if re.fullmatch(pattern, text, re.I):
                            found[name].append((part.span(),))
                            break
                    else:
                        # A scoped, malformed or differently denominated rate can
                        # invalidate a second, apparently unconditional rate.
                        if rate := re.match(
                            r"^(fuel surcharge|security screening)\b.*(?:rate|/|per |[0-9])",
                            text,
                            re.I,
                        ):
                            key = "po_" + rate[1].lower().replace(" ", "_")
                            found[key].append((part.span(),))
                if re.fullmatch(r"credit memo +[\w/-]+", text, re.I):
                    memo_y = word.y
                if memo_y is not None and 0 < word.y - memo_y < 0.06:
                    if re.fullmatch(REBATE, text, re.I):
                        found[page + "credit_memo_rebate"].append((part.span(),))
