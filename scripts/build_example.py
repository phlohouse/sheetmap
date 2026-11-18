"""Rebuild examples/lab/january.xlsx, an invented lab report used by the README and CI."""

from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


OUTPUT = Path(__file__).resolve().parent.parent / "examples" / "lab" / "january.xlsx"


def main() -> None:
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
    sheet["B4"] = date(2026, 1, 14)
    sheet["B5"] = "A. Reviewer"
    for col, title in zip("ABCD", ["Sample", "", "Analyte", "Result"], strict=True):
        cell = sheet[f"{col}7"]
        cell.value = title or None
        cell.fill, cell.font, cell.border = heading, Font(bold=True), Border(bottom=thin)
    sheet.merge_cells("A7:B7")
    sheet["A7"].alignment = Alignment(horizontal="center")
    for row, (sample, analyte, result) in enumerate(
        [("S-001", "Glucose", 5.4), ("S-002", "Sodium", 139), ("S-003", "Potassium", 4.1)], start=8
    ):
        sheet.merge_cells(f"A{row}:B{row}")
        sheet[f"A{row}"], sheet[f"C{row}"], sheet[f"D{row}"] = sample, analyte, result
    sheet["F7"] = "Flags"
    sheet["F7"].font = Font(bold=True)
    sheet["F8"], sheet["F9"] = "Haemolysed", "Repeat"
    sheet.column_dimensions["C"].width = 16
    sheet.column_dimensions["F"].width = 14

    raw = book.create_sheet("Raw_Data")
    for col, title in enumerate(["Well", "Channel", "Signal", "Background"], start=1):
        raw.cell(1, col, title).font = Font(bold=True)
    for row in range(2, 98):
        raw.cell(row, 1, f"{'ABCDEFGH'[(row - 2) // 12]}{(row - 2) % 12 + 1}")
        raw.cell(row, 2, "FAM")
        raw.cell(row, 3, round(1000 + row * 13.7, 1))
        raw.cell(row, 4, round(80 + row * 0.4, 1))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    book.save(OUTPUT)


if __name__ == "__main__":
    main()
