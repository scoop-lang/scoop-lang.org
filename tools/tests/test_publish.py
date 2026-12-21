"""Verify explicit component mapping and immutable publication with a local R2 boundary."""

import importlib.util
import os
import subprocess
import sys
import tomllib
import unittest

from support import ROOT, server, temporary

spec = importlib.util.spec_from_file_location(
    "publish", ROOT / "tools/publish_release_index.py"
)
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self)
        self.document = {
            "schema": 2,
            "release": "1.2.3",
            "version": "1.2.3",
            "revision": "revision-one",
            "sources": "sources",
            "tools": "tools",
            "vendor-llvm": "vendor-llvm",
            "hosts": {},
            "targets": {},
            "archives": {},
        }
        # Filenames intentionally do not encode the host or component relationships.
        components = [
            "sources",
            "tools",
            "vendor-llvm",
            "base-sources",
            "graphics-sources",
            "ohos-base",
            "ohos-gui",
            "ohos-native",
        ]
        ohos = "aarch64-unknown-linux-ohos"
        self.document["targets"][ohos] = {
            "base": "ohos-base",
            "gui": "ohos-gui",
            "native": "ohos-native",
            "vendor-base": ["base-sources"],
            "vendor-gui": ["graphics-sources"],
        }
        for index, host in enumerate(publish.PLATFORMS):
            target, binary, base = f"target-{index}", f"bin-{index}", f"base-{index}"
            self.document["hosts"][host] = {
                "default-target": target,
                "targets": [target, ohos],
                "bin": binary,
            }
            self.document["targets"][target] = {
                "base": base,
                "vendor-base": ["base-sources"],
            }
            components.extend((binary, base))
        for index, component in enumerate(components):
            self.document["archives"][component] = {
                "path": f"archive-{index}.tar.xz",
                "size": 10,
                "sha256": "a" * 64,
            }
        self.source = self.root / "manifest.toml"
        self.source.write_text(publish.toml_text(self.document))
        self.output = self.root / "output"

    def run_publisher(self, *args, env=None):
        return subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools/publish_release_index.py"),
                str(self.source),
                "--release-dir",
                "2026-11-11",
                "--output-dir",
                str(self.output),
                *args,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_dry_run_maps_relationships_without_credentials(self):
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("SCOOP_RELEASE_R2_")
        }
        result = self.run_publisher("--dry-run", "--latest", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = tomllib.loads((self.output / "versions/1.2.3.toml").read_text())
        for component, platform in (
            ("sources", "shared"),
            ("tools", "shared"),
            ("base-sources", "shared"),
            ("graphics-sources", "shared"),
            ("vendor-llvm", "shared"),
            ("ohos-base", "macos"),
            ("ohos-native", "macos"),
            ("bin-1", "linux"),
            ("base-2", "windows"),
        ):
            self.assertIn(
                f"/2026-11-11/{platform}/", manifest["archives"][component]["path"]
            )
        self.assertEqual(
            tomllib.loads((self.output / "latest.toml").read_text())["manifest"],
            "versions/1.2.3.toml",
        )
        del self.document["archives"]["sources"]
        with self.assertRaises(ValueError):
            publish.rewrite(self.document, "2026-11-11", "https://example.org")

    def test_one_windows_host_and_three_target_archives(self):
        host = "x86_64-pc-windows-gnullvm"
        triples = [
            "x86_64-pc-windows-msvc-ucrt",
            "x86_64-w64-windows-llvm-mingw-msvcrt",
            "x86_64-w64-windows-llvm-mingw-ucrt",
        ]
        ids = [
            "toolchain-" + host,
            "tooling",
            *("target-" + triple for triple in triples),
        ]
        manifest = {
            "schema": 3,
            "version": "1",
            "release": "1",
            "tooling": "tooling",
            "hosts": {
                host: {
                    "toolchain": ids[0],
                    "default-target": triples[0],
                    "targets": triples,
                }
            },
            "targets": {triple: {"target": "target-" + triple} for triple in triples},
            "archives": {
                key: {"path": key + ".tar.xz", "size": 1, "sha256": "0" * 64}
                for key in ids
            },
        }
        result = publish.rewrite(manifest, "candidate", "https://release.example")
        for key in ids:
            platform = (
                "targets"
                if key.startswith("target-")
                else "shared"
                if key == "tooling"
                else "windows"
            )
            self.assertEqual(
                result["archives"][key]["path"],
                f"https://release.example/candidate/{platform}/{key}.tar.xz",
            )

        # Recent schema 3 releases distribute editor tooling separately.
        del manifest["tooling"], manifest["archives"]["tooling"]
        result = publish.rewrite(manifest, "candidate", "https://release.example")
        self.assertEqual(set(result["archives"]), set(ids) - {"tooling"})

    def test_target_urls_are_independent_of_consumer_host(self):
        mac = "aarch64-apple-darwin"
        windows = "x86_64-pc-windows-gnullvm"
        mingw = "x86_64-w64-windows-llvm-mingw-ucrt"
        ohos = "aarch64-unknown-linux-ohos"
        targets = [mac, mingw, ohos]
        document = {
            "schema": 3,
            "version": "1",
            "release": "1",
            "tooling": "tools",
            "hosts": {
                mac: {"default-target": mac, "targets": targets, "toolchain": "mac"},
                windows: {
                    "default-target": mingw,
                    "targets": [mingw, mac, ohos],
                    "toolchain": "win",
                },
            },
            "targets": {t: {"target": t} for t in targets},
            "archives": {
                c: {"path": c + ".tar.xz", "size": 10, "sha256": "a" * 64}
                for c in [*targets, "tools", "mac", "win"]
            },
        }
        urls = publish.rewrite(document, "1", "https://example.org")["archives"]
        for c in targets:
            self.assertEqual(
                urls[c]["path"], f"https://example.org/1/targets/{c}.tar.xz"
            )
        self.assertIn("/macos/", urls["mac"]["path"])
        self.assertIn("/windows/", urls["win"]["path"])
        self.assertIn("/shared/", urls["tools"]["path"])
        document["hosts"][mac]["targets"] = [mac, ohos]
        document["hosts"][windows]["targets"] = [mingw, ohos]
        legacy = publish.rewrite(document, "1", "https://example.org")["archives"]
        self.assertIn("/macos/", legacy[ohos]["path"])
        self.assertIn("/windows/", legacy[mingw]["path"])

    def test_fixed_manifest_is_immutable_and_latest_is_explicit(self):
        remote = self.root / "r2"
        remote.mkdir()
        url, requests = server(self, remote, writable=True)
        env = {
            **os.environ,
            "SCOOP_RELEASE_R2_ENDPOINT": url,
            "SCOOP_RELEASE_R2_KEY_ID": "test-key",
            "SCOOP_RELEASE_R2_SECRET": "test-secret",
        }
        result = self.run_publisher(env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((remote / "scoop-releases/latest.toml").exists())
        result = self.run_publisher("--latest", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Reused versions/1.2.3.toml", result.stdout)
        previous = (remote / "scoop-releases/latest.toml").read_bytes()
        self.document["revision"] = "different-build"
        self.source.write_text(publish.toml_text(self.document))
        result = self.run_publisher("--latest", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("another build", result.stderr)
        self.assertEqual((remote / "scoop-releases/latest.toml").read_bytes(), previous)
        self.assertFalse(any("list-type" in path for _, path in requests))


if __name__ == "__main__":
    unittest.main()
