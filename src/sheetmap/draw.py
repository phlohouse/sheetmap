"""Place regions on a workbook, lay out a worksheet image and draw it."""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image, ImageDraw, ImageFont

from sheetmap.addressing import parse_reference
from sheetmap.errors import SheetmapError
from sheetmap.model import Preview, Region, SheetMap


COLOURS = {"cell": "#b45309", "range": "#7c3aed", "list": "#0f766e", "table": "#2563eb"}
PROBLEM_COLOUR = "#dc2626"
ROW_HEADER_WIDTH = 46.0
COLUMN_BAR = 24.0
TAG_HEIGHT = 21
LINE_HEIGHT = 14


@dataclass
class AxisLabel:
    """A label above a table column (or column group), or beside a row of a table that reads across."""

    row: int
    first_col: int
    last_col: int
    text: str
    lines: list[str] = field(default_factory=list)


@dataclass
class Placed:
    region: Region
    kind: str
    colour: str
    sheet: str
    area: tuple[int, int, int, int]
    axis_labels: list[AxisLabel]
    problem: str | None = None

    @property
    def tag(self) -> str:
        return f"{self.region.label}: {self.problem}" if self.problem else self.region.label


@dataclass
class Tag:
    left: float
    top: float
    right: float
    placed: Placed


@dataclass
class SheetImage:
    image: Image.Image
    tags: list[Tag]
    values_drawn: int
    truncated: bool
    rows: int
    cols: int
    rows_cut: bool
    cols_cut: bool
    boxes: list[tuple[Placed, tuple[float, float, float, float]]]
    problem_cells: dict[str, dict[str, tuple[float, float, float, float]]]


@dataclass(frozen=True)
class Fonts:
    regular: ImageFont.ImageFont
    bold: ImageFont.ImageFont
    scale: int = 1


def load_fonts(scale: int = 1) -> Fonts:
    return Fonts(_font(11 * scale), _font(11 * scale, bold=True), scale)


class _Pen:
    """Draw in the image's own units, whatever number of pixels each one takes."""

    def __init__(self, image: Image.Image, scale: int, mode: str | None = None) -> None:
        self._draw = ImageDraw.Draw(image, mode)
        self._scale = scale

    def _pixels(self, points) -> tuple[float, ...]:
        return tuple(point * self._scale for point in points)

    def rectangle(self, box, *, fill=None, outline=None, width: int = 1) -> None:
        self._draw.rectangle(self._pixels(box), fill=fill, outline=outline, width=width * self._scale)

    def line(self, points, *, fill, width: int) -> None:
        self._draw.line(self._pixels(points), fill=fill, width=width * self._scale)

    def text(self, at, text: str, *, font, fill) -> None:
        self._draw.text(self._pixels(at), text, font=font, fill=fill)

    def textlength(self, text: str, *, font) -> float:
        return self._draw.textlength(text, font=font) / self._scale


def _font(size: int, bold: bool = False):
    if bold:
        names = ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf")
    else:
        names = ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def populated_cells(sheet: Worksheet):
    # Styled-only dimensions can extend to XFD, so context comes from cells with values.
    return [cell for cell in sheet._cells.values() if cell.value is not None]


def place(book: Workbook, sheet_map: SheetMap) -> dict[str, list[Placed]]:
    """Resolve each region to an area of its sheet, grouped by sheet in workbook order."""
    groups: dict[str, list[Placed]] = {sheet.title: [] for sheet in book.worksheets}
    for region in sheet_map.regions:
        reference = parse_reference(region.ref)
        sheet_name = reference.sheet or book.worksheets[0].title
        if sheet_name not in groups:
            if not sheet_map.strict:
                continue
            raise SheetmapError(f"Sheet {sheet_name!r} for {region.label!r} is not in {sheet_map.workbook_name}")
        sheet = book[sheet_name]
        kind = region.resolved_kind
        if kind == "cell":
            area = (reference.first_col, reference.first_row, reference.first_col, reference.first_row)
            # A label for one cell of a merged block covers the whole block.
            for merge in sheet.merged_cells.ranges:
                if merge.min_col <= area[0] <= merge.max_col and merge.min_row <= area[1] <= merge.max_row:
                    area = (merge.min_col, merge.min_row, merge.max_col, merge.max_row)
                    break
        else:
            last_row = reference.last_row
            if last_row is None:
                last_row = max(
                    (
                        cell.row
                        for cell in populated_cells(sheet)
                        if reference.first_col <= cell.column <= reference.last_col
                    ),
                    default=reference.first_row,
                )
                last_row = max(last_row, reference.first_row)
            area = (reference.first_col, reference.first_row, reference.last_col, last_row)
        placed = Placed(region, kind, region.colour or COLOURS[kind], sheet_name, area, [], region.problem)
        try:
            placed.axis_labels = _axis_labels(sheet, placed)
        except SheetmapError as error:
            if sheet_map.strict:
                raise
            placed.problem = placed.problem or str(error)
        if placed.problem:
            placed.colour = PROBLEM_COLOUR
        groups[sheet_name].append(placed)
    return {name: regions for name, regions in groups.items() if regions}


