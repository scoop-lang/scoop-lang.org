"""Test Linux-only publication and independent platform additions."""

import copy
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from support import temporary
from tools import api_publication as publication


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self)
        self.catalog = {
            "release": "0.2.0-alpha.2",
            "libraries": {
                target: {"version": "0.2.0", "target": target}
                for group in publication.PLATFORMS.values()
                for target in group
            },
            "executables": {"app:generator": "1.0.0"},
        }
        self.enterContext(redirect_stdout(io.StringIO()))
        self.live = self.publish("linux", 10)

    def publish(self, platform, run_id):
        source = self.root / str(run_id)
        source.mkdir()
        if platform == "linux":
            (source / "catalog.json").write_text(json.dumps(self.catalog))
            (source / "base.txt").write_text(f"{run_id}-1\n")
        else:
            publication.snapshot(source)
        for target in publication.PLATFORMS[platform]:
            (source / target).mkdir()
        return publication.assemble(source, platform, run_id)

    def download(self, run_id, name, directory):
        platform = name.removeprefix("registry-")
        self.assertEqual(run_id, self.live["sources"][platform])
        for target in publication.PLATFORMS[platform]:
            (directory / target).mkdir()
        (directory / "base.txt").write_text(self.live["base"])
        (directory / "catalog.json").write_text(json.dumps(self.catalog))

    def check_targets(self, run_id, *platforms):
        directory = self.root / str(run_id)
        selected = json.loads((directory / "catalog.json").read_bytes())
        expected = {t for p in platforms for t in publication.PLATFORMS[p]}
        self.assertEqual(set(selected["libraries"]), expected)
        self.assertEqual({d.name for d in directory.iterdir() if d.is_dir()}, expected)
        self.assertEqual(self.live["catalog"], self.catalog)

    def test_publish_and_replace_only_one_platform_then_reset_on_linux(self):
        self.check_targets(10, "linux")
        with (
            patch.object(
                publication, "published", side_effect=lambda: copy.deepcopy(self.live)
            ),
            patch.object(publication, "download", side_effect=self.download),
        ):
            self.live = self.publish("windows", 11)
            self.check_targets(11, "linux", "windows")
            self.live = self.publish("macos", 12)
            self.check_targets(12, "linux", "macos", "windows")
            self.live = self.publish("windows", 13)
            self.check_targets(13, "linux", "macos", "windows")
            self.assertEqual(
                self.live["sources"], {"linux": 10, "macos": 12, "windows": 13}
            )
        self.live = self.publish("linux", 14)
        self.check_targets(14, "linux")

    def test_linux_replaced_while_compiling_same_version(self):
        new = self.publish("linux", 20)
        with (
            patch.object(publication, "published", side_effect=[self.live, new]),
            self.assertRaisesRegex(ValueError, "Linux documentation builds"),
        ):
            self.publish("windows", 21)

    def test_refuse_changed_toolchain_library_or_generator(self):
        for run_id, key in enumerate(("release", "libraries", "executables"), 30):
            other = copy.deepcopy(self.live)
            other["catalog"][key] = "changed"
            with (
                self.subTest(key=key),
                patch.object(publication, "published", side_effect=[self.live, other]),
                self.assertRaisesRegex(ValueError, "registry catalogs"),
            ):
                self.publish("macos", run_id)

    def test_refuse_mismatched_previously_published_artifact(self):
        def stale_source(run_id, name, directory):
            self.download(run_id, name, directory)
            (directory / "base.txt").write_text("9-1")

        with (
            patch.object(publication, "published", return_value=self.live),
            patch.object(publication, "download", side_effect=stale_source),
            self.assertRaisesRegex(ValueError, "Linux documentation builds"),
        ):
            self.publish("windows", 40)

    def test_reject_expired_or_unrelated_website(self):
        run = {"head_repository_id": 1, "repository_id": 1, "head_sha": "old"}
        for artifacts in (
            [],
            [{"expired": True}],
            [{"expired": False, "workflow_run": run}],
        ):
            with (
                self.subTest(artifacts=artifacts),
                patch.dict(os.environ, GITHUB_REPOSITORY="org/site", GITHUB_SHA="new"),
                patch(
                    "subprocess.check_output",
                    return_value=json.dumps({"artifacts": artifacts}),
                ),
                self.assertRaisesRegex(ValueError, "Release website"),
            ):
                publication.published()
