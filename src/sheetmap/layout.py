"""A small layout engine: arrange sheet images into sections, rows and columns.

Every image has two dimensions: the map it belongs to and the sheet it shows. A layout says which
dimension forms the sections, which forms the rows and which forms the columns. Column widths are
shared across sections, so the same map or sheet lines up all the way down the page. Explicit
``cells`` place images by hand instead.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from sheetmap.errors import SheetmapError


DIMENSIONS = ("map", "sheet")
SECTION_CHOICES = ("auto", "none", *DIMENSIONS)
EMPTY_COLUMN_WIDTH = 200


@dataclass
class Figure:
    """One sheet image and what the page says about it."""

    map_key: str
    map_title: str
    subtitle: str | None
    workbook: str
    sheet: str
    png: bytes
    width: int
    height: int
    regions: int
    rows: int
    cols: int
    rows_cut: bool = False
    cols_cut: bool = False
    buttons: list[str] = field(default_factory=list)

    @property
    def map_name(self) -> str:
        return join(self.map_title, self.subtitle)

    def value(self, dimension: str) -> str:
        return self.map_key if dimension == "map" else self.sheet

    def label(self, dimension: str) -> str:
        return self.map_name if dimension == "map" else self.sheet


@dataclass(frozen=True)
class Layout:
    """How the page arranges sheet images.

    ``sections``, ``rows`` and ``columns`` each take ``"map"`` or ``"sheet"``, and each dimension can be
    used once. ``sections`` also takes ``"none"`` for one undivided grid, or ``"auto"``, which uses
    whichever dimension ``rows`` and ``columns`` leave free (``"map"`` when both are free).

    When only one of ``rows`` and ``columns`` is set, the free dimension fills the other. When neither
    is set, images flow: side by side while they fit, or ``wrap`` to a column count.

    ``fit`` scales grids down to the window, every image by the same amount; otherwise images keep their
    full size and the page scrolls sideways when they do not fit. Flowing images always keep their size.

    ``cells`` places images by hand, as rows of ``"map/sheet"`` references, where map is a map's key or
    title. ``None`` leaves a gap. Images not referenced are left out.
    """

    sections: str = "auto"
    rows: str | None = None
    columns: str | None = None
    wrap: int | None = None
    fit: bool = False
    cells: Sequence[Sequence[str | None]] | None = None


@dataclass
class Slot:
    figure: Figure
    caption: str | None


@dataclass
class Grid:
    """One section of the page. ``rows`` holds ``None`` where a grid position has no image."""

    heading: str | None
    rows: list[list[Slot | None]]
    column_headers: list[str] | None = None
    row_headers: list[str] | None = None
    flow: bool = False
    gaps_say: str = ""
    column_widths: list[int] = field(default_factory=list)


def check_layout(layout: Layout) -> None:
    if layout.sections not in SECTION_CHOICES:
        raise SheetmapError(f"Layout sections must be one of {', '.join(SECTION_CHOICES)}, not {layout.sections!r}")
    for axis in ("rows", "columns"):
        value = getattr(layout, axis)
        if value is not None and value not in DIMENSIONS:
            raise SheetmapError(f"Layout {axis} must be map or sheet, not {value!r}")
    used = [d for d in (layout.sections, layout.rows, layout.columns) if d in DIMENSIONS]
    if len(used) != len(set(used)):
        raise SheetmapError("Layout uses the same dimension twice; give sections, rows and columns different ones")
    if layout.wrap is not None:
        if layout.wrap < 1:
            raise SheetmapError("Layout wrap must be at least 1")
        if layout.columns or layout.rows or layout.cells:
            raise SheetmapError("Layout wrap only applies when images flow, without rows, columns or cells")
    if layout.cells is not None:
        if layout.rows or layout.columns or layout.sections in DIMENSIONS:
            raise SheetmapError("Layout cells place images by hand; leave out sections, rows and columns")
        if not layout.cells or not all(isinstance(row, list | tuple) and row for row in layout.cells):
            raise SheetmapError("Layout cells must be a list of non-empty rows")


def arrange(figures: list[Figure], layout: Layout) -> list[Grid]:
    """Turn figures into grids, in the order maps were given and sheets appear in each workbook."""
    check_layout(layout)
    if layout.cells is not None:
        grids = [_explicit(figures, layout.cells)]
    else:
        grids = _by_dimension(figures, layout)
    _share_column_widths(grids)
    return grids


def _by_dimension(figures: list[Figure], layout: Layout) -> list[Grid]:
    rows, columns = layout.rows, layout.columns
    sections = _sections(layout)
    free = [d for d in DIMENSIONS if d not in (sections, rows, columns)]
    # With one axis named, the free dimension fills the other, so each position holds one image.
    if free and (rows or columns):
        if rows:
            columns = free.pop()
        else:
            rows = free.pop()

    def caption(figure: Figure) -> str | None:
        return join(*(figure.label(d) for d in free)) or None

    row_values = _ordered(figures, rows)
    column_values = _ordered(figures, columns)
    grids = []
    for heading, members in _group(figures, sections):
        if not rows and not columns:
            slots = [Slot(f, caption(f)) for f in members]
            if layout.wrap:
                chunks = [slots[i : i + layout.wrap] for i in range(0, len(slots), layout.wrap)]
                grids.append(Grid(heading, chunks))
            else:
                grids.append(Grid(heading, [slots], flow=True))
            continue
        at = {(f.value(rows) if rows else None, f.value(columns) if columns else None): f for f in members}
        grid_rows, row_headers = [], []
        for row_value in row_values or [None]:
            cells = [at.get((row_value, column_value)) for column_value in column_values or [None]]
            if not any(cells):
                continue
            grid_rows.append([Slot(f, caption(f)) if f else None for f in cells])
            if rows:
                row_headers.append(_label(figures, rows, row_value))
        grids.append(
            Grid(
                heading,
                grid_rows,
                column_headers=[_label(figures, columns, v) for v in column_values] if columns else None,
                row_headers=row_headers if rows else None,
                gaps_say=f"No regions on this {'sheet' if 'sheet' in (rows, columns) else 'map'}",
            )
        )
    return grids


def _sections(layout: Layout) -> str | None:
    if layout.sections == "none" or layout.cells is not None:
        return None
    if layout.sections in DIMENSIONS:
        return layout.sections
    free = [d for d in DIMENSIONS if d not in (layout.rows, layout.columns)]
    return free[0] if free else None


def _group(figures: list[Figure], dimension: str | None) -> list[tuple[str | None, list[Figure]]]:
    if dimension is None:
        return [(None, figures)]
    return [
        (_label(figures, dimension, value), [f for f in figures if f.value(dimension) == value])
        for value in _ordered(figures, dimension)
    ]


def _ordered(figures: list[Figure], dimension: str | None) -> list[str]:
    return list(dict.fromkeys(f.value(dimension) for f in figures)) if dimension else []


def _label(figures: list[Figure], dimension: str, value: str) -> str:
    return next(f.label(dimension) for f in figures if f.value(dimension) == value)


def _explicit(figures: list[Figure], cells: Sequence[Sequence[str | None]]) -> Grid:
    lookup: dict[str, Figure | None] = {}
    for figure in figures:
        for name in dict.fromkeys((figure.map_key, figure.map_title)):
            reference = f"{name}/{figure.sheet}"
            # Two maps sharing a title make the title ambiguous; their keys still work.
            lookup[reference] = None if reference in lookup and lookup[reference] is not figure else figure
    width = max(len(row) for row in cells)
    rows = []
    for row in cells:
        slots: list[Slot | None] = []
        for reference in row:
            if reference is None:
                slots.append(None)
                continue
            if reference not in lookup:
                known = ", ".join(f"{f.map_key}/{f.sheet}" for f in figures)
                raise SheetmapError(f"Layout cell {reference!r} matches no image; images are {known}")
            figure = lookup[reference]
            if figure is None:
                raise SheetmapError(f"Layout cell {reference!r} matches more than one map; use a map key")
            slots.append(Slot(figure, join(figure.map_name, figure.sheet)))
        rows.append(slots + [None] * (width - len(slots)))
    return Grid(None, rows)


def _share_column_widths(grids: list[Grid]) -> None:
    """Give each column the width of its widest image on the whole page, so columns line up.

    Fitted pages size columns in proportion to these widths, which scales every image by the same amount.
    """
    widths: dict[int, int] = {}
    for grid in grids:
        if grid.flow:
            continue
        for row in grid.rows:
            for index, slot in enumerate(row):
                width = slot.figure.width if slot else 0
                widths[index] = max(widths.get(index, 0), width)
    for grid in grids:
        if not grid.flow:
            count = max(len(row) for row in grid.rows) if grid.rows else 0
            grid.column_widths = [widths.get(i) or EMPTY_COLUMN_WIDTH for i in range(count)]


def join(*parts: str | None) -> str:
    return " · ".join(part for part in parts if part)
