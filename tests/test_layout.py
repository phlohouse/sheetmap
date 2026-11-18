import unittest

from sheetmap import Layout, SheetmapError
from sheetmap.layout import Figure, arrange


def figure(map_key: str, sheet: str, width: int = 300, title: str | None = None) -> Figure:
    return Figure(map_key, title or map_key, None, f"{map_key}.xlsx", sheet, b"", width, 100, 1, 10, 5)


def names(grid) -> list[list[str | None]]:
    return [[f"{s.figure.map_key}/{s.figure.sheet}" if s else None for s in row] for row in grid.rows]


# January has both sheets; February has no Raw sheet, so grids must leave a gap for it.
FIGURES = [
    figure("jan", "Report", 600),
    figure("jan", "Raw", 400),
    figure("feb", "Report", 650),
    figure("mar", "Report", 500),
    figure("mar", "Raw", 450),
]


class LayoutTest(unittest.TestCase):
    def test_default_gives_each_map_a_flowing_section(self):
        grids = arrange(FIGURES, Layout())
        self.assertEqual([g.heading for g in grids], ["jan", "feb", "mar"])
        self.assertTrue(all(g.flow for g in grids))
        self.assertEqual(grids[0].rows[0][0].caption, "Report")

    def test_columns_by_map_line_up_across_sheet_sections(self):
        grids = arrange(FIGURES, Layout(columns="map"))
        self.assertEqual([g.heading for g in grids], ["Report", "Raw"])
        self.assertEqual(names(grids[1]), [["jan/Raw", None, "mar/Raw"]])
        self.assertEqual(grids[1].column_headers, ["jan", "feb", "mar"])
        self.assertEqual(grids[0].column_widths, [600, 650, 500])
        self.assertEqual(grids[1].column_widths, grids[0].column_widths)
        self.assertEqual(grids[1].gaps_say, "No regions on this map")
        self.assertIsNone(grids[0].rows[0][0].caption)

    def test_rows_and_columns_make_one_matrix(self):
        [grid] = arrange(FIGURES, Layout(rows="sheet", columns="map"))
        self.assertIsNone(grid.heading)
        self.assertEqual(grid.row_headers, ["Report", "Raw"])
        self.assertEqual(names(grid), [["jan/Report", "feb/Report", "mar/Report"], ["jan/Raw", None, "mar/Raw"]])

    def test_one_axis_with_no_sections_fills_the_other_with_the_free_dimension(self):
        [grid] = arrange(FIGURES, Layout(sections="none", rows="map"))
        self.assertEqual(grid.row_headers, ["jan", "feb", "mar"])
        self.assertEqual(grid.column_headers, ["Report", "Raw"])
        self.assertEqual(names(grid)[1], ["feb/Report", None])

    def test_wrap_flows_into_a_fixed_number_of_columns(self):
        [grid] = arrange(FIGURES, Layout(sections="none", wrap=2))
        self.assertEqual(names(grid), [["jan/Report", "jan/Raw"], ["feb/Report", "mar/Report"], ["mar/Raw"]])
        self.assertEqual(grid.column_widths, [650, 500])
        self.assertEqual(grid.rows[0][0].caption, "jan · Report")

    def test_fit_keeps_full_widths_so_the_page_can_scale_columns_alike(self):
        grids = arrange(FIGURES, Layout(columns="map", fit=True))
        self.assertEqual(grids[0].column_widths, [600, 650, 500])

    def test_explicit_cells_by_key_or_title(self):
        figures = [*FIGURES, figure("apr", "Report", title="April")]
        [grid] = arrange(figures, Layout(cells=[["feb/Report", "April/Report"], [None, "jan/Raw", "mar/Raw"]]))
        self.assertEqual(names(grid), [["feb/Report", "apr/Report", None], [None, "jan/Raw", "mar/Raw"]])
        self.assertEqual(grid.rows[0][1].caption, "April · Report")

    def test_explicit_cells_reject_unknown_and_ambiguous_references(self):
        with self.assertRaisesRegex(SheetmapError, "matches no image"):
            arrange(FIGURES, Layout(cells=[["jan/Missing"]]))
        twins = [figure("a", "Report", title="Same"), figure("b", "Report", title="Same")]
        with self.assertRaisesRegex(SheetmapError, "more than one map"):
            arrange(twins, Layout(cells=[["Same/Report"]]))
        self.assertEqual(names(arrange(twins, Layout(cells=[["b/Report"]]))[0]), [["b/Report"]])

    def test_invalid_layouts(self):
        for layout, message in (
            (Layout(sections="map", columns="map"), "same dimension twice"),
            (Layout(rows="sheet", wrap=2), "wrap only applies"),
            (Layout(cells=[["jan/Report"]], columns="map"), "leave out sections"),
            (Layout(cells=[[]]), "non-empty rows"),
        ):
            with self.subTest(layout), self.assertRaisesRegex(SheetmapError, message):
                arrange(FIGURES, layout)


if __name__ == "__main__":
    unittest.main()
