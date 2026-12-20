"""Check the shell bootstrap with real curl, isolated homes and a native CLI boundary."""

import os
import subprocess
import unittest

from support import ROOT, installer_index, invalid_installers, server, temporary


@unittest.skipIf(os.name == "nt", "POSIX shell bootstrap")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self)
        self.user = self.root / "user with spaces"
        self.user.mkdir()
        self.site = self.root / "site"
        self.site.mkdir()
        manager = self.site / "manager"
        manager.write_text("""#!/bin/sh
set -eu
if [ "$1" = "--version" ]; then echo "scoopup 1.7.3"; exit 0; fi
mkdir -p "$SCOOP_HOME"
printf '%s\\n' "$@" > "$SCOOP_HOME/arguments"
[ "${TEST_INSTALL_FAIL:-0}" = 0 ] || exit 23
mkdir -p "$SCOOP_HOME/bin"
if [ ! -f "$SCOOP_HOME/bin/scoopup" ]; then
    cp "$0" "$SCOOP_HOME/bin/scoopup"
    ln -s scoopup "$SCOOP_HOME/bin/scoop"
fi
""")
        self.url, self.requests = server(self, self.site)
        self.env = {
            **os.environ,
            "HOME": str(self.user),
            "SHELL": "/bin/bash",
            "SCOOP_INSTALL_URL": self.url + "/manager",
            "TMPDIR": str(self.root),
        }
        for name in (
            "SCOOP_HOME",
            "SCOOP_DIST_SERVER",
            "SCOOP_NO_MODIFY_PATH",
            "TEST_INSTALL_FAIL",
            "ZDOTDIR",
            "XDG_CONFIG_HOME",
        ):
            self.env.pop(name, None)

    def install(self, *args, status=0):
        result = subprocess.run(
            ["sh", str(ROOT / "install.sh"), *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def test_default_bootstrap_and_idempotent_path(self):
        result = self.install()
        self.assertIn("scoopup update", result.stdout)
        self.install()
        home = self.user / ".scoop"
        self.assertTrue((home / "bin/scoopup").is_file())
        self.assertFalse((home / "bin/scoop-install").exists())
        self.assertEqual(
            (home / "arguments").read_text().splitlines(), ["toolchain", "install"]
        )
        self.assertEqual(self.requests, [("GET", "/manager")] * 2)
        for name in (".bashrc", ".profile"):
            self.assertEqual(
                (self.user / name).read_text().count("# Scoop programming language"), 1
            )
        self.assertEqual(list((home / "tmp").iterdir()), [])

    def test_installer_index_selects_native_host_independently_of_toolchain(self):
        del self.env["SCOOP_INSTALL_URL"]
        self.env["SCOOP_DIST_SERVER"] = self.url + "/mirror/"
        mock = self.root / "commands"
        mock.mkdir()
        uname = mock / "uname"
        self.env["PATH"] = str(mock) + os.pathsep + self.env["PATH"]
        for system, machine, host in (
            ("Darwin", "arm64", "aarch64-apple-darwin"),
            ("Linux", "amd64", "x86_64-unknown-linux-gnu"),
            ("Linux", "aarch64", "aarch64-unknown-linux-gnu"),
        ):
            with self.subTest(host=host):
                uname.write_text(
                    f'#!/bin/sh\ncase "$1" in -s) echo {system};; -m) echo {machine};; esac\n'
                )
                uname.chmod(0o755)
                _, binary = installer_index(self.site, host, self.site / "manager")
                self.requests.clear()
                self.install("2.0.0", "--target", "cross-target")
                self.assertEqual(
                    self.requests,
                    [
                        ("GET", "/mirror/installers/latest.toml"),
                        ("GET", "/" + binary.relative_to(self.site).as_posix()),
                    ],
                )
                self.assertEqual(
                    (self.user / ".scoop/arguments").read_text().splitlines(),
                    ["toolchain", "install", "2.0.0", "--target", "cross-target"],
                )

    def test_index_and_download_errors_preserve_existing_install(self):
        self.install()
        home = self.user / ".scoop"
        manager = home / "bin/scoopup"
        previous = manager.read_bytes()
        (home / "arguments").unlink()
        del self.env["SCOOP_INSTALL_URL"]
        self.env["SCOOP_DIST_SERVER"] = self.url + "/unused"
        host = (
            "aarch64-apple-darwin"
            if os.uname().sysname == "Darwin"
            else os.uname().machine + "-unknown-linux-gnu"
        )
        for error, requests in invalid_installers(
            self.site, host, self.site / "manager"
        ):
            with self.subTest(error=error):
                self.requests.clear()
                result = self.install("--dist-server", self.url + "/mirror", status=1)
                self.assertIn(error, result.stderr.lower())
                self.assertEqual(len(self.requests), requests)
                self.assertEqual(manager.read_bytes(), previous)
                self.assertFalse((home / "arguments").exists())
                self.assertEqual(list((home / "tmp").iterdir()), [])

    def test_upgrade_replaces_manager_without_registering_a_scoop_subcommand(self):
        self.install()
        home = self.user / ".scoop"
        manager = home / "bin/scoopup"
        previous = manager.read_bytes()
        download = self.site / "manager"
        download.write_bytes(previous + b"# newer installer\n")

        self.env["TEST_INSTALL_FAIL"] = "1"
        self.install(status=23)
        self.assertEqual(manager.read_bytes(), previous)
        del self.env["TEST_INSTALL_FAIL"]

        self.install()
        self.assertEqual(manager.read_bytes(), download.read_bytes())
        self.assertFalse((home / "commands/scoop-install").is_symlink())
        self.assertFalse((home / "commands/scoopup").is_symlink())
        self.assertTrue((home / "bin/scoop").samefile(manager))

    def test_existing_shared_install_command_is_preserved(self):
        command = self.user / ".scoop/commands/scoop-install"
        command.parent.mkdir(parents=True)
        command.write_text("user command")
        self.install()
        self.assertEqual(command.read_text(), "user command")

    def test_arguments_and_custom_home_path_quoting(self):
        home = self.root / "it's a 中文 home"
        args = [
            "1.2.3",
            "--home",
            str(home),
            "--target",
            "target-one,target-two",
            "--component",
            "gui,vendor",
            "--skip-docs",
        ]
        self.install(*args)
        self.assertEqual(
            (home / "arguments").read_text().splitlines(),
            ["toolchain", "install", *args],
        )
        result = subprocess.run(
            ["sh", "-c", '. "$HOME/.profile"; . "$HOME/.profile"; command -v scoop'],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(home / "bin/scoop"))
        self.assertFalse((self.user / ".scoop").exists())

    def test_shell_locations_and_skip_path(self):
        self.env.update(SHELL="/bin/zsh", ZDOTDIR=str(self.root / "zsh"))
        self.install()
        self.assertTrue((self.root / "zsh/.zshrc").is_file())
        self.env.update(SHELL="/bin/fish", XDG_CONFIG_HOME=str(self.root / "config"))
        self.install()
        self.assertIn(
            "fish_add_path", (self.root / "config/fish/config.fish").read_text()
        )
        self.env.update(SHELL="/bin/sh", SCOOP_NO_MODIFY_PATH="1")
        self.install()
        self.assertFalse((self.user / ".profile").exists())

    def test_failure_preserves_exit_status_without_path_update(self):
        self.env["TEST_INSTALL_FAIL"] = "1"
        result = self.install("--target", "target-one", status=23)
        self.assertNotIn("Scoop is installed", result.stdout)
        self.assertFalse((self.user / ".bashrc").exists())
        self.assertEqual(list((self.user / ".scoop/tmp").iterdir()), [])

    def test_host_detection_and_help(self):
        mock = self.root / "commands"
        mock.mkdir()
        uname = mock / "uname"
        uname.write_text(
            '#!/bin/sh\ncase "$1" in -s) echo Darwin;; -m) echo x86_64;; esac\n'
        )
        uname.chmod(0o755)
        sysctl = mock / "sysctl"
        sysctl.write_text("#!/bin/sh\necho 1\n")
        sysctl.chmod(0o755)
        self.env["PATH"] = str(mock) + os.pathsep + self.env["PATH"]
        self.assertIn("aarch64-apple-darwin", self.install().stdout)
        self.requests.clear()
        self.assertIn("--target", self.install("--help").stdout)
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
