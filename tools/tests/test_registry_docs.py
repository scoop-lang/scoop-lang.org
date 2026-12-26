"""Exercise the release pipeline without a network connection or Scoop installation."""

import base64
import io
import json
import os
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from support import temporary

from tools import api_catalog, build, registry_docs

MAC = "aarch64-apple-darwin"
LINUX = build.API_TARGET


def package(name, targets=None):
    return {
        "coordinate": name,
        "kind": "library",
        "version": "1.2.3",
        "yanked": False,
        "supported-targets": targets,
        "description": '使用 <file> & "name"',
        "categories": ["base", "database"],
        "keywords": ["sql", 'a"b'],
    }


def search(*packages):
    return {
        "schema": 1,
        "registry": registry_docs.REGISTRY,
        "index": {"stale": False},
        "packages": packages,
    }


class RegistryTests(unittest.TestCase):
    def test_one_exact_version_per_library_and_target(self):
        data = search(
            package("app:json"),
            package("app:db", [LINUX, MAC]),
            package("app:os", [MAC]),
            package("app:cli") | {"kind": "executable"},
            package("app:old") | {"yanked": True},
        )
        root = temporary(self)
        with (
            patch("subprocess.check_output", return_value=json.dumps(data)) as run,
            redirect_stdout(io.StringIO()),
        ):
            registry_docs.snapshot(root, "1.0.0")
        self.assertIn("--refresh", run.call_args.args[0])
        self.assertIn(registry_docs.REGISTRY, run.call_args.args[0])
        snapshot = json.loads((root / "catalog.json").read_bytes())
        self.assertEqual(snapshot["executables"], {"app:cli": "1.2.3"})
        libs = registry_docs.load_catalog(root, "1.0.0")
        self.assertEqual(set(libs), {"app:json", "app:db", "app:os"})
        self.assertEqual(libs["app:os"]["target"], MAC)

        def doc(command, cwd, check):
            self.assertTrue(check)
            self.assertEqual(command[:5], ["scoop", "doc", ".", "--target", LINUX])
            self.assertIn("--locked", command)
            self.assertEqual(
                Path(command[command.index("--package-cache") + 1]), cwd / "packages"
            )
            self.assertEqual(Path(command[-1]), (root / LINUX).resolve())
            manifest = tomllib.loads((cwd / "Cone.toml").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["dependencies"], {"app:json": "=1.2.3", "app:db": "=1.2.3"}
            )
            self.assertTrue((cwd / "src/lib.scoop").is_file())

        with (
            patch.object(registry_docs, "prepare_readmes") as prepare,
            patch("subprocess.run", side_effect=doc) as run,
            redirect_stdout(io.StringIO()),
        ):
            registry_docs.document(root, libs, LINUX)
            registry_docs.document(root, libs, "aarch64-apple-ios")
        run.assert_called_once()
        prepare.assert_called_once()
        self.assertFalse(run.call_args.kwargs["cwd"].exists())
        with self.assertRaisesRegex(ValueError, "mismatched"):
            registry_docs.load_catalog(root, "1.0.1")

    def test_readme_links_are_repaired_only_in_the_temporary_cache(self):
        project = temporary(self).resolve()
        cache = project / "packages"
        source = cache / "app"
        user = project / "other-cache"
        text = (
            "[examples](examples/demo) [guide](../../docs/guide.md#run) "
            "[file](LICENSE) [index](#index) [web](https://example.org)"
        )
        nodes = []
        for root in [source, user]:
            (root / "examples/demo").mkdir(parents=True)
            (root / "LICENSE").touch()
            (root / "README.md").write_text(text, encoding="utf-8")
            config = {
                "root": {"bytes": base64.b64encode(os.fsencode(root)).decode()},
                "metadata": {
                    "repository": "https://github.com/example/app",
                    "documentation": "https://github.com/example/lib/blob/main/src/app/README.md",
                },
            }
            nodes.append(
                {"cone": {"input": "source", "shared_source": True, "config": config}}
            )
        metadata = json.dumps({"resolutions": [{"nodes": nodes}]})
        with (
            patch("subprocess.run") as resolve,
            patch("subprocess.check_output", return_value=metadata),
        ):
            registry_docs.prepare_readmes(project, LINUX, cache)
        self.assertIn(str(cache), resolve.call_args.args[0])
        result = (source / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/example/app/tree/main/examples/demo", result)
        self.assertIn(
            "https://github.com/example/lib/blob/main/docs/guide.md#run", result
        )
        self.assertIn(
            "[file](LICENSE) [index](#index) [web](https://example.org)", result
        )
        self.assertEqual((user / "README.md").read_text(encoding="utf-8"), text)

    def test_reject_empty_stale_or_incomplete_snapshot(self):
        lib = package("app:json")
        for snapshot in (
            search(),
            search(lib) | {"schema": 2},
            search(lib) | {"index": {"stale": True}},
            search(lib, lib),
            search(package("app:os", ["unknown"])),
        ):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                registry_docs.select_libraries(snapshot)


def write_site(root, target, entries):
    """Mirror the bits of the compiler's layout that the website combines."""
    (root / "api").mkdir(parents=True)
    (root / "assets").mkdir()
    cones = []
    symbols = []
    for key, coordinate in entries.items():
        doc = root / "c" / key
        (doc / "item").mkdir(parents=True)
        text = (
            '<a href="#content">Skip</a><header><a href="..&#x2f;..&#x2f;index.html">Home</a>'
            '<form action="../../search.html"></form></header>'
            f"<h2>Cones</h2><ul><li>{registry_docs.ROOT_CONE}</li></ul>"
            f"<h2>Packages</h2><ul><li>{target}</li></ul>"
        )
        (doc / "index.html").write_text(text, encoding="utf-8")
        (doc / "item/id.html").write_text(text, encoding="utf-8")
        file = f"api/{key}.json"
        (root / file).write_text(json.dumps({"coordinate": coordinate}))
        cones.append({"key": key, "coordinate": coordinate, "file": file})
        symbols.append({"name": coordinate, "url": f"c/{key}/item/id.html#symbol"})
    (root / "api/index.json").write_text(
        json.dumps({"schema": 1, "target": target, "cones": cones})
    )
    (root / "assets/index.js").write_text(
        api_catalog.SEARCH_PREFIX + json.dumps(symbols) + ";\n"
    )


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self)
        self.api = self.root / "dist/api"
        self.registry = self.root / "registry"
        self.base = "a" * 64
        self.os = "b" * 64
        self.entry = "c" * 64
        write_site(
            self.api,
            LINUX,
            {"0" * 64: "scoop:scoop.core:0.1.0", "1" * 64: "scoop:scoop.test:0.1.0"},
        )
        shared = {self.entry: registry_docs.ROOT_CONE, self.base: "app:db:1.2.3"}
        write_site(self.registry / LINUX, LINUX, shared)
        write_site(self.registry / MAC, MAC, shared | {self.os: "app:os:1.2.3"})
        data = search(package("app:db"), package("app:os", [MAC]))
        with (
            patch("subprocess.check_output", return_value=json.dumps(data)),
            redirect_stdout(io.StringIO()),
        ):
            registry_docs.snapshot(self.registry, "1.0.0")

    def test_catalog_links_search_and_target_specific_declarations(self):
        with redirect_stdout(io.StringIO()):
            fields = api_catalog.publish_registry(self.registry, self.api, "1.0.0")
        self.assertEqual(fields["api-count"], "4")
        layout = (build.SRC / "layout.html").read_text(encoding="utf-8")
        for template in (build.PAGES / "api").glob("*.html"):
            build.build_page(
                template, layout, self.api.parent, {"release": "1.0.0", **fields}
            )
        page = (self.api / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="active">库 API 文档', page)
        self.assertIn("scoop.core", page)
        self.assertIn("scoop.test", page)
        self.assertIn(f'href="c/{self.base}/index.html"', page)
        self.assertIn(f'href="{MAC}/c/{self.os}/index.html"', page)
        self.assertIn("&lt;file&gt; &amp; &quot;name&quot;", page)
        self.assertIn("a&quot;b", page)
        self.assertNotIn(registry_docs.ROOT_CONE, page)
        self.assertNotIn("{{", page)
        self.assertNotIn('src="assets/index.js"', page)
        search = (self.api / "search.html").read_text(encoding="utf-8")
        self.assertIn('src="assets/index.js"', search)
        self.assertIn('href="index.html#database"', search)
        self.assertNotIn("{{", search)
        entries = api_catalog.search_entries(self.api)
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[-1]["url"], f"{MAC}/c/{self.os}/item/id.html#symbol")
        for entry in entries:
            self.assertTrue((self.api / entry["url"].split("#")[0]).is_file())
        for site, target, count in [(self.api, LINUX, 3), (self.api / MAC, MAC, 2)]:
            index = api_catalog.read_index(site)
            self.assertEqual(index["target"], target)
            self.assertEqual(len(index["cones"]), count)
            self.assertFalse((site / "c" / self.entry).exists())
            text = (site / "c" / self.base / "index.html").read_text(encoding="utf-8")
            self.assertIn(f"<li>{target}</li>", text)
            self.assertNotIn(registry_docs.ROOT_CONE, text)
        mac = (self.api / MAC / "c" / self.os / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('href="../../../index.html"', mac)
        self.assertIn('action="../../../search.html"', mac)
        self.assertIn('href="#content"', mac)
        core = self.api / "c" / ("0" * 64) / "index.html"
        self.assertIn("全部库", core.read_text(encoding="utf-8"))

    def test_readme_examples_are_served_as_text(self):
        doc = self.registry / LINUX / "c" / self.base
        (doc / "resources").mkdir()
        (doc / "resources/example.html").write_text("<h1>example</h1>")
        (doc / "resources/chart.png").write_bytes(b"png")
        with (doc / "index.html").open("a", encoding="utf-8") as page:
            page.write(
                '<a href="resources/example.html">example</a><img src="resources/chart.png">'
            )
        with redirect_stdout(io.StringIO()):
            api_catalog.publish_registry(self.registry, self.api, "1.0.0")
        result = self.api / "c" / self.base
        self.assertFalse((result / "resources/example.html").exists())
        self.assertEqual(
            (result / "resources/example.html.txt").read_text(), "<h1>example</h1>"
        )
        self.assertIn(
            'href="resources/example.html.txt"',
            (result / "index.html").read_text(encoding="utf-8"),
        )
        self.assertEqual((result / "resources/chart.png").read_bytes(), b"png")

    def test_incomplete_search_stops_publication(self):
        (self.registry / MAC / "assets/index.js").write_text(
            api_catalog.SEARCH_PREFIX + "[];"
        )
        with self.assertRaisesRegex(ValueError, "incomplete search"):
            api_catalog.publish_registry(self.registry, self.api, "1.0.0")

    def test_missing_cone_or_wrong_version_stops_publication(self):
        index = self.registry / LINUX / "api/index.json"
        index.write_text(index.read_text().replace("app:db:1.2.3", "app:db:1.2.2"))
        with self.assertRaisesRegex(ValueError, "app:db:1.2.3"):
            api_catalog.publish_registry(self.registry, self.api, "1.0.0")

    def test_invalid_index_path_is_rejected(self):
        index = self.registry / LINUX / "api/index.json"
        index.write_text(index.read_text().replace(self.base, "../outside"))
        with self.assertRaisesRegex(ValueError, "incomplete documentation"):
            api_catalog.publish_registry(self.registry, self.api, "1.0.0")