def _axis_labels(sheet: Worksheet, placed: Placed) -> list[AxisLabel]:
    first_col, first_row, last_col, last_row = placed.area
    name = placed.region.label
    if placed.region.rows:
        labels = {str(key): value for key, value in placed.region.rows.items()}
        outside = set(labels) - {str(row) for row in range(first_row, last_row + 1)}
        if outside:
            raise SheetmapError(f"Rows {', '.join(sorted(outside))} are outside {name} ({placed.region.ref})")
        result = []
        for row in range(first_row, last_row + 1):
            if str(row) in labels:
                result.append(AxisLabel(row, first_col, first_col, f"{row}: {labels[str(row)]}"))
            elif any(sheet.cell(row, col).value is not None for col in range(first_col + 1, last_col + 1)):
                raise SheetmapError(f"Row {row} of {name} has values but no label")
        return result
    if not placed.region.columns:
        return []
    labels = {key.upper(): value for key, value in placed.region.columns.items()}
    outside = set(labels) - {get_column_letter(col) for col in range(first_col, last_col + 1)}
    if outside:
        raise SheetmapError(f"Columns {', '.join(sorted(outside))} are outside {name} ({placed.region.ref})")
    groups: list[list] = []
    for col in range(first_col, last_col + 1):
        letter = get_column_letter(col)
        if letter in labels:
            groups.append([col, col, labels[letter]])
        elif any(sheet.cell(row, col).value is not None for row in range(first_row, last_row + 1)):
            raise SheetmapError(f"Column {letter} of {name} has values but no label")
        elif groups:
            groups[-1][1] = col
    result = []
    for start, end, label in groups:
        axis = get_column_letter(start) + (":" + get_column_letter(end) if end != start else "")
        result.append(AxisLabel(first_row, start, end, f"{axis}: {label}"))
    return result


@dataclass
class _Layout:
    rows: int
    cols: int
    x: list[float]
    tops: dict[int, float]
    bottoms: dict[int, float]
    tag_tops: dict[int, float]
    axis_tops: dict[int, float]
    axis_heights: dict[int, float]
    lanes: dict[int, list[list[tuple[float, float, Placed]]]]
    width: int
    height: int
    rows_cut: bool
    cols_cut: bool


def _layout(sheet: Worksheet, regions: list[Placed], preview: Preview | None, fonts: Fonts) -> _Layout:
    populated = populated_cells(sheet)
    source_rows = max((cell.row for cell in populated), default=1)
    source_cols = max((cell.column for cell in populated), default=1)
    if preview:
        # Show the start of every region; regions running past the preview are cut off at its edge.
        rows = max(max(p.area[1] for p in regions) + 2, min(source_rows, preview.rows))
    else:
        rows = max(max(p.area[3] for p in regions) + 2, source_rows)
    cols = max(max(p.area[2] for p in regions) + 1, min(source_cols, preview.columns) if preview else source_cols)
    rows_cut, cols_cut = bool(preview) and source_rows > rows, bool(preview) and source_cols > cols

    x = [ROW_HEADER_WIDTH]
    for col in range(1, cols + 1):
        dimension = sheet.column_dimensions.get(get_column_letter(col))
        source_width = dimension.width if dimension and dimension.width else 12
        x.append(x[-1] + max(44, min(210, source_width * 7)))

    measure = _Pen(Image.new("RGB", (1, 1)), fonts.scale)
    # Tags for regions starting on the same row stack into lanes so they never overlap.
    lanes: dict[int, list[list[tuple[float, float, Placed]]]] = {}
    for placed in regions:
        first_col, first_row = placed.area[:2]
        left = x[first_col - 1]
        right = left + measure.textlength(placed.tag, font=fonts.bold) + 12
        row_lanes = lanes.setdefault(first_row, [])
        for lane in row_lanes:
            if all(right + 6 < start or left > end + 6 for start, end, _ in lane):
                lane.append((left, right, placed))
                break
        else:
            row_lanes.append([(left, right, placed)])

    axis_heights: dict[int, float] = {}
    for placed in regions:
        for label in placed.axis_labels:
            if label.row > rows:
                continue
            label.lines = _wrap(label.text, x[label.last_col] - x[label.first_col - 1] - 8, measure, fonts.regular)
            axis_heights[label.row] = max(axis_heights.get(label.row, 0), len(label.lines) * LINE_HEIGHT + 10)

    tops, bottoms, tag_tops, axis_tops = {}, {}, {}, {}
    cursor = COLUMN_BAR
    for row in range(1, rows + 1):
        tag_tops[row] = cursor
        cursor += len(lanes.get(row, [])) * TAG_HEIGHT + (5 if row in lanes else 0)
        axis_tops[row] = cursor
        cursor += axis_heights.get(row, 0)
        tops[row] = cursor
        cursor += max(24, min(72, (sheet.row_dimensions[row].height or 18) * 1.3))
        bottoms[row] = cursor
    widest_tag = max(end for row_lanes in lanes.values() for lane in row_lanes for _, end, _ in lane)
    width = int(max(x[-1] + 1, widest_tag + 4))
    return _Layout(
        rows,
        cols,
        x,
        tops,
        bottoms,
        tag_tops,
        axis_tops,
        axis_heights,
        lanes,
        width,
        int(cursor + 1),
        rows_cut,
        cols_cut,
    )


