"""Render maps to PNGs, a manifest and a standalone HTML page."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
import warnings
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.workbook import Workbook

from sheetmap.addressing import area_text
from sheetmap.draw import COLOURS, Placed, SheetImage, load_fonts, place, render_sheet
from sheetmap.errors import SheetmapError
from sheetmap.layout import Figure, Layout, arrange, check_layout
from sheetmap.model import Preview, SheetMap, validate
from sheetmap.page import GENERATOR, render_page


@dataclass(frozen=True)
class DrawnCell:
    """One of a region's problem cells, measured like the region."""

    ref: str
    problem: str
    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True)
class DrawnRegion:
    """Where a region sits on its sheet, and in the image, measured from the top left at scale 1.

    ``problem_cells`` are those that the image shows: a preview can end above one.
    """

    label: str
    ref: str
    area: str
    problem: str | None
    left: int
    top: int
    right: int
    bottom: int
    problem_cells: list[DrawnCell]


@dataclass(frozen=True)
class DrawnSheet:
    """One sheet of a workbook as a PNG, to be shown at ``width`` by ``height``.

    ``cut`` says that a preview left some of the sheet out.
    """

    sheet: str
    png: bytes
    width: int
    height: int
    cut: bool
    regions: list[DrawnRegion]


def draw(sheet_map: SheetMap, *, preview: Preview | None = None, scale: int = 1) -> list[DrawnSheet]:
    """Draw a map's sheets in memory, for a program that shows them itself. Nothing is written.

    ``preview`` limits every sheet that the map sets no limit of its own for. ``scale`` draws with that many
    pixels for each one, for a sharp screen: show the image at its ``width`` and ``height``, which stay the same.
    """
    if scale not in range(1, 5):
        raise SheetmapError("Scale must be a whole number from 1 to 4")
    (sheet_map,) = _checked([sheet_map])
    fonts = load_fonts(scale)
    sheets = []
    with _open(sheet_map) as book:
        for sheet_name, regions in place(book, sheet_map).items():
            drawn = render_sheet(book[sheet_name], regions, sheet_map, fonts, preview)
            png = BytesIO()
            drawn.image.save(png, "PNG")
            width, height = (size // scale for size in drawn.image.size)
            places = [_drawn_region(placed, box, drawn) for placed, box in drawn.boxes]
            sheets.append(DrawnSheet(sheet_name, png.getvalue(), width, height, drawn.truncated, places))
    return sheets


def _drawn_region(placed: Placed, box: tuple[float, float, float, float], drawn: SheetImage) -> DrawnRegion:
    region = placed.region
    cells = [
        DrawnCell(ref, region.problem_cells[ref], *map(round, at))
        for ref, at in drawn.problem_cells.get(region.label, {}).items()
    ]
    return DrawnRegion(region.label, region.ref, area_text(*placed.area), placed.problem, *map(round, box), cells)


def render(
    maps: Iterable[SheetMap],
    output: str | Path,
    title: str | None = None,
    *,
    layout: Layout | None = None,
    review: bool = False,
) -> Path:
    """Write ``output`` (an .html file) and ``<stem>_assets/`` holding a PNG per sheet and ``manifest.json``.

    ``layout`` arranges the images; by default each map gets a section with its sheets side by side.
    See ``sheetmap.Layout``. ``review`` adds clickable labels and a summary of requested changes.

    Only sheets with regions are drawn. Formula cells show their saved values. Workbooks are opened for
    reading and never saved. An existing HTML file is replaced only if sheetmap wrote it.
    """
    layout = layout or Layout()
    check_layout(layout)
    output = Path(output)
    if output.suffix.lower() != ".html":
        raise SheetmapError("Output must be an .html file")
    maps = _checked(maps)
    if output.exists() and GENERATOR not in output.read_text(encoding="utf-8", errors="replace")[:2048]:
        raise SheetmapError(f"{output} exists and was not written by sheetmap; choose another output")
    assets = output.parent / (output.stem + "_assets")
    assets.mkdir(parents=True, exist_ok=True)
    fonts = load_fonts()
    figures, manifest, kinds = [], [], set()
    for sheet_map in maps:
        with _open(sheet_map) as book:
            for sheet_name, regions in place(book, sheet_map).items():
                drawn = render_sheet(book[sheet_name], regions, sheet_map, fonts)
                png = _slug(sheet_map.resolved_key, sheet_name) + ".png"
                drawn.image.save(assets / png)
                figures.append(_figure(sheet_map, sheet_name, drawn, (assets / png).read_bytes(), review))
                kinds.update(placed.kind for placed in regions if not placed.region.colour and not placed.problem)
                manifest.append(_manifest_entry(sheet_map, sheet_name, drawn, png))
    if not manifest:
        raise SheetmapError("No regions to draw")
    page_title = title or (maps[0].resolved_title if len(maps) == 1 else "Sheet maps")
    storage_key = None
    if review:
        storage_key = "sheetmap-review-" + hashlib.sha256(str(output.resolve()).encode()).hexdigest()[:16]
    legend = {kind: colour for kind, colour in COLOURS.items() if kind in kinds}
    grids = arrange(figures, layout)
    page = render_page(page_title, grids, fit=layout.fit, legend=legend, storage_key=storage_key)
    output.write_text(page, encoding="utf-8")
    (assets / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return output


def check(maps: Iterable[SheetMap]) -> dict[str, int]:
    """Check every map against its workbook without drawing or writing anything."""
    maps = _checked(maps)
    sheets = regions = 0
    for sheet_map in maps:
        with _open(sheet_map) as book:
            placed = place(book, sheet_map)
        sheets += len(placed)
        regions += sum(len(items) for items in placed.values())
    return {"maps": len(maps), "sheets": sheets, "regions": regions}


def _checked(maps: Iterable[SheetMap]) -> list[SheetMap]:
    maps = list(maps)
    if not maps:
        raise SheetmapError("Provide at least one map")
    keys = set()
    for sheet_map in maps:
        validate(sheet_map)
        if sheet_map.resolved_key in keys:
            raise SheetmapError(f"Duplicate map key {sheet_map.resolved_key!r}; give each map its own key")
        keys.add(sheet_map.resolved_key)
    return maps


@contextmanager
def _open(sheet_map: SheetMap) -> Iterator[Workbook]:
    # Full mode, not read-only: merged ranges, fills and borders are only available there.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        try:
            source = BytesIO(sheet_map.workbook) if isinstance(sheet_map.workbook, bytes) else sheet_map.workbook
            book = load_workbook(source, data_only=True)
        except (OSError, BadZipFile, InvalidFileException, KeyError) as error:
            raise SheetmapError(f"Cannot open {sheet_map.workbook_name}: {error}") from error
    try:
        yield book
    finally:
        book.close()


def _slug(key: str, sheet: str) -> str:
    readable = re.sub(r"[^a-z0-9]+", "_", (key + "__" + sheet).lower()).strip("_")
    return readable + "_" + hashlib.sha256((key + "\0" + sheet).encode()).hexdigest()[:8]


def _figure(sheet_map: SheetMap, sheet_name: str, drawn: SheetImage, png: bytes, review: bool) -> Figure:
    width, height = drawn.image.size
    return Figure(
        map_key=sheet_map.resolved_key,
        map_title=sheet_map.resolved_title,
        subtitle=sheet_map.subtitle,
        workbook=sheet_map.workbook_name,
        sheet=sheet_name,
        png=png,
        width=width,
        height=height,
        regions=len(drawn.tags),
        rows=drawn.rows,
        cols=drawn.cols,
        rows_cut=drawn.rows_cut,
        cols_cut=drawn.cols_cut,
        buttons=_review_buttons(sheet_map, sheet_name, drawn) if review else [],
    )


def _review_buttons(sheet_map: SheetMap, sheet_name: str, drawn: SheetImage) -> list[str]:
    width, height = drawn.image.size
    buttons = []
    for tag in drawn.tags:
        region = tag.placed.region
        field = {
            "id": json.dumps([sheet_map.resolved_key, region.label], separators=(",", ":")),
            "map": sheet_map.resolved_title,
            "details": dict(sheet_map.details),
            "workbook": sheet_map.workbook_name,
            "sheet": sheet_name,
            "label": region.label,
            "current": region.ref,
            "kind": tag.placed.kind,
            "scope": sheet_map.scope,
        }
        style = (
            f"left:{tag.left / width * 100:.8f}%;top:{tag.top / height * 100:.8f}%;"
            f"width:{(tag.right - tag.left) / width * 100:.8f}%;height:{19 / height * 100:.8f}%"
        )
        buttons.append(
            f'<button type="button" class="range-review" data-field="{escape(json.dumps(field), quote=True)}" '
            f'style="{style}" '
            f'aria-label="Review {escape(region.label, quote=True)} on {escape(sheet_name, quote=True)}" '
            f'title="Review {escape(region.label, quote=True)}: {escape(region.ref, quote=True)}"></button>'
        )
    return buttons


def _manifest_entry(sheet_map: SheetMap, sheet_name: str, drawn: SheetImage, png: str) -> dict:
    width, height = drawn.image.size
    return {
        "key": sheet_map.resolved_key,
        "title": sheet_map.resolved_title,
        "subtitle": sheet_map.subtitle,
        "workbook": sheet_map.workbook_name,
        "sheet": sheet_name,
        "png": png,
        "width": width,
        "height": height,
        "values_drawn": drawn.values_drawn,
        "truncated": drawn.truncated,
        "regions": [
            {
                "label": tag.placed.region.label,
                "ref": tag.placed.region.ref,
                "kind": tag.placed.kind,
                "area": area_text(*tag.placed.area),
                "axis_labels": [label.text for label in tag.placed.axis_labels],
                "problem": tag.placed.problem,
                "problem_cells": dict(tag.placed.region.problem_cells),
            }
            for tag in drawn.tags
        ],
    }
