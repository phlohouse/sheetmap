"""Map definitions: which ranges of which workbook to label, in Python or a YAML map file."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any

import yaml

from sheetmap.addressing import Reference, parse_reference
from sheetmap.errors import SheetmapError
from sheetmap.layout import Layout, check_layout


KINDS = ("cell", "range", "list", "table")
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_COLUMN_KEY = re.compile(r"^[A-Za-z]{1,3}$")


@dataclass(frozen=True)
class Region:
    """A labelled cell or range.

    ``kind`` defaults to ``table`` when ``columns`` or ``rows`` are given, ``cell`` for a single cell and
    ``range`` otherwise. ``columns`` labels columns by letter, and ``rows`` labels rows by number for
    tables that read across. A column without a label continues the label to its left when its cells are
    empty, so merged headers can share one label.

    ``problem`` marks a region that did not come out right, such as ``no value``: it is drawn in red, with
    the text after its label. ``problem_cells`` marks single cells inside a region that is otherwise right, by
    address, such as ``{"B7": "'high' is not a number"}``: only those cells are red.
    """

    label: str
    ref: str
    kind: str | None = None
    columns: Mapping[str, str] | None = None
    rows: Mapping[str, str] | None = None
    colour: str | None = None
    problem: str | None = None
    problem_cells: Mapping[str, str] = field(default_factory=dict)

    @property
    def resolved_kind(self) -> str:
        if self.kind:
            return self.kind
        if self.columns or self.rows:
            return "table"
        return "cell" if parse_reference(self.ref).is_cell else "range"


@dataclass(frozen=True)
class Preview:
    """Limit a large sheet to this many rows and columns.

    The preview always reaches the first row and last column of every region. Regions that run further
    down are cut off at the preview's edge.
    """

    rows: int
    columns: int


@dataclass(frozen=True)
class SheetMap:
    """The regions to draw over one workbook, given as a path or as the workbook's bytes.

    ``details`` are extra lines shown with review requests, such as a schema path or version. ``scope``,
    when given, offers reviewers a checkbox with that text, for example ``Apply to every version``.

    A map that does not fit its workbook is an error. With ``strict`` off it is drawn as far as it goes, so
    a workbook whose layout changed can still be looked at: a table with values outside its labels is
    marked with that problem, and a region on a sheet that the workbook lacks is left out.
    """

    workbook: str | Path | bytes
    regions: Sequence[Region]
    title: str | None = None
    subtitle: str | None = None
    key: str | None = None
    details: Mapping[str, str] = field(default_factory=dict)
    scope: str | None = None
    preview: Mapping[str, Preview] = field(default_factory=dict)
    strict: bool = True

    @property
    def workbook_name(self) -> str:
        return (self.title or "Workbook") if isinstance(self.workbook, bytes) else Path(self.workbook).name

    @property
    def resolved_title(self) -> str:
        return self.title or Path(self.workbook_name).stem

    @property
    def resolved_key(self) -> str:
        return self.key or self.resolved_title + "--" + Path(self.workbook_name).stem


def validate(sheet_map: SheetMap) -> None:
    """Check a map's own consistency. Checks against the workbook happen when it is rendered."""
    labels = set()
    for region in sheet_map.regions:
        where = f"region {region.label!r} in {sheet_map.resolved_title}"
        if not region.label:
            raise SheetmapError(f"A region in {sheet_map.resolved_title} has no label")
        if region.label in labels:
            raise SheetmapError(f"Duplicate label {region.label!r} in {sheet_map.resolved_title}")
        labels.add(region.label)
        reference = parse_reference(region.ref)
        kind = region.resolved_kind
        if kind not in KINDS:
            raise SheetmapError(f"Unknown kind {kind!r} for {where}; use one of {', '.join(KINDS)}")
        if kind == "cell" and not reference.is_cell:
            raise SheetmapError(f"Cell {where} must refer to one cell, not {region.ref!r}")
        if (region.columns or region.rows) and kind != "table":
            raise SheetmapError(f"Only tables can label columns or rows ({where})")
        if region.columns and region.rows:
            raise SheetmapError(f"Give columns or rows, not both ({where})")
        if region.columns and not all(_COLUMN_KEY.match(key) for key in region.columns):
            raise SheetmapError(f"Column labels must be keyed by column letter ({where})")
        if region.rows and not all(str(key).isdigit() for key in region.rows):
            raise SheetmapError(f"Row labels must be keyed by row number ({where})")
        for cell in region.problem_cells:
            place = parse_reference(cell)
            if place.sheet not in (None, reference.sheet) or not place.is_cell or not _holds(reference, place):
                raise SheetmapError(f"Problem cell {cell!r} is not a cell of {region.ref} ({where})")
        if region.colour and not _COLOUR.match(region.colour):
            raise SheetmapError(f"Colour for {where} must look like #1d4ed8")
    for sheet, preview in sheet_map.preview.items():
        if preview.rows < 1 or preview.columns < 1:
            raise SheetmapError(f"Preview for sheet {sheet!r} needs at least one row and column")


def _holds(area: Reference, cell: Reference) -> bool:
    return area.first_col <= cell.first_col <= area.last_col and (
        area.first_row <= cell.first_row <= (area.last_row or cell.first_row)
    )


