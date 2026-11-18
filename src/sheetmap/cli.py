"""Draw labelled cell ranges over Excel worksheets as PNGs and a standalone HTML page."""

import argparse
from pathlib import Path
import sys

from sheetmap.errors import SheetmapError
from sheetmap.model import MapFile, load_map_file
from sheetmap.render import GROUPS, check, render


def _load(paths: list[Path]) -> MapFile:
    """Combine map files; page settings come from the first file that sets each one."""
    files = [load_map_file(path) for path in paths]
    return MapFile(
        title=next((file.title for file in files if file.title), None),
        maps=[sheet_map for file in files for sheet_map in file.maps],
        group=next((file.group for file in files if file.group), None),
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
    parser.add_argument("maps", nargs="+", type=Path, metavar="MAP", help="YAML map file; repeat to combine")
    parser.add_argument(
        "-o", "--output", type=Path, help="HTML output file; defaults to the map's name with .html (one map file only)"
    )
    parser.add_argument("--title", help="page title; defaults to the map file's title")
    parser.add_argument(
        "--group",
        choices=GROUPS,
        help="one section per map with its sheets side by side (default), "
        "or one section per sheet with every map's copy side by side",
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
        group = args.group or loaded.group or "map"
        print(render(loaded.maps, output, title=args.title or loaded.title, group=group, review=review))
    except (SheetmapError, OSError) as error:
        parser.exit(1, f"Map failed: {error}\n")