def _wrap(text: str, available: float, measure: _Pen, font) -> list[str]:
    """Break at the last underscore or space that fits, or mid-word when a word is too long."""
    lines, line = [], ""
    for character in text:
        if line and measure.textlength(line + character, font=font) > available:
            split = max(line.rfind("_"), line.rfind(" ")) + 1
            lines.append(line[:split] if split else line)
            line = line[split:] if split else ""
        line += character
    if line:
        lines.append(line)
    return lines


def render_sheet(
    sheet: Worksheet, regions: list[Placed], sheet_map: SheetMap, fonts: Fonts, preview: Preview | None = None
) -> SheetImage:
    layout = _layout(sheet, regions, sheet_map.preview.get(sheet.title, preview), fonts)
    x, tops, bottoms = layout.x, layout.tops, layout.bottoms
    image = Image.new("RGB", (layout.width * fonts.scale, layout.height * fonts.scale), "white")
    draw = _Pen(image, fonts.scale, "RGBA")

    # Titles and captions belong to the page, so the image holds only the sheet.
    draw.rectangle((0, 0, x[-1], COLUMN_BAR - 1), fill="#f1f5f9")
    for col in range(1, layout.cols + 1):
        draw.text((x[col - 1] + 5, 5), get_column_letter(col), font=fonts.regular, fill="#64748b")
    for row in range(1, layout.rows + 1):
        draw.rectangle((0, tops[row], ROW_HEADER_WIDTH - 1, bottoms[row]), fill="#f8fafc")
        draw.text((5, tops[row] + 5), str(row), font=fonts.regular, fill="#64748b")
        for col in range(1, layout.cols + 1):
            cell = sheet.cell(row, col)
            box = (x[col - 1], tops[row], x[col], bottoms[row])
            draw.rectangle(box, fill=fill_colour(cell), outline="#e2e8f0")
            for side, coords in (
                (cell.border.top, (box[0], box[1], box[2], box[1])),
                (cell.border.bottom, (box[0], box[3], box[2], box[3])),
                (cell.border.left, (box[0], box[1], box[0], box[3])),
                (cell.border.right, (box[2], box[1], box[2], box[3])),
            ):
                if side and side.style:
                    draw.line(coords, fill="#94a3b8", width=1)

    merges = {}
    for merge in sheet.merged_cells.ranges:
        if merge.min_col <= layout.cols and merge.min_row <= layout.rows:
            last_col, last_row = min(layout.cols, merge.max_col), min(layout.rows, merge.max_row)
            box = (x[merge.min_col - 1], tops[merge.min_row], x[last_col], bottoms[last_row])
            merges[(merge.min_row, merge.min_col)] = box
            draw.rectangle(box, fill=fill_colour(sheet.cell(merge.min_row, merge.min_col)), outline="#cbd5e1")

    boxes = []
    for placed in regions:
        first_col, first_row, last_col, last_row = placed.area
        rgb = tuple(int(placed.colour[i : i + 2], 16) for i in (1, 3, 5))
        box = (x[first_col - 1], tops[first_row], x[last_col], bottoms[min(last_row, layout.rows)])
        draw.rectangle(box, fill=(*rgb, 40 if placed.problem else 16), outline=placed.colour, width=2)
        boxes.append((placed, box))

    problem_cells: dict[str, dict[str, tuple[float, float, float, float]]] = {}
    red = tuple(int(PROBLEM_COLOUR[i : i + 2], 16) for i in (1, 3, 5))
    for placed in regions:
        for ref in placed.region.problem_cells:
            at = parse_reference(ref)
            if at.first_row > layout.rows:
                continue
            box = (x[at.first_col - 1], tops[at.first_row], x[at.first_col], bottoms[at.first_row])
            draw.rectangle(box, fill=(*red, 40), outline=PROBLEM_COLOUR, width=2)
            problem_cells.setdefault(placed.region.label, {})[ref] = box

    values_drawn = 0
    for row in range(1, layout.rows + 1):
        for col in range(1, layout.cols + 1):
            cell = sheet.cell(row, col)
            if isinstance(cell, MergedCell):
                continue
            box = merges.get((row, col), (x[col - 1], tops[row], x[col], bottoms[row]))
            values_drawn += draw_cell_text(image, box, cell, fonts)

    for placed in regions:
        for label in placed.axis_labels:
            if label.row > layout.rows:
                continue
            top = layout.axis_tops[label.row]
            left, right = x[label.first_col - 1], x[label.last_col]
            draw.rectangle((left, top, right, top + layout.axis_heights[label.row]), fill="#eff6ff", outline="#93c5fd")
            for index, line in enumerate(label.lines):
                draw.text((left + 4, top + 5 + index * LINE_HEIGHT), line, font=fonts.regular, fill="#1d4ed8")

    tags = []
    for row, row_lanes in layout.lanes.items():
        for lane_index, lane in enumerate(row_lanes):
            top = layout.tag_tops[row] + lane_index * TAG_HEIGHT
            for left, right, placed in lane:
                # Tables with axis labels point at the labels; everything else points at its first cell.
                target = layout.axis_tops[row] if placed.axis_labels and row in layout.axis_heights else tops[row]
                draw.line((left + 4, top + 18, left + 4, target), fill=placed.colour, width=1)
                draw.rectangle((left, top, right, top + 18), fill="white", outline=placed.colour, width=1)
                draw.text((left + 6, top + 2), placed.tag, font=fonts.bold, fill=placed.colour)
                tags.append(Tag(left, top, right, placed))
    return SheetImage(
        image,
        tags,
        values_drawn,
        layout.rows_cut or layout.cols_cut,
        layout.rows,
        layout.cols,
        layout.rows_cut,
        layout.cols_cut,
        boxes,
        problem_cells,
    )


