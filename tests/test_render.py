import contextlib
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import openpyxl
from PIL import Image
import yaml

from sheetmap import Layout, Preview, Region, SheetMap, SheetmapError, check, draw, load_map_file, render
from sheetmap.addressing import parse_reference
from sheetmap.cli import main
from sheetmap.draw import cell_text


def build_workbook(path: Path) -> Path:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet["A1"] = "v1"
    sheet.merge_cells("B2:D2")
    sheet["B2"] = "<Example & assay>"
    sheet["A4"], sheet["C4"] = "Standard", "Result"
    sheet.merge_cells("A5:B5")
    sheet.merge_cells("A6:B6")
    sheet["A5"], sheet["C5"] = "S1", 12.5
    sheet["A6"], sheet["C6"] = "S2", 10
    sheet["A8"], sheet["C8"] = "Header", "Value"
    sheet["A9"], sheet["C9"] = "L1", 2
    sheet["E5"], sheet["E6"] = 1.5, 2.5
    raw = book.create_sheet("Raw Data")
    for row in range(1, 101):
        for col in range(1, 31):
            raw.cell(row, col, row * col)
    book.save(path)
    book.close()
    return path


REGIONS = [
    Region("assay_id", "B2"),
    Region("standards", "A5:C6", columns={"A": "standard_id", "C": "value"}),
    Region("legacy", "A8:C9", kind="table"),
    Region("readings", "E5:E", kind="list"),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cli(arguments: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main(arguments)
        except SystemExit as exit:
            code = exit.code or 0
    return code, out.getvalue(), err.getvalue()


class RenderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.workbook = build_workbook(self.tmp / "first.xlsx")
        self.map = SheetMap(self.workbook, REGIONS, title="example", subtitle="v1")

    def manifest(self, output: Path) -> list[dict]:
        return json.loads((output.parent / (output.stem + "_assets") / "manifest.json").read_text())

    def test_merged_cells_column_groups_unlabelled_tables_and_open_ranges(self):
        before = digest(self.workbook)
        output = render([self.map], self.tmp / "maps.html")
        page = self.manifest(output)[0]
        regions = {region["label"]: region for region in page["regions"]}
        self.assertEqual(regions["assay_id"]["area"], "B2:D2")
        self.assertEqual(regions["standards"]["axis_labels"], ["A:B: standard_id", "C: value"])
        self.assertEqual(regions["legacy"]["axis_labels"], [])
        self.assertEqual(regions["readings"]["area"], "E5:E6")
        self.assertGreaterEqual(page["values_drawn"], 10)
        html = output.read_text()
        with Image.open(self.tmp / "maps_assets" / page["png"]) as image:
            self.assertIn(f'width="{image.width}" height="{image.height}"', html)
        self.assertIn("data:image/png;base64,", html)
        self.assertEqual(before, digest(self.workbook))

    def test_rows_label_tables_that_read_across(self):
        records = Region("records", "A4:C6", rows={"4": "name", "5": "sample_id", "6": "result"})
        output = render([SheetMap(self.workbook, [records])], self.tmp / "rows.html")
        region = self.manifest(output)[0]["regions"][0]
        self.assertEqual(region["kind"], "table")
        self.assertEqual(region["axis_labels"], ["4: name", "5: sample_id", "6: result"])

    def test_each_example_of_the_same_map_gets_its_own_images_and_review_ids(self):
        second = self.tmp / "second.xlsx"
        second.write_bytes(self.workbook.read_bytes())
        output = render([self.map, SheetMap(second, REGIONS, title="example")], self.tmp / "batch.html", review=True)
        manifest = self.manifest(output)
        self.assertEqual(len({page["png"] for page in manifest}), 2)
        ids = {
            json.loads(button.split('data-field="')[1].split('"')[0].replace("&quot;", '"'))["id"]
            for button in output.read_text().split('class="range-review"')[1:]
        }
        self.assertEqual(len(ids), 8)

    def test_review_tools_are_off_unless_asked_for(self):
        plain = render([self.map], self.tmp / "plain.html").read_text()
        self.assertNotIn("<script", plain)
        self.assertNotIn("range-review", plain)
        reviewed = render([self.map], self.tmp / "reviewed.html", review=True).read_text()
        self.assertEqual(reviewed.count('class="range-review"'), 4)
        self.assertIn("Review summary", reviewed)

    def test_pages_lay_out_by_map_by_sheet_or_in_aligned_columns(self):
        second = self.tmp / "second.xlsx"
        second.write_bytes(self.workbook.read_bytes())
        maps = [
            SheetMap(self.workbook, [Region("a", "B2"), Region("b", "'Raw Data'!A1")], title="first"),
            SheetMap(second, [Region("a", "B2"), Region("b", "'Raw Data'!A1")], title="second"),
        ]
        by_map = render(maps, self.tmp / "by_map.html").read_text()
        self.assertEqual(by_map.count("<section>"), 2)
        self.assertIn("<h2>first</h2>", by_map)
        by_sheet = render(maps, self.tmp / "by_sheet.html", layout=Layout(sections="sheet")).read_text()
        self.assertEqual(by_sheet.count("<section>"), 2)
        self.assertIn("<h2>Raw Data</h2>", by_sheet)
        self.assertEqual(by_sheet.count("<figure>"), 4)
        aligned = render(maps, self.tmp / "aligned.html", layout=Layout(columns="map")).read_text()
        self.assertEqual(aligned.count('class="column-head"'), 4)
        self.assertEqual(aligned.count('class="grid"'), 2)
        fitted = render(maps, self.tmp / "fit.html", layout=Layout(rows="sheet", columns="map", fit=True)).read_text()
        self.assertIn('<main class="fit">', fitted)
        self.assertRegex(fitted, r"grid-template-columns:max-content minmax\(0,\d+fr\) minmax\(0,\d+fr\)")
        with self.assertRaisesRegex(SheetmapError, "sections must be"):
            render(maps, self.tmp / "bad.html", layout=Layout(sections="workbook"))

    def test_images_hold_only_the_sheet(self):
        page = self.manifest(render([SheetMap(self.workbook, [Region("a", "A1")])], self.tmp / "small.html"))[0]
        self.assertLess(page["width"], 820)

    def test_previews_trim_large_sheets_but_keep_mapped_cells(self):
        sheet_map = SheetMap(
            self.workbook, [Region("late", "'Raw Data'!Z60")], preview={"Raw Data": Preview(rows=10, columns=5)}
        )
        page = self.manifest(render([sheet_map], self.tmp / "preview.html"))[0]
        self.assertTrue(page["truncated"])
        self.assertEqual(page["sheet"], "Raw Data")

    def test_previews_cut_off_regions_that_run_past_them(self):
        whole = Region("whole", "'Raw Data'!A1:D", kind="table", columns={"A": "a", "B": "b", "C": "c", "D": "d"})
        full = self.manifest(render([SheetMap(self.workbook, [whole])], self.tmp / "full.html"))[0]
        sheet_map = SheetMap(self.workbook, [whole], preview={"Raw Data": Preview(rows=10, columns=5)})
        page = self.manifest(render([sheet_map], self.tmp / "cut.html"))[0]
        self.assertTrue(page["truncated"])
        self.assertEqual(page["regions"][0]["area"], "A1:D100")
        self.assertLess(page["height"], full["height"] / 5)

    def test_unlabelled_populated_column_is_reported(self):
        book = openpyxl.load_workbook(self.workbook)
        book["Summary"].unmerge_cells("A5:B5")
        book["Summary"]["B5"] = "unmapped value"
        book.save(self.workbook)
        with self.assertRaisesRegex(SheetmapError, "Column B of standards has values but no label"):
            check([self.map])

    def test_invalid_maps_are_rejected(self):
        cases = {
            "at least one map": [],
            "Duplicate map key": [self.map, self.map],
            "Duplicate label": [SheetMap(self.workbook, [Region("a", "A1"), Region("a", "B1")])],
            "must refer to one cell": [SheetMap(self.workbook, [Region("a", "A1:B2", kind="cell")])],
            "Only tables": [SheetMap(self.workbook, [Region("a", "A1:B2", kind="list", columns={"A": "x"})])],
            "outside": [SheetMap(self.workbook, [Region("a", "A1:B2", columns={"C": "x"})])],
            "not in": [SheetMap(self.workbook, [Region("a", "Missing!A1")])],
            "Cannot open": [SheetMap(self.tmp / "missing.xlsx", [Region("a", "A1")])],
        }
        for message, maps in cases.items():
            with self.subTest(message), self.assertRaisesRegex(SheetmapError, message):
                check(maps)

    def test_only_replaces_html_that_sheetmap_wrote(self):
        output = self.tmp / "notes.html"
        output.write_text("<p>my notes</p>")
        with self.assertRaisesRegex(SheetmapError, "not written by sheetmap"):
            render([self.map], output)
        self.assertEqual(output.read_text(), "<p>my notes</p>")
        output.unlink()
        render([self.map], output)
        render([self.map], output)


class DrawTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workbook = build_workbook(self.folder / "example.xlsx").read_bytes()

    def test_draws_a_workbook_from_bytes_and_says_where_each_region_sits(self):
        sheets = draw(SheetMap(self.workbook, [*REGIONS, Region("signals", "Raw Data!A1:D")], title="Assay"))
        self.assertEqual([sheet.sheet for sheet in sheets], ["Summary", "Raw Data"])
        summary = sheets[0]
        with Image.open(io.BytesIO(summary.png)) as image:
            self.assertEqual(image.size, (summary.width, summary.height))
            standards = summary.regions[1]
            corner = image.convert("RGB").getpixel((standards.left, standards.bottom))
        self.assertEqual((standards.label, standards.area, standards.problem), ("standards", "A5:C6", None))
        self.assertEqual(corner, (0x25, 0x63, 0xEB))
        self.assertFalse(summary.cut)

    def test_a_preview_limits_every_sheet_without_its_own(self):
        sheet_map = SheetMap(self.workbook, [Region("signals", "Raw Data!A1:D")], title="Assay")
        whole, limited = draw(sheet_map)[0], draw(sheet_map, preview=Preview(10, 5))[0]
        self.assertLess(limited.height, whole.height)
        self.assertEqual((whole.cut, limited.cut), (False, True))

    def test_a_scaled_image_has_more_pixels_and_the_same_places(self):
        sheet_map = SheetMap(self.workbook, REGIONS, title="Assay")
        plain, sharp = draw(sheet_map)[0], draw(sheet_map, scale=2)[0]
        with Image.open(io.BytesIO(sharp.png)) as image:
            self.assertEqual(image.size, (plain.width * 2, plain.height * 2))
        self.assertEqual((sharp.width, sharp.height), (plain.width, plain.height))
        self.assertEqual(sharp.regions[0], plain.regions[0])
        with self.assertRaisesRegex(SheetmapError, "Scale"):
            draw(sheet_map, scale=0)

    def test_a_problem_is_drawn_in_red_beside_its_label(self):
        marked = draw(SheetMap(self.workbook, [Region("readings", "E5:E", problem="no value")], title="Assay"))[0]
        region = marked.regions[0]
        with Image.open(io.BytesIO(marked.png)) as image:
            self.assertEqual(image.convert("RGB").getpixel((region.left, region.bottom)), (0xDC, 0x26, 0x26))
        self.assertEqual(region.problem, "no value")

    def test_a_problem_cell_is_red_and_the_rest_of_its_table_is_not(self):
        table = Region("standards", "A5:C6", problem_cells={"C6": "'high' is not a number"})
        (sheet,) = draw(SheetMap(self.workbook, [table], title="Assay"))
        (region,) = sheet.regions
        (cell,) = region.problem_cells
        self.assertEqual((cell.ref, cell.problem, region.problem), ("C6", "'high' is not a number", None))
        self.assertEqual((cell.right, cell.bottom), (region.right, region.bottom))
        with Image.open(io.BytesIO(sheet.png)) as image:
            pixels = image.convert("RGB")
            self.assertEqual(pixels.getpixel((cell.left, cell.top + 5)), (0xDC, 0x26, 0x26))
            self.assertEqual(pixels.getpixel((region.left, region.top)), (0x7C, 0x3A, 0xED))
        with self.assertRaisesRegex(SheetmapError, "Problem cell 'D6' is not a cell of A5:C6"):
            draw(SheetMap(self.workbook, [Region("standards", "A5:C6", problem_cells={"D6": "no"})]))

    def test_dates_are_drawn_year_first(self):
        sheet = openpyxl.Workbook().active
        sheet["A1"], sheet["A2"] = datetime(2026, 12, 1), datetime(2026, 12, 1, 9, 30)
        self.assertEqual([cell_text(sheet["A1"]), cell_text(sheet["A2"])], ["2026-12-01", "2026-12-01 09:30"])

    def test_a_workbook_that_no_longer_fits_can_still_be_drawn(self):
        regions = [
            Region("standards", "A5:C6", columns={"A": "standard_id"}),
            Region("moved", "Results!A1"),
            Region("assay_id", "B2"),
        ]
        with self.assertRaisesRegex(SheetmapError, "Column C of standards has values but no label"):
            draw(SheetMap(self.workbook, regions[:1], title="Assay"))
        (sheet,) = draw(SheetMap(self.workbook, regions, title="Assay", strict=False))
        self.assertEqual([region.label for region in sheet.regions], ["standards", "assay_id"])
        self.assertEqual(sheet.regions[0].problem, "Column C of standards has values but no label")

    def test_bytes_that_are_no_workbook_are_reported(self):
        with self.assertRaisesRegex(SheetmapError, "Cannot open Assay"):
            draw(SheetMap(b"not a workbook", REGIONS, title="Assay"))


class MapFileTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        build_workbook(self.tmp / "first.xlsx")

    def write(self, data: dict) -> Path:
        path = self.tmp / "map.yaml"
        path.write_text(yaml.safe_dump(data))
        return path

    def test_single_map_and_list_forms_resolve_workbooks_beside_the_file(self):
        single = {"workbook": "first.xlsx", "regions": [{"label": "assay_id", "ref": "B2"}]}
        loaded = load_map_file(self.write({**single, "review": True}))
        self.assertEqual((loaded.title, loaded.review, loaded.layout), (None, True, None))
        self.assertEqual(loaded.maps[0].workbook, self.tmp / "first.xlsx")
        loaded = load_map_file(
            self.write(
                {"title": "Assays", "layout": {"columns": "map", "fit": True}, "maps": [single, {**single, "key": "b"}]}
            )
        )
        self.assertEqual((loaded.title, len(loaded.maps)), ("Assays", 2))
        self.assertEqual(loaded.layout, Layout(columns="map", fit=True))
        cells = load_map_file(self.write({**single, "layout": {"cells": [["first/Summary", None]]}})).layout.cells
        self.assertEqual(cells, [["first/Summary", None]])
        for layout, message in (
            ({"columns": "workbook"}, "columns must be"),
            ({"rows": "map", "columns": "map"}, "same dimension twice"),
            ({"colums": "map"}, "unknown setting colums"),
            ({"wrap": "two"}, "whole number"),
        ):
            with self.subTest(layout), self.assertRaisesRegex(SheetmapError, message):
                load_map_file(self.write({**single, "layout": layout}))

    def test_tables_preview_details_and_scope(self):
        [sheet_map] = load_map_file(
            self.write(
                {
                    "workbook": "first.xlsx",
                    "details": {"Schema": "lab.stencil.yaml"},
                    "scope": "Apply to every version",
                    "preview": {"Raw Data": {"rows": 10}},
                    "regions": [
                        {"label": "standards", "ref": "A5:C6", "columns": {"a": "standard_id", "C": "value"}},
                        {"label": "records", "ref": "A4:C6", "rows": {4: "name", 5: "id", 6: "result"}},
                    ],
                }
            )
        ).maps
        self.assertEqual(sheet_map.regions[0].columns, {"A": "standard_id", "C": "value"})
        self.assertEqual(sheet_map.regions[1].rows, {"4": "name", "5": "id", "6": "result"})
        self.assertEqual(sheet_map.preview["Raw Data"], Preview(10, 20))
        self.assertEqual(sheet_map.details, {"Schema": "lab.stencil.yaml"})

    def test_cli_review_flag_overrides_the_file(self):
        path = self.write({"review": True, "workbook": "first.xlsx", "regions": [{"label": "a", "ref": "B2"}]})
        self.assertEqual(run_cli([str(path)])[0], 0)
        self.assertIn("range-review", (self.tmp / "map.html").read_text())
        self.assertEqual(run_cli([str(path), "--no-review"])[0], 0)
        self.assertNotIn("range-review", (self.tmp / "map.html").read_text())

    def test_cli_layout_flags_override_the_file(self):
        path = self.write(
            {
                "layout": {"cells": [["first/Summary"]]},
                "workbook": "first.xlsx",
                "regions": [{"label": "a", "ref": "B2"}],
            }
        )
        self.assertEqual(run_cli([str(path), "--columns", "sheet", "--fit"])[0], 0)
        html = (self.tmp / "map.html").read_text()
        self.assertIn('class="column-head">Summary<', html)
        self.assertIn('<main class="fit">', html)
        code, _, err = run_cli([str(path), "--wrap", "0"])
        self.assertEqual(code, 1)
        self.assertIn("wrap must be at least 1", err)

    def test_misspelt_settings_are_rejected(self):
        with self.assertRaisesRegex(SheetmapError, "unknown setting colums"):
            load_map_file(
                self.write({"workbook": "first.xlsx", "regions": [{"label": "a", "ref": "A1:B2", "colums": {}}]})
            )

    def test_cli_renders_and_checks(self):
        path = self.write({"workbook": "first.xlsx", "regions": [{"label": "assay_id", "ref": "B2"}]})
        code, out, _ = run_cli([str(path)])
        self.assertEqual(code, 0)
        self.assertTrue(Path(out.strip()).samefile(self.tmp / "map.html"))
        self.assertEqual(run_cli(["check", str(path)])[:2], (0, "OK: 1 maps, 1 sheets, 1 regions\n"))
        broken = self.write({"workbook": "missing.xlsx", "regions": [{"label": "a", "ref": "A1"}]})
        code, _, err = run_cli(["check", str(broken)])
        self.assertEqual(code, 1)
        self.assertIn("Check failed: Cannot open", err)
        self.assertEqual(run_cli([str(path), str(broken)])[0], 2)


class ReferenceTest(unittest.TestCase):
    def test_references(self):
        self.assertEqual(parse_reference("B2"), parse_reference("$B$2"))
        self.assertTrue(parse_reference("Sheet1!B2").is_cell)
        self.assertEqual(parse_reference("'It''s here'!B4:F").sheet, "It's here")
        self.assertIsNone(parse_reference("B4:F").last_row)
        for bad in ("B0", "B4:A9", "B4:F2", "4:F", "B2:"):
            with self.subTest(bad), self.assertRaises(SheetmapError):
                parse_reference(bad)


if __name__ == "__main__":
    unittest.main()
