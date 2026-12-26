"""Publish scoop doc sites with one library directory and one symbol search."""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

if __package__:
    from .registry_docs import ROOT_CONE, TARGETS, load_catalog
else:
    from registry_docs import ROOT_CONE, TARGETS, load_catalog

# Prefer the specific category over "base". Unknown categories remain visible.
SECTIONS = {
    "toolchain": ("工具链自带", ()),
    "base": (
        "基础库与系统接口",
        ("platform", "concurrency", "io", "math", "standard-library"),
    ),
    "data": ("数据格式与压缩", ("serialization", "compression", "templates")),
    "network": ("网络与通信", ("network", "cryptography", "ai")),
    "database": ("数据库", ("database",)),
    "terminal": (
        "终端与开发工具",
        ("terminal", "command-line", "logging", "tools", "javascript"),
    ),
    "text": ("文本与文档", ("text",)),
    "graphics": ("图形与多媒体", ("graphics", "multimedia")),
    "ui": ("界面与桌面", ("ui",)),
    "tests": ("测试辅助", ("tests",)),
    "other": ("其他库", ()),
}
BUILTINS = {
    "scoop:scoop.core": "基本类型、集合、协程与异常处理。每个项目都会自动引入。",
    "scoop:scoop.test": "编写单元测试，检查返回值和预期异常。",
}
SEARCH_PREFIX = "globalThis.SCOOP_DOC_SEARCH="
CONE_LIST = re.compile(r"<h2>Cones</h2>\s*<ul>.*?</ul>", re.DOTALL)
README_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def render_catalog(libraries: dict) -> dict[str, str]:
    groups = {key: [] for key in SECTIONS}
    for name, lib in sorted(libraries.items()):
        categories = lib["categories"]
        category = next((c for c in categories if c != "base"), "base")
        section = next(
            (key for key, (_, tags) in SECTIONS.items() if category in tags),
            "base" if "base" in categories else "other",
        )
        if name in BUILTINS:
            section = "toolchain"
        target = TARGETS[lib["target"]]
        version = lib["version"]
        terms = " ".join([f"{name}:{version}", target, *categories, *lib["keywords"]])
        label = name.removeprefix("scoop:")
        groups[section].append(
            f'<div data-terms="{html.escape(terms)}">'
            f'<dt><a href="{lib["href"]}"><code>{html.escape(label)}</code></a>'
            f"<small>{html.escape(version)} · {target}</small></dt>"
            f"<dd>{html.escape(lib['description'])}</dd></div>"
        )
    sections = []
    links = []
    for key, rows in groups.items():
        if rows:
            links.append(f'<li><a href="index.html#{key}">{SECTIONS[key][0]}</a></li>')
            sections.append(
                f'<section class="rule-group"><h2 id="{key}">{SECTIONS[key][0]}</h2>'
                '<dl class="rules">' + "\n".join(rows) + "</dl></section>"
            )
    return {
        "api-count": str(len(libraries)),
        "api-sections": "\n".join(links),
        "api-catalog": "\n".join(sections),
    }


def read_index(site: Path) -> dict:
    index = json.loads((site / "api/index.json").read_bytes())
    if index["schema"] != 1 or index["target"] not in TARGETS:
        raise ValueError(f"unsupported scoop doc index: {site}")
    for cone in index["cones"]:
        key = cone["key"]
        if (
            not re.fullmatch("[0-9a-f]{64}", key)
            or cone["file"] != f"api/{key}.json"
            or not (site / "c" / key / "index.html").is_file()
            or not (site / cone["file"]).is_file()
        ):
            raise ValueError(
                f"incomplete documentation for {cone['coordinate']} in {site}"
            )
    return index


def search_entries(site: Path) -> list[dict]:
    # Read the compiler's JSON payload as data, never evaluate generated JS.
    script = (site / "assets/index.js").read_text(encoding="utf-8").strip()
    if not script.startswith(SEARCH_PREFIX):
        raise ValueError(f"unexpected scoop doc search format: {site}")
    return json.loads(script.removeprefix(SEARCH_PREFIX).removesuffix(";"))


