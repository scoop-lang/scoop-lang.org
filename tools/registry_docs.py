#!/usr/bin/env python3
"""Select one published version per library and run scoop doc by target."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urljoin

REGISTRY = "https://registry.scoop-lang.org/"
# Prefer the larger Linux runner for shared libraries. Only use cross targets
# with an available SDK (the Windows LLVM-MinGW SDK ships with its target).
TARGETS = {
    "x86_64-unknown-linux-gnu": "Linux",
    "aarch64-apple-darwin": "macOS",
    "x86_64-w64-windows-llvm-mingw-ucrt": "Windows",
    "aarch64-apple-ios": "iOS",
}
DEFAULT_TARGET = next(iter(TARGETS))
ROOT_CONE = "local.apidoc:website:0.1.0"


def select_libraries(search: dict) -> dict:
    """PM already prefers stable versions and excludes fully yanked packages."""
    if (
        search["schema"] != 1
        or search["registry"] != REGISTRY
        or search["index"]["stale"]
    ):
        raise ValueError("expected a fresh schema 1 snapshot of the official registry")
    libraries = {}
    for package in search["packages"]:
        if package["kind"] not in ("library", "dynamic-library") or package["yanked"]:
            continue
        coordinate = package["coordinate"]
        supported = package["supported-targets"]
        target = next((t for t in TARGETS if supported is None or t in supported), None)
        if target is None:
            raise ValueError(f"no documentation target for {coordinate}: {supported}")
        if coordinate in libraries:
            raise ValueError(f"duplicate registry package: {coordinate}")
        libraries[coordinate] = {
            "version": package["version"],
            "target": target,
            "description": package["description"] or "",
            "categories": package["categories"],
            "keywords": package["keywords"],
        }
    if not libraries:
        raise ValueError("empty registry library list")
    return libraries


def snapshot(directory: Path, release: str) -> None:
    search = json.loads(
        subprocess.check_output(
            ["scoop", "pm", "search", "--registry", REGISTRY, "--refresh", "--json"]
        )
    )
    libraries = select_libraries(search)
    # Executable packages include code generators used by library builds. Their
    # versions also need to invalidate the cached docs, but have no library page.
    executables = {
        package["coordinate"]: package["version"]
        for package in search["packages"]
        if package["kind"] == "executable" and not package["yanked"]
    }
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "catalog.json").write_text(
        json.dumps(
            {"release": release, "libraries": libraries, "executables": executables},
            ensure_ascii=False,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    print(f"selected {len(libraries)} registry libraries for Scoop {release}")


def load_catalog(directory: Path, release: str) -> dict:
    catalog = json.loads((directory / "catalog.json").read_bytes())
    if catalog["release"] != release or not catalog["libraries"]:
        raise ValueError(f"missing or mismatched registry catalog for Scoop {release}")
    return catalog["libraries"]


def rewrite_readme_links(readme: Path, metadata: dict) -> None:
    """Point directory and out-of-package links back to the source repository."""
    documentation = metadata.get("documentation", "")
    repository = metadata.get("repository", "").rstrip("/")
    directory = readme.parent

    def replace(match: re.Match) -> str:
        label, url = match.groups()
        relative = unquote(url.split("#")[0].split("?")[0])
        if not relative or ":" in relative or relative.startswith("/"):
            return match[0]
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory):
            if not documentation.startswith("https://") or not documentation.endswith(
                "/README.md"
            ):
                return label
            base = documentation
        elif path.is_dir():
            # scoop doc tries to copy local links as regular files (E2201).
            if not repository.startswith("https://github.com/"):
                return label
            base = repository + "/tree/main/"
        else:
            return match[0]
        return f"[{label}]({urljoin(base, url)})"

    text = readme.read_text(encoding="utf-8")
    updated = re.sub(r"\[([^\]\n]+)\]\(([^)\s]+)\)", replace, text)
    if updated != text:
        readme.write_text(updated, encoding="utf-8")


def prepare_readmes(project: Path, target: str, cache: Path) -> None:
    # Resolve into a disposable cache. Never edit the user's installed packages.
    args = [".", "--target", target, "--package-cache-dir", str(cache)]
    # A new runner can need hundreds of requests. Reuse successful downloads
    # if a transfer failed partway through the dependency graph.
    resolve = ["scoop", "pm", "resolve", *args]
    try:
        subprocess.run(resolve, cwd=project, check=True)
    except subprocess.CalledProcessError:
        subprocess.run(resolve, cwd=project, check=True)
    metadata = json.loads(
        subprocess.check_output(
            ["scoop", "pm", "metadata", *args, "--offline", "--json"],
            cwd=project,
        )
    )
    for node in metadata["resolutions"][0]["nodes"]:
        cone = node["cone"]
        if cone["input"] != "source" or not cone["shared_source"]:
            continue
        config = cone["config"]
        root = Path(os.fsdecode(base64.b64decode(config["root"]["bytes"])))
        info = config["metadata"]
        readme = (root / info.get("readme", "README.md")).resolve()
        if readme.is_relative_to(cache) and readme.is_file():
            rewrite_readme_links(readme, info)


def document(directory: Path, libraries: dict, target: str) -> None:
    dependencies = [
        f"{json.dumps(name)} = {json.dumps('=' + lib['version'])}"
        for name, lib in libraries.items()
        if lib["target"] == target
    ]
    if not dependencies:
        return
    print(f"documenting {len(dependencies)} libraries for {target}", flush=True)
    # One dependency graph shares compilation and preserves cross-library links.
    # Keep locks, generated sources and the compiler cache outside the artifact.
    with tempfile.TemporaryDirectory() as work:
        project = Path(work).resolve()
        cache = project / "packages"
        group, name, version = ROOT_CONE.split(":")
        (project / "src").mkdir()
        (project / "src/lib.scoop").write_text(f"package {group}\n", encoding="utf-8")
        (project / "Cone.toml").write_text(
            f'schema = 1\n[cone]\ngroup = "{group}"\nname = "{name}"\n'
            f'version = "{version}"\nkind = "library"\n[dependencies]\n'
            + "\n".join(dependencies)
            + "\n",
            encoding="utf-8",
        )
        prepare_readmes(project, target, cache)
        subprocess.run(
            [
                "scoop",
                "doc",
                ".",
                "--target",
                target,
                "--package-cache",
                str(cache),
                "--locked",
                "--jobs",
                "1",
                "--output-dir",
                str((directory / target).resolve()),
            ],
            cwd=project,
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--snapshot", action="store_true", help="refresh catalog.json")
    parser.add_argument("--target", choices=TARGETS, action="append", default=[])
    args = parser.parse_args()
    if not args.snapshot and not args.target:
        parser.error("specify --snapshot or at least one --target")
    release = subprocess.check_output(["scoop", "--version"], text=True).split()[1]
    if args.snapshot:
        snapshot(args.directory, release)
    libraries = load_catalog(args.directory, release)
    for target in args.target:
        document(args.directory, libraries, target)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"error: {error}")
