#!/usr/bin/env python3
"""
Compares the ESPHome release pinned in ./pdm.lock with the previous stable release.
Requires git and Python 3.11+.
"""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

REPO = "https://github.com/esphome/esphome.git"
LOCK_FILE = Path("pdm.lock")
PATHS = (
    "esphome/components/web_server_base",
    "esphome/components/web_server_idf",
    "esphome/components/web_server/web_server.cpp",
    "esphome/core/component.h",
    "esphome/core/log.h",
)


class Args(argparse.Namespace):
    old: str | None
    new: str | None
    lock: Path
    stat: bool
    pager: bool


def git(*args: str, capture: bool = False) -> str:
    """Run git, raising on failure. Return its output if capture is set."""
    executable = shutil.which("git")
    if executable is None:
        sys.exit("error: git is not on PATH")
    result = subprocess.run(  # noqa: S603
        [executable, *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout or ""


def locked_version(lock_path: Path) -> str:
    """Fetch the ESPHome version in pdm.lock"""
    if not lock_path.exists():
        sys.exit(f"{lock_path} not found")

    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    for package in lock.get("package", []):
        if package["name"] == "esphome":
            return package["version"]
    sys.exit(f"esphome is not in {lock_path}")


def release_key(version: str) -> tuple[int, int, int]:
    """Turn '2026.12.0b1' into (2026, 12, 0), ignoring any beta suffix."""
    numbers = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if numbers is None:
        sys.exit(f"error: unexpected version {version!r}")
    major, minor, patch = map(int, numbers.groups())
    return major, minor, patch


def previous_release(version: str) -> str:
    """Finds the previous stable version behind `version`."""
    refs = git("ls-remote", "--tags", "--refs", REPO, capture=True)
    stable: list[str] = re.findall(r"refs/tags/(\d+\.\d+\.\d+)$", refs, re.MULTILINE)
    older = [tag for tag in stable if release_key(tag) < release_key(version)]
    if not older:
        sys.exit(f"error: no release found before {version}")
    return max(older, key=release_key)


def show_diff(old: str, new: str, stat: bool = False, pager: bool = False) -> None:
    """Shallow clone ESPHome and compare versions."""
    with tempfile.TemporaryDirectory() as workdir:
        shallow = ("--quiet", "--depth=1", "--filter=blob:none")
        git("-c", "advice.detachedHead=false", "clone", *shallow, "--no-checkout", f"--branch={new}", REPO, workdir)
        git("-C", workdir, "fetch", *shallow, "origin", f"refs/tags/{old}:refs/tags/{old}")
        revisions = (old, new, "--", *PATHS)
        if not git("-C", workdir, "diff", "--name-only", *revisions, capture=True):
            print("No changes found.")
            return
        options = ["--stat"] if stat else []
        paging = [] if pager else ["--no-pager"]
        git("-C", workdir, *paging, "diff", *options, *revisions)


def parse_args() -> Args:
    parser = argparse.ArgumentParser(description="Show internal changes in ESPHome that may impact this project.")
    parser.add_argument("--old", help="base tag (default: release before --new)")
    parser.add_argument("--new", help="target tag (default: locked version)")
    parser.add_argument("--lock", type=Path, default=LOCK_FILE, help="lock file (default: ./pdm.lock)")
    parser.add_argument("--stat", action="store_true", help="only summarize changed files")
    parser.add_argument("--pager", action="store_true", help="optionally use pager to show results")
    return parser.parse_args(namespace=Args())


def main() -> None:
    args = parse_args()
    new = args.new or locked_version(args.lock)
    old = args.old or previous_release(new)
    print(f"Comparing ESPHome {old} -> {new}", file=sys.stderr)
    show_diff(old, new, args.stat, args.pager)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"error: git failed with exit code {error.returncode}")