def publish_cone(
    site: Path, destination: Path, cone: dict, target: str, nested: bool
) -> None:
    """Keep target-local links. Replace the repeated full sidebar with the current Cone."""
    key = cone["key"]
    source = site / "c" / key
    output = destination / "c" / key
    renamed = {}
    if site != destination:
        (destination / "api").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(site / cone["file"], destination / cone["file"])
        for resource in (source / "resources").glob("*"):
            # A README can link arbitrary package files. Serve examples as plain text.
            relative = resource.relative_to(source).as_posix()
            if resource.suffix.lower() not in README_IMAGES | {".txt"}:
                renamed[relative] = relative + ".txt"
            page = output / renamed.get(relative, relative)
            page.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resource, page)
    for path in source.rglob("*.html"):
        rel = path.relative_to(source)
        if rel.parts[0] == "resources":
            continue
        page = output / rel
        page.parent.mkdir(parents=True, exist_ok=True)
        text = path.read_text(encoding="utf-8")
        root = "../" * (len(rel.parts) + 1 + nested)
        current = "../" * (len(rel.parts) - 1) + "index.html"
        header, end, body = text.partition("</header>")
        if nested:
            # The shared stylesheet, logo, directory and search live one level up.
            header = re.sub(r'(href|src|action)="(?=\.\.)', r'\1="../', header)
        sidebar = (
            f'<h2>{TARGETS[target]}</h2><ul><li><a href="{root}index.html">全部库</a></li>'
            f'<li><a href="{current}" aria-current="true">{html.escape(cone["coordinate"])}</a></li></ul>'
        )
        body, count = CONE_LIST.subn(sidebar, body, count=1)
        if not end or not count:
            raise ValueError(f"unexpected scoop doc layout: {path}")
        if rel == Path("index.html"):
            for original, replacement in renamed.items():
                body = body.replace(original, replacement)
        page.write_text(header + end + body, encoding="utf-8")


def publish_registry(directory: Path, api: Path, release: str) -> dict[str, str]:
    libraries = load_catalog(directory, release)
    main = read_index(api)
    search = search_entries(api)
    for cone in main["cones"]:
        publish_cone(api, api, cone, main["target"], False)
        name, version = cone["coordinate"].rsplit(":", 1)
        libraries[name] = {
            "target": main["target"],
            "version": version,
            "categories": [],
            "description": BUILTINS.get(name, ""),
            "keywords": [],
            "href": f"c/{cone['key']}/index.html",
        }
    for target in TARGETS:
        wanted = {
            f"{name}:{lib['version']}": lib
            for name, lib in libraries.items()
            if lib["target"] == target and "href" not in lib
        }
        if not wanted:
            continue
        site = directory / target
        index = read_index(site)
        if index["target"] != target:
            raise ValueError(f"expected {target} documentation in {site}")
        # Other targets can include different declarations for the same dependency.
        # Preserve their own dependency graphs, but index each requested library once.
        nested = target != main["target"]
        prefix = f"{target}/" if nested else ""
        destination = api / prefix
        published = [] if nested else main["cones"]
        selected = set()
        for cone in index["cones"]:
            coordinate = cone["coordinate"]
            if coordinate == ROOT_CONE:
                continue
            publish_cone(site, destination, cone, target, nested)
            published.append(cone)
            if coordinate in wanted:
                key = cone["key"]
                selected.add(key)
                wanted.pop(coordinate)["href"] = f"{prefix}c/{key}/index.html"
        if wanted:
            raise ValueError(f"missing {target} documentation: {', '.join(wanted)}")
        (destination / "api/index.json").write_text(
            json.dumps({**index, "cones": published}), encoding="utf-8"
        )
        indexed = set()
        for entry in search_entries(site):
            parts = entry["url"].split("/")
            if len(parts) >= 3 and parts[0] == "c" and parts[1] in selected:
                indexed.add(parts[1])
                search.append({**entry, "url": prefix + entry["url"]})
        if indexed != selected:
            raise ValueError(f"incomplete search index for {target}")
    (api / "assets/index.js").write_text(
        SEARCH_PREFIX
        + json.dumps(search, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    print(f"published {len(libraries)} libraries and {len(search)} search entries")
    return render_catalog(libraries)
