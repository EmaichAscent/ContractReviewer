"""Find fees in tables, sentences, lists, and tier blocks (CLI-US-033 to CLI-US-035).

Only Agreement files are extracted. Every created fee stays Proposed.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal

from .amounts import AmountRules
from .db import all_rows, one, run, scalar
from .fees import FeeBook
from .matching import FeeMatcher
from .names import NameNorm
from .timeutil import now

def _renumber(tiers: list[dict]) -> list[dict]:
    numbered = []
    for index, tier in enumerate(tiers, start=1):
        item = dict(tier)
        item["sort_order"] = index
        numbered.append(item)
    return numbered


FEE_WORDS = re.compile(r"\b(fee|fees|charge|charged|rate|cost|billed|billing|per)\b", re.IGNORECASE)
TIER_LINE = re.compile(
    r"\$?\s*([\d,]+(?:\.\d+)?)\s*(?:to|-|–)\s*\$?\s*([\d,]+(?:\.\d+)?)\s*[:\-]\s*(\d+(?:\.\d+)?)\s*%"
    r"|\$?\s*([\d,]+(?:\.\d+)?)\s*(?:and over|or more|\+)\s*[:\-]\s*(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
CONDITION = re.compile(
    r"\b(reduced|if|unless|when|condition|architect|engineer|provided that)\b",
    re.IGNORECASE,
)
HEADER_NAME = re.compile(r"\b(service|description|item|name|fee name)\b", re.IGNORECASE)
HEADER_FEE = re.compile(r"\b(fee|fees|service|description|item|name)\b", re.IGNORECASE)
HEADER_AMOUNT = re.compile(r"\b(amount|rate|price|cost|fee)\b", re.IGNORECASE)
HEADER_UNIT = re.compile(r"\b(unit|basis|billing)\b", re.IGNORECASE)
HEADER_RANGE = re.compile(r"\b(range|project|tier|from)\b", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
TIER_RANGE = re.compile(
    r"\$?\s*([\d,]+(?:\.\d+)?)\s*(?:to|-|–)\s*\$?\s*([\d,]+(?:\.\d+)?)"
    r"|\$?\s*([\d,]+(?:\.\d+)?)\s*(?:and over|or more|\+)",
    re.IGNORECASE,
)
TIER_RATE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


class FoundFee:
    def __init__(self, **fields):
        self.name_as_written = fields.get("name_as_written") or ""
        self.amount_kind = fields.get("amount_kind") or "Other (text)"
        self.amount = fields.get("amount")
        self.amount_text = fields.get("amount_text") or ""
        self.unit_basis = fields.get("unit_basis")
        self.source_page = fields.get("source_page")
        self.source_pages = fields.get("source_pages") or ""
        self.source_sheet = fields.get("source_sheet")
        self.source_cell_range = fields.get("source_cell_range")
        self.source_text = fields.get("source_text") or ""
        self.confidence_label = fields.get("confidence_label") or "Medium"
        self.notes = fields.get("notes") or ""
        self.needs_unit_basis = bool(fields.get("needs_unit_basis"))
        self.tiers = fields.get("tiers") or []
        self.tier_label = fields.get("tier_label")
        self.from_table = bool(fields.get("from_table"))

    def key(self) -> tuple:
        amount = None if self.amount is None else str(self.amount)
        return (NameNorm.alias_key(self.name_as_written), amount, self.source_page, self.source_cell_range)


class FeeFinder:
    @staticmethod
    def find(conn, file_id: int) -> list[FoundFee]:
        pages = all_rows(conn, "SELECT * FROM file_pages WHERE file_id=:id ORDER BY page_number", id=file_id)
        tables = all_rows(conn, "SELECT * FROM file_tables WHERE file_id=:id ORDER BY table_index", id=file_id)
        sheets = all_rows(conn, "SELECT * FROM file_sheets WHERE file_id=:id ORDER BY id", id=file_id)
        found: list[FoundFee] = []
        found.extend(FeeFinder._from_sheets(sheets))
        found.extend(FeeFinder._from_page_tables(pages, tables))
        found.extend(FeeFinder._from_tier_tables(pages, tables, sheets, found))
        found.extend(FeeFinder._from_text_tables(pages, found))
        found.extend(FeeFinder._from_tiers(pages, found))
        found.extend(FeeFinder._from_sentences(pages, found))
        FeeFinder._attach_group_notes(pages, found)
        return FeeFinder._dedupe(found)

    @staticmethod
    def _from_sheets(sheets) -> list[FoundFee]:
        found = []
        for sheet in sheets:
            if sheet.get("hidden") or not sheet.get("grid"):
                continue
            grid = sheet["grid"]
            found.extend(FeeFinder._table_rows(
                grid, page=None, sheet=sheet["sheet_name"], start_row=1))
        return found

    @staticmethod
    def _from_page_tables(pages, tables) -> list[FoundFee]:
        found = []
        used = set()
        for page in pages:
            cells = page.get("cells") or []
            if isinstance(cells, str):
                cells = json.loads(cells)
            for grid in cells or []:
                cleaned = [["" if cell is None else str(cell) for cell in row] for row in grid]
                found.extend(FeeFinder._table_rows(cleaned, page=page["page_number"]))
                used.add(FeeFinder._grid_key(cleaned))
        for table in tables:
            grid = table["grid"]
            if isinstance(grid, str):
                grid = json.loads(grid)
            cleaned = [["" if cell is None else str(cell) for cell in row] for row in grid]
            if FeeFinder._grid_key(cleaned) in used:
                continue
            page = table.get("page_number") or FeeFinder._page_for_grid(pages, cleaned)
            found.extend(FeeFinder._table_rows(cleaned, page=page))
        return found

    @staticmethod
    def _table_rows(grid, page=None, sheet=None, start_row=1) -> list[FoundFee]:
        if not grid:
            return []
        header_index, columns = FeeFinder._header(grid)
        group = ""
        found = []
        begin = 0 if header_index is None else header_index + 1
        for offset, row in enumerate(grid[begin:], start=begin):
            values = [("" if cell is None else str(cell)).strip() for cell in row]
            if not any(values):
                continue
            nonempty = [value for value in values if value]
            if len(nonempty) == 1 and not AmountRules.parse(nonempty[0])["amount"] and not TIER_LINE.search(nonempty[0]):
                group = nonempty[0]
                continue
            if FeeFinder._tierish(values) or FeeFinder._tier_range_row(values):
                continue
            name, amount_text, unit_text = FeeFinder._row_parts(values, columns)
            if not name:
                continue
            combined = AmountRules.combine(amount_text, unit_text)
            parsed = AmountRules.parse(combined or amount_text or " ".join(values))
            if parsed["amount"] is None and amount_text:
                numeric = AmountRules.parse(amount_text)
                if numeric["amount"] is not None:
                    parsed = numeric
                    if unit_text:
                        parsed["unit_basis"] = AmountRules.unit_basis(unit_text) or parsed["unit_basis"]
                        parsed["needs_unit_basis"] = parsed["amount_kind"] in ("Dollar amount", "Percentage") and not parsed["unit_basis"]
            if parsed["amount_kind"] == "Other (text)" and parsed["amount"] is None and not parsed["unit_basis"]:
                if not any(token in " ".join(values).casefold() for token in
                           ("$", "%", "included", "no charge", "n/c", "at cost", "actual cost")):
                    # A numeric amount with no unit is still a fee row.
                    if not re.fullmatch(r"\$?\s*\d[\d,]*(?:\.\d+)?", amount_text or ""):
                        continue
                    parsed = {
                        "amount_kind": "Dollar amount",
                        "amount": AmountRules._decimal(amount_text),
                        "amount_text": "",
                        "unit_basis": None,
                        "notes": "",
                        "needs_unit_basis": True,
                    }
            notes = []
            if group:
                notes.append(group)
            if parsed["notes"]:
                notes.append(parsed["notes"])
            if parsed["needs_unit_basis"]:
                notes.append("Needs unit basis")
            confidence = "High" if parsed["amount"] is not None and parsed["unit_basis"] else (
                "Medium" if parsed["amount"] is not None or parsed["amount_kind"] in
                ("At cost", "Included / no charge") else "Medium")
            if parsed["needs_unit_basis"]:
                confidence = "Medium"
            cell_range = None
            if sheet:
                from openpyxl.utils import get_column_letter
                end_col = max(1, len(values))
                row_number = start_row + offset
                cell_range = f"{sheet}!A{row_number}:{get_column_letter(end_col)}{row_number}"
            found.append(FoundFee(
                name_as_written=name,
                amount_kind=parsed["amount_kind"],
                amount=parsed["amount"],
                amount_text=parsed["amount_text"],
                unit_basis=parsed["unit_basis"],
                source_page=page,
                source_sheet=sheet,
                source_cell_range=cell_range,
                source_text=" | ".join(values),
                confidence_label=confidence,
                notes="; ".join(notes),
                needs_unit_basis=parsed["needs_unit_basis"],
                from_table=True,
            ))
        return found

    @staticmethod
    def _header(grid) -> tuple[int | None, dict]:
        for index, row in enumerate(grid):
            values = [("" if cell is None else str(cell)).strip() for cell in row]
            joined = " ".join(values)
            header_cells = [value for value in values if value]
            # A title such as "Fee schedule" is one cell, or the same title
            # repeated across cells. A real header has separate column words.
            if len(header_cells) < 2 or len({value.casefold() for value in header_cells}) < 2:
                continue
            labels = [value.casefold().strip() for value in header_cells]
            column_words = {"fee", "fees", "amount", "rate", "price", "cost", "unit", "basis",
                            "billing", "service", "description", "item", "name", "fee name", "notes"}
            # A title such as "Fee schedule | January" is not a column header.
            if sum(label in column_words for label in labels) < 2:
                continue
            if HEADER_FEE.search(joined) and (HEADER_AMOUNT.search(joined) or HEADER_UNIT.search(joined)):
                if not FeeFinder._rows_look_like_fees(grid, index):
                    continue
                columns = {}
                fee_cols = []
                for col, value in enumerate(values):
                    folded = value.casefold().strip()
                    if HEADER_UNIT.search(folded) and "amount" not in folded and folded not in ("fee", "fees"):
                        columns["unit"] = col
                    elif HEADER_NAME.search(folded):
                        columns.setdefault("name", col)
                    elif folded in ("amount", "rate", "price", "cost") or HEADER_AMOUNT.fullmatch(folded):
                        fee_cols.append(col)
                    elif HEADER_AMOUNT.search(folded) and "unit" not in folded:
                        fee_cols.append(col)
                # "Service | Fee | Unit" and "Description | Fee | Basis": Fee is the amount.
                if "name" in columns and fee_cols:
                    columns["amount"] = fee_cols[0]
                elif fee_cols and "name" not in columns:
                    if len(fee_cols) > 1:
                        columns["name"] = fee_cols[0]
                        columns["amount"] = fee_cols[-1]
                    else:
                        columns["amount"] = fee_cols[0]
                        columns["name"] = 0 if fee_cols[0] != 0 else (1 if len(values) > 1 else 0)
                if "name" not in columns:
                    columns["name"] = 0
                if "amount" not in columns:
                    columns["amount"] = FeeFinder._amount_column(grid, index, columns)
                return index, columns
        return None, {"name": 0, "amount": -1}

    @staticmethod
    def _rows_look_like_fees(grid, header_index) -> bool:
        hits = 0
        for row in grid[header_index + 1:]:
            joined = " ".join("" if cell is None else str(cell) for cell in row)
            if re.search(r"\$\s*\d|\d+\.\d+|\b\d+\b|%|included|at cost|no charge", joined, re.IGNORECASE):
                hits += 1
        return hits >= 1

    @staticmethod
    def _amount_column(grid, header_index, columns) -> int:
        """Pick the column whose cells look like amounts."""
        width = max((len(row) for row in grid), default=0)
        best = None
        best_hits = 0
        for col in range(width):
            if col == columns.get("name") or col == columns.get("unit"):
                continue
            hits = 0
            for row in grid[header_index + 1:]:
                if col < len(row) and re.search(r"\$?\d", str(row[col] or "")):
                    hits += 1
            if hits > best_hits:
                best_hits = hits
                best = col
        if best is not None:
            return best
        return -1

    @staticmethod
    def _row_parts(values, columns) -> tuple[str, str, str]:
        name_col = columns.get("name", 0)
        amount_col = columns.get("amount", -1)
        unit_col = columns.get("unit")
        name = values[name_col] if 0 <= name_col < len(values) else (values[0] if values else "")
        amount_text = ""
        if amount_col == -1:
            amount_text = values[-1] if values else ""
        elif 0 <= amount_col < len(values):
            amount_text = values[amount_col]
        unit_text = values[unit_col] if unit_col is not None and 0 <= unit_col < len(values) else ""
        if not unit_text:
            unit_text = " ".join(values)
        if name == amount_text and len(values) > 1:
            name = values[0]
        return name, amount_text, unit_text

    @staticmethod
    def _from_tier_tables(pages, tables, sheets, existing) -> list[FoundFee]:
        found = []
        grids = []
        for page in pages:
            cells = page.get("cells") or []
            if isinstance(cells, str):
                cells = json.loads(cells)
            for grid in cells or []:
                grids.append((grid, page["page_number"], None))
        for table in tables:
            grid = table["grid"]
            if isinstance(grid, str):
                grid = json.loads(grid)
            grids.append((grid, table.get("page_number") or FeeFinder._page_for_grid(pages, grid), None))
        for sheet in sheets:
            if sheet.get("hidden") or not sheet.get("grid"):
                continue
            grids.append((sheet["grid"], None, sheet["sheet_name"]))
        seen = set()
        pending = None

        def flush():
            nonlocal pending
            if pending is None or len(pending[0]) < 2:
                pending = None
                return
            heading = pending[3] or FeeFinder._heading_on_page(pages, pending[1]) or "Tiered fee"
            fee = FeeFinder._tier_fee(heading, _renumber(pending[0]), pending[4], pending[5])
            if pending[2]:
                fee.source_sheet = pending[2]
            found.append(fee)
            pending = None

        for grid, page, sheet in grids:
            cleaned = [["" if cell is None else str(cell) for cell in row] for row in grid]
            key = (sheet or "", FeeFinder._grid_key(cleaned))
            if key in seen:
                continue
            seen.add(key)
            partial = FeeFinder._tier_rows_from_grid(cleaned)
            if not partial:
                flush()
                continue
            heading = FeeFinder._tier_heading_from_grid(cleaned) or FeeFinder._heading_before_grid(pages, cleaned)
            page_heading = heading or FeeFinder._heading_on_page(pages, page)
            condition = FeeFinder._tier_condition_from_grid(cleaned) or FeeFinder._tier_condition_on_page(pages, cleaned)
            # The same heading repeated on a continuation page is not a new fee.
            new_heading = pending is not None and bool(page_heading) and page_heading != pending[3]
            next_page = (
                pending is not None
                and pending[1] is not None
                and page is not None
                and page == pending[1] + 1
            )
            # Word tables often have no page number. A continued range still belongs
            # to the fee above it when the heading did not change.
            word_continue = pending is not None and page is None and pending[1] is None
            continues = (
                pending is not None
                and not sheet
                and not pending[2]
                and not new_heading
                and (next_page or word_continue)
                and FeeFinder._ranges_continue(pending[0], partial)
            )
            if continues:
                pending[0].extend(partial)
                if page and page not in pending[4]:
                    pending[4].append(page)
                if condition and not pending[5]:
                    pending[5] = condition
                if page is not None:
                    pending[1] = page
                continue
            # A one-row remainder still belongs to the fee it continues.
            if (
                pending is not None
                and len(partial) == 1
                and not new_heading
                and FeeFinder._ranges_continue(pending[0], partial)
            ):
                pending[0].extend(partial)
                if condition and not pending[5]:
                    pending[5] = condition
                continue
            flush()
            pending = [partial, page, sheet, page_heading, [page] if page else [], condition]
        flush()
        return found

    @staticmethod
    def _ranges_continue(previous, following) -> bool:
        if not previous or not following:
            return False
        last = previous[-1]
        first = following[0]
        if last.get("upper_bound") is None or first.get("lower_bound") is None:
            return False
        return first["lower_bound"] >= last["upper_bound"]

    @staticmethod
    def _tier_condition_from_grid(grid) -> str:
        seen_tier = False
        for row in grid:
            values = [str(cell).strip() for cell in row if str(cell).strip()]
            joined = " ".join(values)
            if TIER_RANGE.search(joined) and TIER_RATE.search(joined) and not FeeFinder._year_span(joined):
                seen_tier = True
                continue
            if seen_tier and CONDITION.search(joined):
                return joined
        return ""

    @staticmethod
    def _tier_condition_on_page(pages, grid) -> str:
        needle = ""
        for row in grid:
            joined = " ".join(str(cell).strip() for cell in row if str(cell).strip())
            if TIER_RANGE.search(joined):
                needle = joined.split()[0]
                break
        if not needle:
            return ""
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            for index, line in enumerate(lines):
                if needle not in line or not TIER_RANGE.search(line):
                    continue
                for later in lines[index + 1:]:
                    if TIER_RANGE.search(later):
                        break
                    if CONDITION.search(later):
                        return later
                return ""
        return ""

    @staticmethod
    def _year_span(text: str) -> bool:
        if "$" in (text or "") or re.search(r"\bto\b", text or "", re.IGNORECASE):
            return False
        return bool(re.search(r"\b(?:19|20)\d{2}\s*[-–]\s*(?:19|20)\d{2}\b", text or ""))

    @staticmethod
    def _tier_range_row(values) -> bool:
        joined = " ".join(values)
        if FeeFinder._year_span(joined):
            return False
        return bool(TIER_RANGE.search(joined) and TIER_RATE.search(joined))

    @staticmethod
    def _tier_fee_from_grid(grid, page, sheet, pages=None) -> FoundFee | None:
        tiers = []
        heading = "Tiered fee"
        condition = ""
        for row in grid:
            values = [str(cell).strip() for cell in row if str(cell).strip()]
            if not values:
                continue
            joined = " ".join(values)
            range_match = TIER_RANGE.search(joined)
            rate_match = TIER_RATE.search(joined)
            if range_match and rate_match and not FeeFinder._year_span(joined):
                if range_match.group(1):
                    lower = AmountRules._decimal(range_match.group(1))
                    upper = AmountRules._decimal(range_match.group(2))
                else:
                    lower = AmountRules._decimal(range_match.group(3))
                    upper = None
                tiers.append({
                    "lower_bound": lower,
                    "upper_bound": upper,
                    "rate": AmountRules._decimal(rate_match.group(1)),
                    "sort_order": len(tiers) + 1,
                })
                continue
            if tiers and CONDITION.search(joined):
                condition = joined
                continue
            if not tiers and values and not TIER_RANGE.search(joined):
                if len(values) == 1 and len(joined) < 80:
                    heading = joined
                elif values[0].casefold() not in ("range", "rate", "project cost", "fee", "amount") and "rate" not in joined.casefold():
                    heading = values[0]
        if len(tiers) < 2:
            return None
        if heading in ("", "Tiered fee"):
            heading = FeeFinder._heading_on_page(pages or [], page) or heading
        fee = FeeFinder._tier_fee(heading or "Tiered fee", tiers, [page] if page else [], condition)
        if fee.unit_basis is None and FeeFinder._tier_unit(heading, condition):
            fee.unit_basis = FeeFinder._tier_unit(heading, condition)
        if sheet:
            fee.source_sheet = sheet
        return fee

    @staticmethod
    def _tier_rows_from_grid(grid) -> list[dict]:
        tiers = []
        for row in grid:
            values = [str(cell).strip() for cell in row if str(cell).strip()]
            joined = " ".join(values)
            range_match = TIER_RANGE.search(joined)
            rate_match = TIER_RATE.search(joined)
            if FeeFinder._year_span(joined) or not (range_match and rate_match):
                continue
            if range_match.group(1):
                lower = AmountRules._decimal(range_match.group(1))
                upper = AmountRules._decimal(range_match.group(2))
            else:
                lower = AmountRules._decimal(range_match.group(3))
                upper = None
            tiers.append({
                "lower_bound": lower,
                "upper_bound": upper,
                "rate": AmountRules._decimal(rate_match.group(1)),
                "sort_order": len(tiers) + 1,
            })
        return tiers

    @staticmethod
    def _heading_before_grid(pages, grid) -> str:
        """Use the heading that sits just above this table's first tier row."""
        needle = ""
        for row in grid:
            joined = " ".join(str(cell).strip() for cell in row if str(cell).strip())
            if TIER_RANGE.search(joined):
                needle = joined.split()[0]
                break
        if not needle:
            return ""
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            for index, line in enumerate(lines):
                if needle not in line or not TIER_RANGE.search(line):
                    continue
                for previous in reversed(lines[:index]):
                    if TIER_RANGE.search(previous) or TIER_RATE.search(previous):
                        return ""
                    if re.fullmatch(r"(range|rate|project cost|fee|amount|unit)(\s+(range|rate|project cost|fee|amount|unit))*", previous, re.IGNORECASE):
                        continue
                    if CONDITION.search(previous):
                        continue
                    if len(previous) < 80 and not AmountRules.DOLLAR.search(previous):
                        return previous
                return ""
        return ""

    @staticmethod
    def _heading_on_page(pages, page_number) -> str:
        page = next((row for row in pages if row.get("page_number") == page_number), None)
        if page is None:
            return ""
        heading = ""
        for line in (page.get("body") or "").splitlines():
            text = line.strip()
            if TIER_RANGE.search(text) or TIER_RATE.search(text):
                break
            if re.fullmatch(r"(range|rate|project cost|fee|amount|unit)(\s+(range|rate|project cost|fee|amount|unit))*", text, re.IGNORECASE):
                continue
            if text and len(text) < 80 and not AmountRules.DOLLAR.search(text):
                heading = text
        return heading

    @staticmethod
    def _tier_heading_from_grid(grid) -> str:
        for row in grid:
            values = [str(cell).strip() for cell in row if str(cell).strip()]
            joined = " ".join(values)
            if not values or TIER_RANGE.search(joined) or CONDITION.search(joined):
                continue
            if re.fullmatch(r"(range|rate|project cost|fee|amount|unit)(\s+(range|rate|project cost|fee|amount|unit))*", joined, re.IGNORECASE):
                continue
            if len(values) == 1 and len(joined) < 80:
                return joined
            if values[0].casefold() not in ("range", "rate", "project cost", "project") and "rate" not in joined.casefold():
                return values[0]
        return ""

    @staticmethod
    def _from_text_tables(pages, existing: list[FoundFee]) -> list[FoundFee]:
        """Read fee rows from page text when a drawn table is stored as lines."""
        found = []
        taken = {
            (NameNorm.alias_key(item.name_as_written),
             None if item.amount is None else str(item.amount),
             item.source_page)
            for item in existing
        }
        row_re = re.compile(
            r"^(.+?)\s+(\$\s*[\d,]+(?:\.\d+)?|\d+(?:\.\d+)?%|included|no charge|n/c|at cost)\s+(.+)$",
            re.IGNORECASE,
        )
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            in_table = False
            group = ""
            for line in lines:
                if re.search(r"\bfee\b.+\bamount\b|\bfee\b.+\bunit\b", line, re.IGNORECASE):
                    in_table = True
                    continue
                if not in_table:
                    if FeeFinder._group_heading(line):
                        group = line
                    continue
                match = row_re.match(line)
                sentence_like = FeeFinder._prose_line(line)
                if not match or sentence_like:
                    # A later group heading stays inside the table. Prose ends it.
                    if FeeFinder._group_heading(line):
                        group = line
                        continue
                    in_table = False
                    continue
                name = match.group(1).strip()
                parsed = AmountRules.parse(f"{match.group(2)} {match.group(3)}")
                exact = (NameNorm.alias_key(name), None if parsed["amount"] is None else str(parsed["amount"]),
                         page["page_number"])
                if exact in taken:
                    continue
                notes = group if group and "fee" not in group.casefold() else ""
                found.append(FoundFee(
                    name_as_written=name,
                    amount_kind=parsed["amount_kind"],
                    amount=parsed["amount"],
                    amount_text=parsed["amount_text"],
                    unit_basis=parsed["unit_basis"],
                    source_page=page["page_number"],
                    source_text=line,
                    confidence_label="High" if parsed["amount"] is not None and parsed["unit_basis"] else "Medium",
                    notes=notes,
                    needs_unit_basis=parsed["needs_unit_basis"],
                    from_table=True,
                ))
                taken.add(exact)
        return found

    @staticmethod
    def _prose_line(line: str) -> bool:
        words = (line or "").split()
        if len(words) < 6:
            return False
        # A table row ends with an amount. A prose sentence has a verb and keeps going.
        if re.search(r"(\$\s*[\d,]+(?:\.\d+)?|\d+(?:\.\d+)?%|included|no charge|at cost)\s*$", line or "", re.IGNORECASE):
            return False
        return bool(re.search(
            r"\b(shall|must|will|may|pays?|billed|charged)\b", line or "", re.IGNORECASE))

    @staticmethod
    def _looks_like_title(text: str) -> bool:
        folded = (text or "").casefold()
        return any(word in folded for word in ("agreement", "schedule", "exhibit", "charges", "pricing", "contract"))

    @staticmethod
    def _sentence_chunks(body: str) -> list[str]:
        """Join a wrapped line only when the next line continues the same sentence."""
        lines = [line.strip() for line in (body or "").splitlines() if line.strip()]
        chunks = []
        current = ""
        for line in lines:
            if not current:
                current = line
                continue
            next_has_amount = bool(AmountRules.DOLLAR.search(line) or AmountRules.PERCENT.search(line)
                                   or re.search(r"\b(at cost|included|no charge)\b", line, re.IGNORECASE))
            current_has_amount = bool(AmountRules.DOLLAR.search(current) or AmountRules.PERCENT.search(current))
            continuation = bool(re.match(r"^(per|plus|of|and|under|for|payable|each)\b", line, re.IGNORECASE))
            starts_with_amount = bool(re.match(r"^\$", line))
            # A sentence that wraps before its amount stays one sentence.
            # Two lines that each carry an amount stay separate fees.
            continues = (
                not re.search(r"[.!?]$", current)
                and not re.match(r"^([-*•]|\d+[.)])\s+", line)
                and (
                    continuation
                    or starts_with_amount
                    or (not current_has_amount and not next_has_amount)
                    or (not current_has_amount and next_has_amount and not re.match(r"^[A-Z][a-z]+\s+\$", line))
                )
            )
            if continues:
                current = current + " " + line
            else:
                chunks.append(current)
                current = line
        if current:
            chunks.append(current)
        return chunks

    @staticmethod
    def _group_heading(line: str) -> bool:
        text = (line or "").strip()
        if not text or len(text) >= 40 or AmountRules.DOLLAR.search(text):
            return False
        folded = text.casefold()
        if re.search(r"\b(fee|fees)\b.+\b(amount|unit|basis)\b", folded):
            return False
        if folded in ("fee amount unit", "fee amount", "service fee unit", "service unit fee"):
            return False
        if re.fullmatch(r"(service|unit|fee|fees|amount|rate|basis|description|notes|cost|charges|pricing|range|project)(\s+(service|unit|fee|fees|amount|rate|basis|description|notes|cost|charges|pricing|range|project))*", folded):
            return False
        if folded in ("annual charges", "contract pricing", "service fee notes", "service cost"):
            return False
        return True

    @staticmethod
    def _attach_group_notes(pages, found: list[FoundFee]) -> None:
        headings = []
        for page in pages:
            for line in (page.get("body") or "").splitlines():
                text = line.strip()
                if text and len(text) < 40 and not AmountRules.DOLLAR.search(text) and "fee amount" not in text.casefold():
                    headings.append(text)
        # Group notes are attached while rows are read, so a later heading
        # does not rewrite an earlier fee. This pass only fills a missing note
        # from the nearest preceding short heading on the same page.
        for item in found:
            if item.notes or not item.from_table or item.tiers:
                continue
            page = next((row for row in pages if row["page_number"] == item.source_page), None)
            if page is None:
                continue
            heading = ""
            for line in (page.get("body") or "").splitlines():
                text = line.strip()
                name = (item.name_as_written or "").strip()
                if name and name.casefold() in text.casefold():
                    break
                if FeeFinder._group_heading(text) and not FeeFinder._looks_like_title(text):
                    heading = text
            if heading:
                item.notes = heading

    @staticmethod
    def _from_tiers(pages, existing: list[FoundFee]) -> list[FoundFee]:
        found = []
        pending = []
        pending_pages = []
        heading = "Tiered fee"
        condition = ""
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            # Also split table-like sentences that landed in one paragraph.
            expanded = []
            for line in lines:
                expanded.extend(part.strip() for part in re.split(r"\s*;\s*", line) if part.strip())
            for line in expanded:
                match = TIER_LINE.search(line)
                if match:
                    if not pending:
                        heading = FeeFinder._tier_heading(line, heading)
                    pending.append(FeeFinder._tier_from_match(match, len(pending) + 1))
                    if page["page_number"] not in pending_pages:
                        pending_pages.append(page["page_number"])
                    continue
                if pending and CONDITION.search(line):
                    condition = line
                    continue
                if pending:
                    found.append(FeeFinder._tier_fee(heading, pending, pending_pages, condition))
                    pending, pending_pages, condition = [], [], ""
                    heading = line if len(line) < 80 else "Tiered fee"
                elif len(line) < 80 and not AmountRules.DOLLAR.search(line):
                    heading = line
        if pending:
            found.append(FeeFinder._tier_fee(heading, pending, pending_pages, condition))
        return found

    @staticmethod
    def _tier_heading(line: str, fallback: str) -> str:
        before = TIER_LINE.split(line)[0].strip(" :-")
        return before or fallback

    @staticmethod
    def _tier_from_match(match, order: int) -> dict:
        if match.group(1):
            return {
                "lower_bound": AmountRules._decimal(match.group(1)),
                "upper_bound": AmountRules._decimal(match.group(2)),
                "rate": AmountRules._decimal(match.group(3)),
                "sort_order": order,
            }
        return {
            "lower_bound": AmountRules._decimal(match.group(4)),
            "upper_bound": None,
            "rate": AmountRules._decimal(match.group(5)),
            "sort_order": order,
        }

    @staticmethod
    def _tier_fee(heading, tiers, pages, condition) -> FoundFee:
        label = FeeFinder._tier_label(tiers)
        pages_text = ", ".join(str(number) for number in pages)
        notes = condition or ""
        if label:
            notes = "; ".join(part for part in (notes, label) if part)
        return FoundFee(
            name_as_written=heading or "Tiered fee",
            amount_kind="Percentage",
            amount=None,
            amount_text="",
            unit_basis=FeeFinder._tier_unit(heading, condition),
            source_page=pages[0] if pages else None,
            source_pages=pages_text,
            source_text=heading,
            confidence_label="High",
            notes=notes,
            tiers=tiers,
            tier_label=label,
            from_table=True,
        )

    @staticmethod
    def _tier_unit(heading: str, condition: str) -> str | None:
        text = f"{heading or ''} {condition or ''}"
        found = AmountRules.unit_basis(text)
        if found:
            return found
        if "loan" in text.casefold():
            return "Percent of loan amount"
        folded = text.casefold()
        if "project" in folded and ("%" in text or "percent" in folded or "rate" in folded or "coordination" in folded):
            return "Percent of project cost"
        return None

    @staticmethod
    def _tier_label(tiers: list[dict]) -> str | None:
        ordered = sorted(tiers, key=lambda item: (item["lower_bound"] is None, item["lower_bound"] or 0))
        overlap = False
        gap = False
        for left, right in zip(ordered, ordered[1:]):
            if left["upper_bound"] is None or right["lower_bound"] is None:
                continue
            if left["upper_bound"] > right["lower_bound"]:
                overlap = True
            elif left["upper_bound"] < right["lower_bound"]:
                gap = True
        if overlap:
            return "Tiers overlap"
        if gap:
            return "Gap between tiers"
        return None

    @staticmethod
    def _from_sentences(pages, existing: list[FoundFee]) -> list[FoundFee]:
        found = []
        taken = {(NameNorm.alias_key(item.name_as_written), None if item.amount is None else str(item.amount),
                  item.source_page) for item in existing}
        taken_exact = {
            (NameNorm.alias_key(item.name_as_written),
             None if item.amount is None else str(item.amount),
             item.source_page)
            for item in existing
        }
        for page in pages:
            body = page.get("body") or ""
            chunks = []
            for piece in FeeFinder._sentence_chunks(body):
                chunks.extend(SENTENCE_SPLIT.split(piece))
            for chunk in chunks:
                text = " ".join(chunk.split())
                if not text or TIER_LINE.search(text):
                    continue
                if TIER_RANGE.search(text) and TIER_RATE.search(text):
                    continue
                if not FEE_WORDS.search(text):
                    continue
                parsed = AmountRules.parse(text)
                if parsed["amount"] is None and parsed["amount_kind"] not in ("At cost", "Included / no charge"):
                    continue
                name = FeeFinder._sentence_name(text)
                item = FoundFee(
                    name_as_written=name,
                    amount_kind=parsed["amount_kind"],
                    amount=parsed["amount"],
                    amount_text=parsed["amount_text"],
                    unit_basis=parsed["unit_basis"],
                    source_page=page["page_number"],
                    source_text=text,
                    confidence_label="Medium" if parsed["unit_basis"] and parsed["amount"] is not None else "Low",
                    notes=parsed["notes"] or ("Needs unit basis" if parsed["needs_unit_basis"] else ""),
                    needs_unit_basis=parsed["needs_unit_basis"],
                    from_table=False,
                )
                exact = (
                    NameNorm.alias_key(item.name_as_written),
                    None if item.amount is None else str(item.amount),
                    item.source_page,
                )
                if exact in taken or exact in taken_exact:
                    continue
                if FeeFinder._same_fee_already(item, existing):
                    continue
                taken.add(exact)
                found.append(item)
        return found

    @staticmethod
    def _same_fee_already(item: FoundFee, existing: list[FoundFee]) -> bool:
        """A sentence repeats a table fee when the page and amount match and one name contains the other."""
        name = NameNorm.alias_key(item.name_as_written)
        amount = None if item.amount is None else str(item.amount)
        for other in existing:
            if (other.source_page is not None and item.source_page is not None
                    and other.source_page != item.source_page):
                continue
            other_amount = None if other.amount is None else str(other.amount)
            if other_amount != amount:
                continue
            other_name = NameNorm.alias_key(other.name_as_written)
            if name and other_name and (name in other_name or other_name in name):
                return True
            source = (item.source_text or "").casefold()
            if other.from_table and other.name_as_written and other.name_as_written.casefold() in source:
                return True
        return False

    @staticmethod
    def _sentence_name(text: str) -> str:
        cut = re.split(r"\b(?:is|are|will be|shall be|billed at|charged at)\b", text, maxsplit=1, flags=re.IGNORECASE)
        name = cut[0].strip(" :-")
        name = re.sub(r"^(the)\s+", "", name, flags=re.IGNORECASE).strip()
        name = re.split(r"\s+\$|\s+\d", name, maxsplit=1)[0].strip()
        return name or text[:80]

    @staticmethod
    def _dedupe(found: list[FoundFee]) -> list[FoundFee]:
        ranked = sorted(found, key=lambda item: (item.amount is None, not item.from_table, item.source_cell_range is None))
        kept = []
        for item in ranked:
            name = NameNorm.alias_key(item.name_as_written)
            amount = None if item.amount is None else str(item.amount)
            repeat = False
            for other in kept:
                if NameNorm.alias_key(other.name_as_written) != name:
                    continue
                other_amount = None if other.amount is None else str(other.amount)
                if other_amount != amount:
                    continue
                same_page = (
                    item.source_page is None or other.source_page is None
                    or item.source_page == other.source_page
                )
                same_sheet = (
                    not item.source_sheet or not other.source_sheet
                    or item.source_sheet == other.source_sheet
                )
                same_tiers = (item.tiers or []) == (other.tiers or [])
                if same_page and same_sheet and same_tiers:
                    repeat = True
                    break
            if not repeat:
                kept.append(item)
        return kept

    @staticmethod
    def _tierish(values) -> bool:
        return bool(TIER_LINE.search(" ".join(values)))

    @staticmethod
    def _grid_key(grid) -> str:
        return json.dumps(grid, default=str)

    @staticmethod
    def _page_for_grid(pages, grid) -> int | None:
        needles = []
        for row in grid:
            for cell in row:
                text = " ".join(str(cell or "").split())
                if len(text) >= 6:
                    needles.append(text.casefold())
        needles.sort(key=len, reverse=True)
        for needle in needles[:6]:
            hits = [page["page_number"] for page in pages if needle in (page.get("body") or "").casefold()]
            if len(hits) == 1:
                return hits[0]
        return pages[0]["page_number"] if pages else 1


