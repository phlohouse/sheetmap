"""Parse A1-style cell and range references."""

from dataclasses import dataclass
import re

from openpyxl.utils import column_index_from_string, get_column_letter

from sheetmap.errors import SheetmapError


_CELL = re.compile(r"^\$?([A-Za-z]{1,3})\$?([1-9]\d*)$")
_COLUMN = re.compile(r"^\$?([A-Za-z]{1,3})$")


@dataclass(frozen=True)
class Reference:
    """A cell or rectangular range. ``last_row`` is ``None`` for an open-ended range such as ``B4:F``."""

    sheet: str | None
    first_col: int
    first_row: int
    last_col: int
    last_row: int | None

    @property
    def is_cell(self) -> bool:
        return (self.first_col, self.first_row) == (self.last_col, self.last_row)


def parse_reference(ref: str) -> Reference:
    """Parse ``A1``, ``B2:D9``, ``B4:F`` or any of them prefixed with ``Sheet!`` or ``'Sheet name'!``."""
    sheet, _, part = ref.strip().rpartition("!")
    if sheet.startswith("'") and sheet.endswith("'") and len(sheet) > 1:
        sheet = sheet[1:-1].replace("''", "'")
    start, separator, end = part.partition(":")
    first = _CELL.match(start)
    if not first:
        raise SheetmapError(f"Invalid cell reference in {ref!r}")
    first_col, first_row = column_index_from_string(first[1].upper()), int(first[2])
    if not separator:
        return Reference(sheet or None, first_col, first_row, first_col, first_row)
    if last := _CELL.match(end):
        last_col, last_row = column_index_from_string(last[1].upper()), int(last[2])
    elif last := _COLUMN.match(end):
        last_col, last_row = column_index_from_string(last[1].upper()), None
    else:
        raise SheetmapError(f"Invalid range end in {ref!r}")
    if last_col < first_col or (last_row is not None and last_row < first_row):
        raise SheetmapError(f"Range {ref!r} must run from its top-left cell to its bottom-right cell")
    return Reference(sheet or None, first_col, first_row, last_col, last_row)


def area_text(first_col: int, first_row: int, last_col: int, last_row: int) -> str:
    start = f"{get_column_letter(first_col)}{first_row}"
    if (first_col, first_row) == (last_col, last_row):
        return start
    return f"{start}:{get_column_letter(last_col)}{last_row}"
