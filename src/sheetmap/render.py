"""Render maps to PNGs, a manifest and a standalone HTML page."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
import hashlib
from html import escape
import json
from pathlib import Path
import re
import warnings
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.workbook import Workbook

from sheetmap.addressing import area_text
from sheetmap.draw import COLOURS, SheetImage, load_fonts, place, render_sheet
from sheetmap.errors import SheetmapError
from sheetmap.model import SheetMap, validate
from sheetmap.page import GENERATOR, Figure, render_page


GROUPS = ("map", "sheet")


def render(
    maps: Iterable[SheetMap],
    output: str | Path,
    title: str | None = None,
    *,
    group: str = "map",
    review: bool = False,
) -> Path:
    """Write ``output`` (an .html file) and ``<stem>_assets/`` holding a PNG per sheet and ``manifest.json``.

    ``group="map"`` gives each map a section with its sheets side by side; ``group="sheet"`` gives each
    sheet name a section with that sheet from every map side by side, to compare examples. ``review``
    adds clickable labels and a summary of requested changes.

    Only sheets with regions are drawn. Formula cells show their saved values. Workbooks are opened for
    reading and never saved. An existing HTML file is replaced only if sheetmap wrote it.
    """
    if group not in GROUPS:
        raise SheetmapError(f"Group must be one of {', '.join(GROUPS)}, not {group!r}")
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
                kinds.update(placed.kind for placed in regions if not placed.region.colour)
                manifest.append(_manifest_entry(sheet_map, sheet_name, drawn, png))
    if not manifest:
        raise SheetmapError("No regions to draw")
    page_title = title or (maps[0].resolved_title if len(maps) == 1 else "Sheet maps")
    storage_key = None
    if review:
        storage_key = "sheetmap-review-" + hashlib.sha256(str(output.resolve()).encode()).hexdigest()[:16]
    legend = {kind: colour for kind, colour in COLOURS.items() if kind in kinds}
    page = render_page(page_title, figures, group=group, legend=legend, storage_key=storage_key)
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
            book = load_workbook(sheet_map.workbook, data_only=True)
        except (OSError, BadZipFile, InvalidFileException, KeyError) as error:
            raise SheetmapError(f"Cannot open {sheet_map.workbook}: {error}") from error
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
        workbook=Path(sheet_map.workbook).name,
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
            "workbook": Path(sheet_map.workbook).name,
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
        "workbook": Path(sheet_map.workbook).name,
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
            }
            for tag in drawn.tags
        ],
    }
