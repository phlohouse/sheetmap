"""Rebuild the invented lab report workbooks in examples/lab used by the README and CI."""

from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "lab"

MONTHS = {
    "january.xlsx": {
        "collected": date(2026, 1, 14),
        "reviewer": "A. Reviewer",
        "results": [("S-001", "Glucose", 5.4), ("S-002", "Sodium", 139), ("S-003", "Potassium", 4.1)],
        "flags": ["Haemolysed", "Repeat"],
        "wells": 96,
    },
    "february.xlsx": {
        "collected": date(2026, 2, 11),
        "reviewer": "B. Checker",
        "results": [
            ("S-101", "Glucose", 6.1),
            ("S-102", "Sodium", 141),
            ("S-103", "Potassium", 3.8),
            ("S-104", "Chloride", 102),
            ("S-105", "Urea", 5.2),
        ],
        "flags": ["Lipaemic"],
        "wells": 48,
    },
}


def build(path: Path, month: dict) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Report"
    heading = PatternFill("solid", fgColor="DBEAFE")
    thin = Side(style="thin")
    sheet["A1"] = "Lab report"
    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A3"], sheet["A4"], sheet["A5"] = "Patient", "Collected", "Reviewer"
    sheet.merge_cells("B3:D3")
    sheet["B3"] = "Example Patient"
    sheet["B4"] = month["collected"]
    sheet["B5"] = month["reviewer"]
    for col, title in zip("ABCD", ["Sample", "", "Analyte", "Result"], strict=True):
        cell = sheet[f"{col}7"]
        cell.value = title or None
        cell.fill, cell.font, cell.border = heading, Font(bold=True), Border(bottom=thin)
    sheet.merge_cells("A7:B7")
    sheet["A7"].alignment = Alignment(horizontal="center")
    for row, (sample, analyte, result) in enumerate(month["results"], start=8):
        sheet.merge_cells(f"A{row}:B{row}")
        sheet[f"A{row}"], sheet[f"C{row}"], sheet[f"D{row}"] = sample, analyte, result
    sheet["F7"] = "Flags"
    sheet["F7"].font = Font(bold=True)
    for row, flag in enumerate(month["flags"], start=8):
        sheet[f"F{row}"] = flag
    sheet.column_dimensions["C"].width = 16
    sheet.column_dimensions["F"].width = 14

    raw = book.create_sheet("Raw_Data")
    for col, title in enumerate(["Well", "Channel", "Signal", "Background"], start=1):
        raw.cell(1, col, title).font = Font(bold=True)
    for row in range(2, month["wells"] + 2):
        raw.cell(row, 1, f"{'ABCDEFGH'[(row - 2) // 12]}{(row - 2) % 12 + 1}")
        raw.cell(row, 2, "FAM")
        raw.cell(row, 3, round(1000 + row * 13.7, 1))
        raw.cell(row, 4, round(80 + row * 0.4, 1))
    book.save(path)


def main() -> None:
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    for name, month in MONTHS.items():
        build(EXAMPLES / name, month)


if __name__ == "__main__":
    main()