class FeeExtractor:
    @staticmethod
    def current_fees(conn, file_id: int):
        return all_rows(conn, """SELECT f.*, t.name AS fee_type_name, u.name AS unit_basis_name
                                   FROM fees f
                                   LEFT JOIN fee_types t ON t.id = f.fee_type_id
                                   LEFT JOIN unit_bases u ON u.id = f.unit_basis_id
                                  WHERE f.source_file_id=:id AND f.replaced_at IS NULL
                                  ORDER BY f.id""", id=file_id)

    @staticmethod
    def replace_proposed(conn, file_id: int) -> None:
        rows = all_rows(conn, """SELECT id FROM fees
                                  WHERE source_file_id=:id AND replaced_at IS NULL
                                    AND origin='extracted' AND staff_edited=false
                                    AND state='Proposed'
                                  FOR UPDATE""", id=file_id)
        moment = now()
        for row in rows:
            run(conn, "UPDATE fees SET replaced_at=:t WHERE id=:id", t=moment, id=row["id"])

    @staticmethod
    def save_found(conn, file_id: int, found: list[FoundFee]) -> int:
        saved = 0
        current = FeeExtractor.current_fees(conn, file_id)
        existing = set()
        for row in current:
            existing.add(FeeExtractor._kept_key(row))
        for item in found:
            if not item.name_as_written:
                continue
            key = (
                NameNorm.alias_key(item.name_as_written),
                None if item.amount is None else str(AmountRules._decimal(str(item.amount))),
                item.source_page,
                item.source_cell_range or "",
            )
            if key in existing:
                continue
            existing.add(key)
            unit_id = None
            if item.unit_basis:
                unit = one(conn, "SELECT id FROM unit_bases WHERE name=:n AND retired_at IS NULL", n=item.unit_basis)
                unit_id = None if unit is None else unit["id"]
            snapshot = {
                "name_as_written": item.name_as_written,
                "fee_type_id": None,
                "amount_kind": item.amount_kind,
                "amount": None if item.amount is None else str(item.amount),
                "amount_text": item.amount_text,
                "unit_basis_id": unit_id,
                "source_file_id": file_id,
                "source_page": item.source_page,
                "source_sheet": item.source_sheet,
                "source_cell_range": item.source_cell_range,
                "source_text": item.source_text,
                "confidence_label": item.confidence_label,
                "client_state": None,
                "tiers": [
                    {"lower_bound": None if t["lower_bound"] is None else str(t["lower_bound"]),
                     "upper_bound": None if t["upper_bound"] is None else str(t["upper_bound"]),
                     "rate": None if t["rate"] is None else str(t["rate"])}
                    for t in item.tiers
                ],
                "state": "Proposed",
            }
            row = one(conn, """INSERT INTO fees
                                 (name_as_written, fee_type_id, amount_kind, amount, amount_text, unit_basis_id,
                                  source_file_id, source_page, source_sheet, source_cell_range, source_text,
                                  confidence_label, client_state, as_read_snapshot, state, created_at,
                                  updated_at, notes, needs_unit_basis, tier_label, origin, staff_edited,
                                  source_pages)
                               VALUES (:name, NULL, :kind, :amount, :atext, :unit, :file, :page, :sheet, :cells,
                                       :source, :conf, NULL, CAST(:snap AS jsonb), 'Proposed', :t, :t, :notes,
                                       :need, :tier, 'extracted', false, :pages)
                               RETURNING id""",
                      name=item.name_as_written[:500], kind=item.amount_kind, amount=item.amount,
                      atext=item.amount_text, unit=unit_id, file=file_id, page=item.source_page,
                      sheet=item.source_sheet, cells=item.source_cell_range, source=item.source_text,
                      conf=item.confidence_label, snap=json.dumps(snapshot, default=str), t=now(),
                      notes=item.notes, need=item.needs_unit_basis, tier=item.tier_label,
                      pages=item.source_pages)
            FeeBook._save_tiers(conn, row["id"], item.tiers)
            FeeMatcher.apply(conn, row["id"])
            saved += 1
        return saved

    @staticmethod
    def _kept_key(row: dict) -> tuple:
        snap = row.get("as_read_snapshot") or {}
        if isinstance(snap, str):
            snap = json.loads(snap)
        name = snap.get("name_as_written") or row.get("name_as_written")
        if "amount" in snap:
            amount = snap.get("amount")
        else:
            amount = row.get("amount")
        page = snap.get("source_page") if "source_page" in snap else row.get("source_page")
        cells = snap.get("source_cell_range") if "source_cell_range" in snap else row.get("source_cell_range")
        if amount is not None:
            try:
                amount = str(AmountRules._decimal(str(amount)))
            except Exception:
                amount = str(amount)
        return (
            NameNorm.alias_key(name),
            None if amount is None else str(amount),
            page,
            cells or "",
        )

    @staticmethod
    def count_current(conn, file_id: int) -> int:
        return scalar(conn, """SELECT count(*) FROM fees
                                WHERE source_file_id=:id AND replaced_at IS NULL""", id=file_id) or 0
