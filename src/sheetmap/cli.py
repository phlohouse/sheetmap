"""Draw labelled cell ranges over Excel worksheets as PNGs and a standalone HTML page."""

import argparse
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
import sys

from sheetmap.errors import SheetmapError
from sheetmap.layout import DIMENSIONS, SECTION_CHOICES, Layout
from sheetmap.model import MapFile, load_map_file
from sheetmap.render import check, render


def _load(paths: list[Path]) -> MapFile:
    """Combine map files; page settings come from the first file that sets each one."""
    files = [load_map_file(path) for path in paths]
    return MapFile(
        title=next((file.title for file in files if file.title), None),
        maps=[sheet_map for file in files for sheet_map in file.maps],
        layout=next((file.layout for file in files if file.layout), None),
        review=next((file.review for file in files if file.review is not None), None),
    )


def check_main(arguments: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="sheetmap check", description="Check map files against their workbooks without writing anything."
    )
    parser.add_argument("maps", nargs="+", type=Path, metavar="MAP")
    args = parser.parse_args(arguments)
    try:
        summary = check(_load(args.maps).maps)
    except (SheetmapError, OSError) as error:
        parser.exit(1, f"Check failed: {error}\n")
    print(f"OK: {summary['maps']} maps, {summary['sheets']} sheets, {summary['regions']} regions")


def main(arguments: list[str] | None = None) -> None:
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments[:1] == ["check"]:
        check_main(arguments[1:])
        return
    parser = argparse.ArgumentParser(
        prog="sheetmap",
        description=__doc__,
        epilog="Also: `sheetmap check MAP...` checks map files without writing anything.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('sheetmap')}")
    parser.add_argument("maps", nargs="+", type=Path, metavar="MAP", help="YAML map file; repeat to combine")
    parser.add_argument(
        "-o", "--output", type=Path, help="HTML output file; defaults to the map's name with .html (one map file only)"
    )
    parser.add_argument("--title", help="page title; defaults to the map file's title")
    layout = parser.add_argument_group("layout", "override the map file's layout; see the README")
    layout.add_argument("--sections", choices=SECTION_CHOICES, help="what each section of the page holds")
    layout.add_argument("--rows", choices=DIMENSIONS, help="what each row of a section holds")
    layout.add_argument("--columns", choices=DIMENSIONS, help="what each column holds, lined up down the page")
    layout.add_argument("--wrap", type=int, metavar="N", help="flow images into N columns")
    layout.add_argument(
        "--fit", action=argparse.BooleanOptionalAction, help="scale images in grids to their column (default: off)"
    )
    parser.add_argument(
        "--review",
        action=argparse.BooleanOptionalAction,
        help="add clickable labels for requesting changes, and a copyable summary (default: off)",
    )
    args = parser.parse_args(arguments)
    if args.output is None and len(args.maps) > 1:
        parser.error("give --output when combining map files")
    output = args.output or args.maps[0].with_suffix(".html")
    try:
        loaded = _load(args.maps)
        review = args.review if args.review is not None else bool(loaded.review)
        overrides = {
            name: getattr(args, name)
            for name in ("sections", "rows", "columns", "wrap", "fit")
            if getattr(args, name) is not None
        }
        if {"rows", "columns", "wrap"} & set(overrides):
            # Naming an arrangement on the command line replaces the file's arrangement, not just one axis.
            base = replace(loaded.layout or Layout(), rows=None, columns=None, wrap=None, cells=None)
        else:
            base = loaded.layout or Layout()
        page_layout = replace(base, **overrides)
        print(render(loaded.maps, output, title=args.title or loaded.title, layout=page_layout, review=review))
    except (SheetmapError, OSError) as error:
        parser.exit(1, f"Map failed: {error}\n")
