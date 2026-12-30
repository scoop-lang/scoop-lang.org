#!/usr/bin/env python3
"""Assemble one Pages deployment from a Linux release and its manual additions."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PLATFORMS = {
    "linux": ("x86_64-unknown-linux-gnu",),
    "macos": ("aarch64-apple-darwin", "aarch64-apple-ios"),
    "windows": ("x86_64-w64-windows-llvm-mingw-ucrt",),
}


def download(run_id: int, name: str, destination: Path) -> None:
    subprocess.run(
        [
            "gh",
            "run",
            "download",
            str(run_id),
            "--repo",
            os.environ["GITHUB_REPOSITORY"],
            "--name",
            name,
            "--dir",
            str(destination),
        ],
        check=True,
    )


def published() -> dict:
    """Only the deploy job writes this small artifact, after Pages succeeds."""
    repo = os.environ["GITHUB_REPOSITORY"]
    payload = subprocess.check_output(
        ["gh", "api", f"repos/{repo}/actions/artifacts?name=published-api&per_page=1"]
    )
    artifacts = json.loads(payload)["artifacts"]
    if not artifacts or artifacts[0]["expired"]:
        raise ValueError("no current API publication; run Release website first")
    run = artifacts[0]["workflow_run"]
    if (
        run["head_repository_id"] != run["repository_id"]
        or run["head_sha"] != os.environ["GITHUB_SHA"]
    ):
        raise ValueError(
            "the live website is from a different commit; run Release website first"
        )
    with tempfile.TemporaryDirectory() as tmp:
        download(run["id"], "published-api", Path(tmp))
        return json.loads((Path(tmp) / "publication.json").read_bytes())


def snapshot(directory: Path) -> None:
    """Compile against the published catalog, never a new registry search."""
    state = published()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "catalog.json").write_text(
        json.dumps(state["catalog"]), encoding="utf-8"
    )
    (directory / "base.txt").write_text(state["base"], encoding="utf-8")
    print(state["catalog"]["release"])


def check_source(directory: Path, state: dict) -> None:
    if (directory / "base.txt").read_text().strip() != state["base"]:
        raise ValueError("different Linux documentation builds")
    if json.loads((directory / "catalog.json").read_bytes()) != state["catalog"]:
        raise ValueError("different toolchains or registry catalogs")


def assemble(directory: Path, platform: str, run_id: int) -> dict:
    if platform == "linux":
        # A new Linux release starts with Linux alone, even on the same commit.
        state = {
            "base": (directory / "base.txt").read_text().strip(),
            "catalog": json.loads((directory / "catalog.json").read_bytes()),
            "sources": {},
        }
    else:
        # Another platform or a new Linux release may have landed during compilation.
        state = published()
        check_source(directory, state)
        for other, source_run in state["sources"].items():
            if other == platform:
                continue
            with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
                source = Path(tmp)
                download(source_run, f"registry-{other}", source)
                check_source(source, state)
                for target in PLATFORMS[other]:
                    if (source / target).is_dir():
                        (source / target).rename(directory / target)

    catalog = state["catalog"]
    state["sources"][platform] = run_id
    targets = {t for name in state["sources"] for t in PLATFORMS[name]}
    libraries = {
        k: v for k, v in catalog["libraries"].items() if v["target"] in targets
    }
    # Retain the full snapshot for later manual runs. The existing catalog builder
    # still checks every selected library, target, dependency and search entry.
    (directory / "catalog.json").write_text(
        json.dumps({**catalog, "libraries": libraries}), encoding="utf-8"
    )
    print(
        f"Publishing {catalog['release']} from {state['base']}: {', '.join(state['sources'])}"
    )
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["snapshot", *PLATFORMS])
    args = parser.parse_args()
    directory = Path("tmp/registry")
    if args.command == "snapshot":
        snapshot(directory)
        return
    state = assemble(
        directory,
        args.command,
        int(os.environ["GITHUB_RUN_ID"]),
    )
    Path("tmp/publication.json").write_text(json.dumps(state), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"error: {error}")
