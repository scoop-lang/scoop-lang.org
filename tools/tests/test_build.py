"""Exercise the static site against a local toolchain distribution server."""

import hashlib
import io
import subprocess
import sys
import tarfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from support import server, temporary

from tools import build


class ReleaseBuildTests(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self)
        self.site = self.root / "dist"
        self.index = self.root / "latest.toml"
        self.url, self.requests = server(self, self.root)
        self.enterContext(patch.object(build, "LATEST_URL", self.url + "/latest.toml"))

    def publish(self, version):
        self.index.write_text(
            f'"schema" = 1\n"release" = "{version}"\n"manifest" = "versions/{version}.toml"\n'
        )
        archive = self.root / "target.tar.xz"
        with tarfile.open(archive, "w:xz") as package:
            for name in (
                "index.html",
                "assets/search.js",
                ".scoop-doc.json",
                "../outside",
            ):
                entry = tarfile.TarInfo(f"./docs/{build.API_TARGET}/{name}")
                entry.size = len(version)
                package.addfile(entry, io.BytesIO(version.encode()))
        manifest = self.root / "versions" / f"{version}.toml"
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_text(
            f'''schema = 3
release = "{version}"
version = "{version}"

[hosts.test]
default-target = "{build.API_TARGET}"
targets = ["{build.API_TARGET}", "other"]

[hosts.test.requirements]
minimum_os = "11.2.3"

[targets."{build.API_TARGET}"]
target = "docs-package"

[targets.other]
target = "another-package"

[archives.docs-package]
path = "../target.tar.xz"
size = {archive.stat().st_size}
sha256 = "{hashlib.sha256(archive.read_bytes()).hexdigest()}"
'''
        )
        return manifest, archive

    def run_build(self, *options):
        def bundle(command, **kwargs):
            if "jekyll" in command:
                Path(command[-1]).mkdir()
            return subprocess.CompletedProcess(command, 0)

        with (
            patch.object(sys, "argv", ["build.py", "--out", str(self.site), *options]),
            patch.object(build.shutil, "which", return_value="bundle"),
            patch.object(build.subprocess, "run", side_effect=bundle),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(build.main(), 0)
        return output.getvalue()

    def test_new_release_updates_pages_and_api_together(self):
        for version in ("1.2.3-rc.2", "1.2.3"):
            self.publish(version)
            self.requests.clear()
            self.run_build()
            self.assertEqual(
                self.requests,
                [
                    ("GET", "/latest.toml"),
                    ("GET", f"/versions/{version}.toml"),
                    ("GET", "/target.tar.xz"),
                ],
            )
            self.assertEqual((self.site / "release.txt").read_text().strip(), version)
            home = (self.site / "index.html").read_text(encoding="utf-8")
            self.assertIn(f"releases/tag/v{version}", home)
            self.assertIn(f"Scoop {version} · 发行说明", home)
            self.assertIn("2 个目标包", home)
            install = (self.site / "docs/install.html").read_text(encoding="utf-8")
            self.assertIn(f"{self.url}/versions/{version}.toml", install)
            self.assertIn(f"scoopup default {version}", install)
            self.assertIn(f'version = "{version}"', install)
            self.assertIn("1 种宿主工具链", install)
            self.assertIn("<td>test<br>最低版本 11.2.3</td>", install)
            modules = (self.site / "reference/modules.html").read_text(encoding="utf-8")
            targets = modules.split('id="targets">')[1].split("</table>")[0]
            self.assertEqual(targets.count("<tr><td>"), 2)
            self.assertIn(f"<td><code>{build.API_TARGET}</code></td>", targets)
            self.assertIn("<td><code>other</code></td>", targets)
            reference = (self.site / "reference/index.html").read_text(encoding="utf-8")
            self.assertIn(f"tree/v{version}/docs/specs", reference)
            for name in ("index.html", "assets/search.js"):
                self.assertEqual((self.site / "api" / name).read_text(), version)
            self.assertFalse((self.site / "api/.scoop-doc.json").exists())
            self.assertFalse((self.site / "outside").exists())

    def test_version_check_and_preview_skip_archive(self):
        self.publish("2.0.0")
        self.assertEqual(self.run_build("--print-release"), "2.0.0\n")
        self.assertEqual(self.requests, [("GET", "/latest.toml")])
        self.run_build("--no-api")
        self.assertFalse((self.site / "api").exists())
        docs = self.root / "local-api"
        docs.mkdir()
        (docs / "index.html").write_text("local documentation")
        self.run_build("--api-docs", str(docs))
        self.assertEqual(
            (self.site / "api/index.html").read_text(), "local documentation"
        )
        self.assertNotIn(("GET", "/target.tar.xz"), self.requests)

    def test_use_host_default_if_preferred_docs_target_is_unavailable(self):
        self.publish("2.0.0")
        with patch.object(build, "API_TARGET", "missing-target"):
            self.run_build()
        self.assertEqual((self.site / "api/index.html").read_text(), "2.0.0")

    def test_registry_and_toolchain_must_have_the_same_release(self):
        self.publish("2.0.0")
        (self.root / "catalog.json").write_text('{"release": "1.0.0", "libraries": {}}')
        with self.assertRaisesRegex(ValueError, "mismatched registry catalog"):
            self.run_build("--registry-docs", str(self.root))
        self.assertFalse((self.site / "release.txt").exists())

    def test_missing_invalid_or_mismatched_release_stops_before_render(self):
        with self.assertRaises(OSError):
            self.run_build("--no-api")
        for content in (
            "invalid",
            'schema = 1\nrelease = "1.0.0"',
            'schema = 2\nrelease = "1.0.0"\nmanifest = "a.toml"',
        ):
            self.index.write_text(content)
            with self.assertRaises(ValueError):
                self.run_build("--no-api")
        manifest, _ = self.publish("1.0.0")
        manifest.write_text(manifest.read_text().replace("1.0.0", "2.0.0"))
        with self.assertRaisesRegex(ValueError, "invalid manifest"):
            self.run_build("--no-api")
        self.assertFalse(self.site.exists())

    def test_incomplete_or_corrupt_api_archive_fails_build(self):
        _, archive = self.publish("2.0.0")
        content = archive.read_bytes()
        archive.write_bytes(content[:-1])
        with self.assertRaisesRegex(ValueError, "size mismatch"):
            self.run_build()
        archive.write_bytes(b"!" + content[1:])
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.run_build()
        self.assertFalse((self.site / "api").exists())
        self.assertFalse((self.site / "release.txt").exists())
