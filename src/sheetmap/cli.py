"""Draw labelled cell ranges over Excel worksheets as PNGs and a standalone HTML review page."""

import argparse
from pathlib import Path
import sys

from sheetmap.errors import SheetmapError
from sheetmap.model import load_map_file
from sheetmap.render import check, render


def _load(paths: list[Path]) -> tuple[str | None, list]:
    title, maps = None, []
    for path in paths:
        file_title, file_maps = load_map_file(path)
        title = title or file_title
        maps.extend(file_maps)
    return title, maps


def check_main(arguments: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="sheetmap check", description="Check map files against their workbooks without writing anything."
    )
    parser.add_argument("maps", nargs="+", type=Path, metavar="MAP")
    args = parser.parse_args(arguments)
    try:
        summary = check(_load(args.maps)[1])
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
    args = parser.parse_args(arguments)
    if args.output is None and len(args.maps) > 1:
        parser.error("give --output when combining map files")
    output = args.output or args.maps[0].with_suffix(".html")
    try:
        title, maps = _load(args.maps)
        print(render(maps, output, title=args.title or title))
    except (SheetmapError, OSError) as error:
        parser.exit(1, f"Map failed: {error}\n")
