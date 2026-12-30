#!/usr/bin/env python3
"""Build the static scoop-lang.org site into dist/.

Pages live in src/pages as HTML fragments. The first line is a metadata
comment, for example:

    <!-- title: 语言导览; nav: tour; layout: docs -->

``layout: docs`` adds the generated table of contents; ``layout: reference``
also adds the reference chapter list from REFERENCE and previous/next links.
``redirect: TARGET`` turns the page into a redirect to TARGET (relative to
the page). Fragments may embed verified examples from examples/ with
``{{example NAME}}`` (adds the recorded NAME.out when present) or
``{{example NAME nooutput}}``; NAME is looked up in examples/ and then in
guides/examples/. Use ``{{output NAME}}`` for the recorded output on its own.
Project examples use NAME/Cone.toml and NAME/src/main.scoop.
``{{reference-sections}}`` indexes the headings in the reference chapters.
``{{root}}`` expands to the site root. ``{{release}}``, ``{{manifest}}``,
``{{host-count}}``, ``{{target-count}}``, ``{{host-rows}}`` and ``{{target-rows}}``
come from one toolchain release.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

if __package__:
    from .api_catalog import publish_registry
    from .registry_docs import DEFAULT_TARGET
else:
    from api_catalog import publish_registry
    from registry_docs import DEFAULT_TARGET

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
PAGES = SRC / "pages"
EXAMPLES = ROOT / "examples"
GUIDE_EXAMPLES = ROOT / "guides" / "examples"
ASSETS = ROOT / "assets"

META_RE = re.compile(r"^<!--(.*?)-->\s*", re.DOTALL)
EXAMPLE_RE = re.compile(r"\{\{example\s+([\w-]+)(\s+nooutput)?\s*\}\}")
OUTPUT_RE = re.compile(r"\{\{output\s+([\w-]+)\s*\}\}")
HEADING_RE = re.compile(r'<h[23] id="([\w-]+)">(.+?)</h[23]>')

NAV = [
    ("install", "docs/install.html", "快速开始"),
    ("guides", "guides/index.html", "用户指南"),
    ("tour", "docs/tour.html", "语言导览"),
    ("reference", "reference/index.html", "参考文档"),
    ("libraries", "reference/stdlib.html", "常用库"),
    ("api", "api/index.html", "库 API 文档"),
]

LATEST_URL = "https://release.scoop-lang.org/latest.toml"
API_TARGET = DEFAULT_TARGET

# Book chapters corresponding to the former /guides/ui*.html URLs.
BOOK_CHAPTERS = {
    "ui": "",
    "ui-layout": "part02-layout/ch05-containers.html",
    "ui-state": "part03-state/ch08-state.html",
    "ui-forms": "part04-input/ch13-forms.html",
    "ui-focus-scroll": "part04-input/ch14-focus-keyboard.html",
    "ui-interaction": "part04-input/ch15-pointer-gestures.html",
    "ui-overlays": "part05-structure/ch18-overlays.html",
    "ui-data": "part05-structure/ch20-data-display.html",
    "ui-themes": "part06-appearance/ch21-themes.html",
    "ui-custom": "part07-custom/ch23-element.html",
    "ui-desktop": "part08-desktop/ch27-application.html",
    "ui-testing": "part09-quality/ch30-testing.html",
    "ui-project": "part10-project/ch34-payments.html",
}

# Reference chapters in reading order, grouped for the sidebar.
REFERENCE = [
    (
        "类型与取值",
        [
            ("reference/lexical.html", "词法结构"),
            ("reference/types.html", "类型系统"),
            ("reference/values.html", "struct、enum 与 tuple"),
            ("reference/option.html", "Option 与空安全"),
        ],
    ),
    (
        "分支与运算",
        [
            ("reference/expressions.html", "表达式与控制流"),
            ("reference/patterns.html", "when 与模式匹配"),
            ("reference/operators.html", "运算符与相等"),
        ],
    ),
    (
        "函数与对象",
        [
            ("reference/functions.html", "函数与闭包"),
            ("reference/effects.html", "静态效应与任务绑定"),
            ("reference/classes.html", "类、接口与对象"),
            ("reference/generics.html", "泛型"),
        ],
    ),
    (
        "运行与资源",
        [
            ("reference/core.html", "核心库 scoop.core"),
            ("reference/exceptions.html", "异常与资源"),
            ("reference/concurrency.html", "协程与并发"),
            ("reference/ffi.html", "原生互操作"),
        ],
    ),
    (
        "项目与编译",
        [
            ("reference/modules.html", "Cone、package 与 import"),
            ("reference/annotations.html", "注解与编译期能力"),
            ("reference/testing.html", "测试库 scoop.test"),
        ],
    ),
]
REFERENCE_PAGES = [page for _, pages in REFERENCE for page in pages]


def release_file(url: str):
    if not url.startswith(urljoin(LATEST_URL, "/")):
        raise ValueError(f"unexpected distribution URL: {url}")
    request = Request(url, headers={"User-Agent": "scoop-lang.org/1.0"})
    try:
        return urlopen(request, timeout=30)
    except OSError as error:
        if isinstance(error, HTTPError):
            error.close()
        raise OSError(f"cannot fetch {url}: {error}") from error


def fetch_toml(url: str) -> dict:
    with release_file(url) as response:
        return tomllib.load(response)


def latest_release() -> tuple[str, str]:
    index = fetch_toml(LATEST_URL)
    release = index.get("release")
    path = index.get("manifest")
    if (
        type(index.get("schema")) is not int
        or index["schema"] != 1
        or not isinstance(release, str)
        or not re.fullmatch(
            r"\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?", release, re.ASCII
        )
        or not isinstance(path, str)
        or not path.endswith(".toml")
    ):
        raise ValueError(f"invalid toolchain index at {LATEST_URL}")
    return release, urljoin(LATEST_URL, path)


def release_manifest(release: str, url: str) -> dict:
    manifest = fetch_toml(url)
    if (
        manifest.get("schema") != 3
        or manifest.get("release") != release
        or not all(
            isinstance(manifest.get(k), dict) and manifest[k]
            for k in ("hosts", "targets")
        )
        or not all(
            isinstance(host, dict) and host.get("default-target") in manifest["targets"]
            for host in manifest["hosts"].values()
        )
    ):
        raise ValueError(f"invalid manifest for Scoop {release} at {url}")
    return manifest


def render_release(release: str, url: str, manifest: dict) -> dict[str, str]:
    """Use the manifest for availability and local notes for display order and prose."""
    with (SRC / "platforms.toml").open("rb") as source:
        notes = tomllib.load(source)
    hosts = manifest["hosts"]
    targets = manifest["targets"]
    host_rows = []
    for triple in notes["hosts"] | hosts:
        if triple not in hosts:
            continue
        host = hosts[triple]
        label, setup = notes["hosts"].get(triple, (triple, "—"))
        requirements = host.get("requirements", {})
        minimum = requirements.get("minimum_os")
        if "minimum_libc" in requirements:
            minimum = f'glibc {requirements["minimum_libc"]}'
        baseline = f"<br>最低版本 {html.escape(minimum)}" if minimum else ""
        host_rows.append(
            f"  <tr><td>{html.escape(label)}{baseline}</td>"
            f'<td><code>{html.escape(host["default-target"])}</code></td>'
            f"<td>{html.escape(setup)}</td></tr>"
        )

    target_rows = []
    for triple in notes["targets"] | targets:
        if triple not in targets:
            continue
        *conditions, description = notes["targets"].get(triple, ["—"])
        keys = " / ".join(f"<code>{html.escape(key)}</code>" for key in conditions)
        target_rows.append(
            f"  <tr><td><code>{html.escape(triple)}</code></td>"
            f'<td>{keys or "—"}</td><td>{html.escape(description)}</td></tr>'
        )
    return {
        "release": html.escape(release),
        "manifest": html.escape(url),
        "host-count": str(len(hosts)),
        "target-count": str(len(targets)),
        "host-rows": "\n".join(host_rows),
        "target-rows": "\n".join(target_rows),
    }


def download_api_docs(manifest: dict, url: str, destination: Path) -> None:
    """Publish the docs from the same target package scoopup installs."""
    triple = API_TARGET
    if triple not in manifest["targets"]:
        triple = next(iter(manifest["hosts"].values()))["default-target"]
    target = manifest["targets"][triple]["target"]
    archive = manifest["archives"][target]
    archive_url = urljoin(url, archive["path"])
    prefix = f"docs/{triple}/"
    with tempfile.TemporaryFile() as data:
        with release_file(archive_url) as response:
            shutil.copyfileobj(response, data)
        if data.tell() != archive["size"]:
            raise ValueError(f"size mismatch for {archive_url}")
        data.seek(0)
        if hashlib.file_digest(data, "sha256").hexdigest() != archive["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {archive_url}")
        data.seek(0)
        with tarfile.open(fileobj=data, mode="r|xz") as package:
            for member in package:
                name = member.name.removeprefix("./")
                if not member.isfile() or not name.startswith(prefix):
                    continue
                path = Path(name.removeprefix(prefix))
                if path.anchor or ".." in path.parts or path.name == ".scoop-doc.json":
                    continue
                output = destination / path
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.extractfile(member) as src, output.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    if not (destination / "index.html").is_file():
        raise ValueError(f"missing {prefix}index.html in {archive_url}")


def parse_meta(text: str) -> tuple[dict[str, str], str]:
    match = META_RE.match(text)
    if not match:
        raise ValueError("page is missing its metadata comment")
    meta = {}
    for item in match.group(1).split(";"):
        if item.strip():
            key, _, value = item.partition(":")
            meta[key.strip()] = value.strip()
    return meta, text[match.end() :]


def render_output(output: Path) -> str:
    return f'<div class="output">{html.escape(output.read_text(encoding="utf-8").rstrip())}</div>'


def render_example(match: re.Match[str]) -> str:
    name = match.group(1)
    project = EXAMPLES / name
    manifest = project / "Cone.toml"
    setup = ""
    if manifest.is_file():
        source = project / "src/main.scoop"
        setup = (
            '<details class="example-setup"><summary>Cone.toml · 查看项目依赖</summary>'
            f'<pre><code class="language-toml">{html.escape(manifest.read_text(encoding="utf-8").rstrip())}</code></pre>'
            '</details>'
        )
        label = "src/main.scoop"
        output = EXAMPLES / f"{name}.out"
    else:
        source = EXAMPLES / f"{name}.scoop"
        if not source.is_file():
            source = GUIDE_EXAMPLES / source.name
        label = source.name
        output = source.with_suffix(".out")
    code = html.escape(source.read_text(encoding="utf-8").rstrip())
    with_output = output.is_file() and not match.group(2)
    block = (
        f'<div class="codeblock{" has-output" if with_output else ""}">'
        f'<div class="filename">{label}</div>'
        f'<pre><code class="language-scoop">{code}</code></pre></div>'
    )
    if with_output:
        block += render_output(output)
    return setup + block


def render_nav(active: str, root: str) -> str:
    links = []
    for key, href, label in NAV:
        cls = ' class="active"' if key == active else ""
        links.append(f'<a href="{root}{href}"{cls}>{label}</a>')
    return "\n        ".join(links)


def reference_sections() -> str:
    """Build local search links from the same headings used by the chapter TOCs."""
    links = []
    for page, chapter in REFERENCE_PAGES:
        path = PAGES / page
        for anchor, heading in HEADING_RE.findall(path.read_text(encoding="utf-8")):
            title = html.unescape(re.sub(r"<[^>]+>", "", heading))
            links.append(
                f'<a href="{path.name}#{anchor}">{html.escape(chapter)} · {html.escape(title)}</a>'
            )
    return "\n".join(links)


def render_reference(rel: str, root: str, body: str) -> str:
    groups = [f'<a class="rule-index" href="{root}reference/index.html">查找语言规则</a>']
    for title, pages in REFERENCE:
        items = []
        for href, label in pages:
            cls = ' class="active" aria-current="page"' if href == rel else ""
            items.append(f'<li><a href="{root}{href}"{cls}>{html.escape(label)}</a></li>')
        groups.append(f"<h4>{title}</h4>\n<ul>\n" + "\n".join(items) + "\n</ul>")
    index = [href for href, _ in REFERENCE_PAGES].index(rel)
    pager = []
    if index > 0:
        href, label = REFERENCE_PAGES[index - 1]
        pager.append(
            f'<a class="prev" href="{root}{href}"><small>上一章</small>{html.escape(label)}</a>'
        )
    if index + 1 < len(REFERENCE_PAGES):
        href, label = REFERENCE_PAGES[index + 1]
        pager.append(
            f'<a class="next" href="{root}{href}"><small>下一章</small>{html.escape(label)}</a>'
        )
    return (
        '<div class="docs reference">\n<aside>\n'
        + "\n".join(groups)
        + '\n<h4>本页内容</h4><ul class="toc"></ul>\n</aside>\n'
        f'<article>\n{body}\n<nav class="pager">{"".join(pager)}</nav>\n</article>\n</div>'
    )


def build_page(
    page: Path, layout: str, out_dir: Path, release_fields: dict[str, str]
) -> None:
    rel = page.relative_to(PAGES)
    meta, body = parse_meta(page.read_text(encoding="utf-8"))
    depth = len(rel.parts) - 1
    root = "../" * depth
    if "redirect" in meta:
        target = html.escape(meta["redirect"])
        body = (
            f'<meta http-equiv="refresh" content="0; url={target}">\n'
            f'<div class="docs"><article><p>本页已移至 <a href="{target}">{target}</a>。</p></article></div>'
        )
    body = EXAMPLE_RE.sub(render_example, body)
    body = OUTPUT_RE.sub(lambda m: render_output(EXAMPLES / f"{m.group(1)}.out"), body)
    if "{{reference-sections}}" in body:
        body = body.replace("{{reference-sections}}", reference_sections())
    if meta.get("layout") == "docs":
        body = (
            '<div class="docs">\n<aside><h4>本页内容</h4><ul class="toc"></ul></aside>\n'
            f"<article>\n{body}\n</article>\n</div>"
        )
    elif meta.get("layout") == "reference":
        body = render_reference(rel.as_posix(), root, body)
    title = meta["title"]
    full_title = "Scoop 编程语言" if title == "Scoop" else f"{title} · Scoop 编程语言"
    text = (
        layout.replace("{{title}}", html.escape(full_title))
        .replace("{{description}}", html.escape(meta.get("description", "")))
        .replace("{{nav}}", render_nav(meta.get("nav", ""), root))
        .replace("{{content}}", body)
        .replace("{{root}}", root)
    )
    for key, value in release_fields.items():
        text = text.replace("{{" + key + "}}", value)
    target = out_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--print-release", action="store_true", help="only print the latest version"
    )
    api = parser.add_mutually_exclusive_group()
    api.add_argument(
        "--api-docs",
        type=Path,
        help="use local scoop doc output instead of downloading the release's target package",
    )
    api.add_argument("--no-api", action="store_true", help="skip the API docs")
    parser.add_argument(
        "--registry-docs", type=Path,
        help="merge the registry snapshot and target sites from tools/registry_docs.py",
    )
    args = parser.parse_args()
    if args.no_api and args.registry_docs:
        parser.error("--registry-docs requires API docs")

    release, manifest_url = latest_release()
    if args.print_release:
        print(release)
        return 0

    bundle = shutil.which("bundle")
    if bundle is None:
        print(
            "error: Bundler is required; see README.md for Jekyll setup",
            file=sys.stderr,
        )
        return 1
    result = subprocess.run([bundle, "check"], cwd=ROOT, check=False)
    if result.returncode != 0:
        print("error: run `bundle install` before building the site", file=sys.stderr)
        return result.returncode

    manifest = release_manifest(release, manifest_url)
    release_fields = render_release(release, manifest_url, manifest)
    print(f"building for Scoop {release} from {manifest_url}")
    out_dir: Path = args.out
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    layout = (SRC / "layout.html").read_text(encoding="utf-8")
    api_pages = PAGES / "api"
    for page in sorted(PAGES.rglob("*.html")):
        if page.parent != api_pages:
            build_page(page, layout, out_dir, release_fields)
    shutil.copytree(ASSETS, out_dir / "assets")
    shutil.copy2(ROOT / "install.sh", out_dir / "install.sh")
    shutil.copy2(ROOT / "install.ps1", out_dir / "install.ps1")
    shutil.copytree(
        EXAMPLES, out_dir / "examples",
        ignore=shutil.ignore_patterns("*.out", "target", "Cone.lock"),
    )
    for cone in EXAMPLES.glob("*/Cone.toml"):
        project = cone.parent
        # Preserve source downloads bookmarked before these examples became projects.
        shutil.copy2(project / "src/main.scoop", out_dir / "examples" / f"{project.name}.scoop")

    result = subprocess.run(
        [
            bundle,
            "exec",
            "jekyll",
            "build",
            "--destination",
            str((out_dir / "guides").resolve()),
        ],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        return result.returncode

    for slug, chapter in BOOK_CHAPTERS.items():
        url = f"https://book.scoop-lang.org/ui/{chapter}"
        (out_dir / "guides" / f"{slug}.html").write_text(
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}">'
            f'<title>Scoop 图书</title><a href="{url}">阅读《Scoop UI 编程指南》</a></html>\n',
            encoding="utf-8",
        )

    if args.api_docs:
        shutil.copytree(
            args.api_docs, out_dir / "api", ignore=shutil.ignore_patterns(".scoop-doc.json")
        )
    elif not args.no_api:
        download_api_docs(manifest, manifest_url, out_dir / "api")
    if args.registry_docs:
        catalog = publish_registry(args.registry_docs, out_dir / "api", release)
        for page in api_pages.glob("*.html"):
            build_page(page, layout, out_dir, release_fields | catalog)

    (out_dir / "release.txt").write_text(release + "\n", encoding="utf-8")
    print(f"built site into {out_dir}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, HTTPException, ValueError, KeyError, tarfile.TarError) as error:
        sys.exit(f"error: {error}")