def cell_text(cell) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        # Year first, since 01/12/2026 is two different days depending on who reads it.
        return value.strftime("%Y-%m-%d %H:%M") if value.time() != time() else value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return format(value, ".12g")
    return str(value)


def fill_colour(cell) -> str:
    if cell.fill.patternType == "solid" and cell.fill.fgColor.type == "rgb":
        rgb = cell.fill.fgColor.rgb[-6:]
        if rgb != "000000":
            return "#" + rgb
    return "#ffffff"


def draw_cell_text(image: Image.Image, box, cell, fonts: Fonts) -> bool:
    value = cell_text(cell)
    if not value:
        return False
    left, top, right, bottom = map(int, box)
    width, height = max(1, right - left - 8), max(1, bottom - top - 4)
    layer = Image.new("RGBA", (width * fonts.scale, height * fonts.scale))
    draw = _Pen(layer, fonts.scale)
    font = fonts.bold if cell.font.bold else fonts.regular
    if cell.alignment.wrap_text:
        lines = []
        for paragraph in value.splitlines():
            line = ""
            for word in paragraph.split(" "):
                candidate = (line + " " + word).strip()
                if line and draw.textlength(candidate, font=font) > width:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            lines.append(line)
    else:
        lines = [value.replace("\n", " ")]
    colour = "#172033"
    if cell.font.color is not None and cell.font.color.type == "rgb":
        colour = "#" + cell.font.color.rgb[-6:]
    for index, line in enumerate(lines):
        y = index * LINE_HEIGHT
        if y >= height:
            break
        text_width = draw.textlength(line, font=font)
        alignment = cell.alignment.horizontal
        offset = (
            max(0, (width - text_width) / 2)
            if alignment == "center"
            else max(0, width - text_width)
            if alignment == "right"
            else 0
        )
        draw.text((offset, y), line, font=font, fill=colour)
    image.paste(layer, ((left + 4) * fonts.scale, (top + 3) * fonts.scale), layer)
    return True
