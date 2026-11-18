"""Tag a release and push it; the publish workflow then builds it, uploads it to PyPI and creates a GitHub release."""

import re
import subprocess
import sys


VERSION = re.compile(r"\d+\.\d+\.\d+")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, text=True, capture_output=True).stdout.strip()


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or not VERSION.fullmatch(arguments[0]):
        print("Usage: python scripts/release.py 0.1.0", file=sys.stderr)
        return 1
    tag = f"v{arguments[0]}"
    try:
        if git("status", "--short"):
            raise RuntimeError("The worktree has uncommitted changes; commit or stash them first.")
        if git("branch", "--show-current") != "main":
            raise RuntimeError("Release from main.")
        if git("tag", "--list", tag) or git("ls-remote", "--tags", "origin", f"refs/tags/{tag}"):
            raise RuntimeError(f"Tag {tag} already exists.")
        git("tag", "-a", tag, "-m", f"Release {tag}")
        git("push", "origin", "HEAD", tag)
    except subprocess.CalledProcessError as error:
        print(error.stderr.strip() or error, file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Pushed {tag}. GitHub Actions will publish it to PyPI and create the GitHub release.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
