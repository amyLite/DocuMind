"""Link explicit identifiers across tables. Never guess between two reference rows."""

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence

from ..schemas import CellRef, Span, Table, TableLink
from .semantics import predict

_NAMES = {
    "awb": "air_waybill",
    "awb reference": "air_waybill",
    "master awb": "air_waybill",
    "awb no": "air_waybill",
    "air waybill": "air_waybill",
    "waybill": "air_waybill",
    "waybill no": "air_waybill",
    "master air waybill": "air_waybill",
    "batch ref": "lot",
    "lot ref": "lot",
    "ref": "reference",
    "reference no": "reference",
}


def name(label: str) -> str:
    label = re.sub(r"\s*\([A-Z]{3}\)$", "", label.strip())
    label = " ".join(re.findall(r"[a-z0-9]+", label.casefold()))
    return _NAMES.get(label, label.replace(" ", "_"))


WAYBILL = r"\d{3}[- ]?(?:\d{4}[- ]\d{4}|\d{5} ?\d{3})"


def identifier(key: str, value: str) -> str:
    if key == "lot":
        if not re.fullmatch(r"[A-Za-z0-9]+(?:[- ][A-Za-z0-9]+)*", value) or len(value) > 48:
            return ""
        return re.sub("[- ]", "", value).upper()
    if key == "air_waybill":
        return re.sub("[- ]", "", value) if re.fullmatch(WAYBILL, value) else ""
    return value.strip() if re.fullmatch(r"[\w./-]{2,64}", value.strip()) else ""


def column_names(table: Table) -> list[str]:
    """Resolve register keys identically during extraction, linking and review."""
    labels = [name(h.raw) for h in table.headers]
    if len(labels) < 3:
        return labels
    proposed = ["period" if k == "term" else k for k in labels]
    for i, label in enumerate(labels):
        if "_" not in label:
            continue
        guess = predict(table.headers[i].raw)
        if not guess or guess.role not in {"lot", "period"}:
            continue
        # Unsupported formatting must not turn a money or prose column into a key.
        sample = [v.raw for row in table.rows[:32] if (v := row[i])]
        if not sample:
            continue
        if guess.role == "lot" and not all(identifier("lot", v) for v in sample):
            continue
        if guess.role == "period" and not all(
            len(v) <= 48 and not re.fullmatch(r"[+-]?[0-9,]+[.]\d+", v) for v in sample
        ):
            continue
        proposed[i] = guess.role
    # Conflicting roles cannot be silently resolved by column order. Leave
    # duplicates visible so the register and link index can both abstain.
    return proposed


def references(tables: Sequence[Table]) -> Iterator[tuple[str, str, CellRef]]:
    for i, table in enumerate(tables):
        for j, key in enumerate(column_names(table)):
            if key not in ("air_waybill", "reference", "id", "sku", "lot") and not key.endswith(
                ("_id", "_ref", "_number", "_code")
            ):
                continue
            for n, row in enumerate(table.rows):
                if (c := row[j]) and (key_value := identifier(key, c.raw)):
                    yield key, key_value, CellRef(table=i, row=n, column=j)


def link_tables(tables: Sequence[Table]) -> tuple[TableLink, ...]:
    if len(tables) < 2:
        return ()
    index: dict[tuple[str, str], list[CellRef]] = defaultdict(list)
    for key, value, ref in references(tables):
        index[key, value].append(ref)
    links: list[TableLink] = []
    columns = [column_names(table) for table in tables]
    for (key, _), refs in index.items():
        if key == "lot":
            # A reused identifier is only unique in its own billing period.
            periods: dict[str, list[CellRef]] = defaultdict(list)
            for ref in refs:
                table = tables[ref.table]
                labels = columns[ref.table]
                if labels.count("lot") != 1 or labels.count("period") > 1:
                    continue
                period = ""
                if "period" in labels:
                    value_cell = table.rows[ref.row][labels.index("period")]
                    if not value_cell:
                        continue
                    period = value_cell.raw.casefold()
                periods[period].append(ref)
            for members in periods.values():
                register = [r for r in members if tables[r.table].role == "reference"]
                if len(register) == 1:
                    links.extend(
                        TableLink(source=r, target=register[0])
                        for r in members
                        if tables[r.table].role == "charges"
                    )
            continue
        targets = [r for r in refs if tables[r.table].role == "reference"]
        if not targets and len(refs) == 2:
            targets = refs[:1]
        if len(targets) == 1:
            target = targets[0]
            links.extend(
                TableLink(source=r, target=target) for r in refs if r.table != target.table
            )
    return tuple(links)


def reference_rows(tables: Sequence[Table], key: str) -> dict[str, dict[str, Span]]:
    index: dict[str, dict[str, Span]] = {}
    for column, value, ref in references(tables):
        table = tables[ref.table]
        if key != column or table.role != "reference":
            continue
        labels = [name(h.raw) for h in table.headers]
        if value in index or len(set(labels)) != len(labels):
            index[value] = {}
            continue
        index[value] = {
            name(h.raw): c for h, c in zip(table.headers, table.rows[ref.row], strict=True) if c
        }
    return index