@dataclass(frozen=True)
class MapFile:
    """A map file's maps and page settings. ``layout`` and ``review`` are ``None`` when the file leaves them out."""

    title: str | None
    maps: list[SheetMap]
    layout: Layout | None = None
    review: bool | None = None


_PAGE_KEYS = {"layout", "review"}
_LAYOUT_KEYS = {"sections", "rows", "columns", "wrap", "fit", "cells"}
_FILE_KEYS = {"title", "maps"} | _PAGE_KEYS
_MAP_KEYS = {"workbook", "regions", "title", "subtitle", "key", "details", "scope", "preview"}
_REGION_KEYS = {"label", "ref", "kind", "columns", "rows", "colour", "problem", "problem_cells"}


def load_map_file(path: str | Path) -> MapFile:
    """Read a YAML map file. Workbook paths resolve relative to the file.

    The file holds either one map at the top level, or ``maps:`` with a list of them and an optional
    page ``title``. Either form can set ``layout`` and ``review`` for the page.
    """
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise SheetmapError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise SheetmapError(f"{path}: expected a mapping at the top level")
    if "maps" in data:
        _known(data, _FILE_KEYS, path)
        entries = data["maps"]
        if not isinstance(entries, list) or not entries:
            raise SheetmapError(f"{path}: maps must be a non-empty list")
        page = data
    else:
        _known(data, _MAP_KEYS | _PAGE_KEYS, path)
        page = {key: data[key] for key in _PAGE_KEYS if key in data}
        entries = [{key: value for key, value in data.items() if key not in _PAGE_KEYS}]
    if page.get("review") not in (None, True, False):
        raise SheetmapError(f"{path}: review must be true or false")
    maps = [_map_from(entry, path) for entry in entries]
    for sheet_map in maps:
        validate(sheet_map)
    layout = _layout_from(page["layout"], path) if "layout" in page else None
    return MapFile(page.get("title"), maps, layout, page.get("review"))


def _layout_from(data: Any, path: Path) -> Layout:
    if not isinstance(data, dict):
        raise SheetmapError(f"{path}: layout must be a mapping")
    _known(data, _LAYOUT_KEYS, path)
    if "wrap" in data and not isinstance(data["wrap"], int):
        raise SheetmapError(f"{path}: layout wrap must be a whole number")
    if "fit" in data and not isinstance(data["fit"], bool):
        raise SheetmapError(f"{path}: layout fit must be true or false")
    cells = data.get("cells")
    if cells is not None:
        if not isinstance(cells, list) or not all(isinstance(row, list) for row in cells):
            raise SheetmapError(f"{path}: layout cells must be a list of rows")
        cells = [[None if cell is None else str(cell) for cell in row] for row in cells]
    layout = Layout(
        sections=str(data.get("sections", "auto")),
        rows=data.get("rows"),
        columns=data.get("columns"),
        wrap=data.get("wrap"),
        fit=data.get("fit", False),
        cells=cells,
    )
    try:
        check_layout(layout)
    except SheetmapError as error:
        raise SheetmapError(f"{path}: {error}") from error
    return layout


def _map_from(entry: Any, path: Path) -> SheetMap:
    if not isinstance(entry, dict):
        raise SheetmapError(f"{path}: each map must be a mapping")
    _known(entry, _MAP_KEYS, path)
    for required in ("workbook", "regions"):
        if required not in entry:
            raise SheetmapError(f"{path}: a map is missing {required!r}")
    if not isinstance(entry["regions"], list):
        raise SheetmapError(f"{path}: regions must be a list")
    regions = []
    for item in entry["regions"]:
        if not isinstance(item, dict):
            raise SheetmapError(f"{path}: each region must be a mapping")
        _known(item, _REGION_KEYS, path)
        if "label" not in item or "ref" not in item:
            raise SheetmapError(f"{path}: each region needs a label and a ref")
        regions.append(
            Region(
                label=str(item["label"]),
                ref=str(item["ref"]),
                kind=item.get("kind"),
                columns=_labels(item.get("columns"), path),
                rows=_labels(item.get("rows"), path),
                colour=item.get("colour"),
                problem=item.get("problem"),
                problem_cells=_labels(item.get("problem_cells"), path) or {},
            )
        )
    preview = {}
    for sheet, limits in (entry.get("preview") or {}).items():
        if not isinstance(limits, dict) or set(limits) - {"rows", "columns"}:
            raise SheetmapError(f"{path}: preview for {sheet!r} takes rows and columns")
        preview[str(sheet)] = Preview(int(limits.get("rows", 40)), int(limits.get("columns", 20)))
    return SheetMap(
        workbook=path.parent / entry["workbook"],
        regions=regions,
        title=entry.get("title"),
        subtitle=entry.get("subtitle"),
        key=entry.get("key"),
        details={str(name): str(value) for name, value in (entry.get("details") or {}).items()},
        scope=entry.get("scope"),
        preview=preview,
    )


def _labels(value: Any, path: Path) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise SheetmapError(f"{path}: columns, rows and problem_cells must map a column, row or cell to a few words")
    return {str(key).upper(): str(label) for key, label in value.items()}


def _known(data: dict, allowed: set[str], path: Path) -> None:
    if unknown := set(data) - allowed:
        raise SheetmapError(f"{path}: unknown setting {', '.join(sorted(map(str, unknown)))}")
