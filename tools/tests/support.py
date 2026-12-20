"""Local HTTP fixtures for bootstrap and publication tests."""

import hashlib
import http.server
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def temporary(test):
    (ROOT / "tmp").mkdir(exist_ok=True)
    directory = tempfile.TemporaryDirectory(prefix="bootstrap-", dir=ROOT / "tmp")
    test.addCleanup(directory.cleanup)
    return Path(directory.name)


def installer_index(site, host, binary, version="1.7.3"):
    """Mirror the schema 1 output of scoopup's installer_manifest.py."""
    directory = site / "mirror/installers"
    suffix = ".exe" if host.endswith("-windows-gnullvm") else ""
    path = f"{version}/scoopup-{host}{suffix}"
    legacy = f"{version}/scoop-install-{host}{suffix}"
    target = directory / path
    target.parent.mkdir(parents=True, exist_ok=True)
    data = binary.read_bytes()
    target.write_bytes(data)
    index = directory / "latest.toml"
    index.write_text(
        f'schema = 1\nversion = "{version}"\n\n'
        f'[installers."{host}"]\npath = "{legacy}"\nscoopup_path = "{path}"\n'
        f'size = {len(data)}\nsha256 = "{hashlib.sha256(data).hexdigest()}"\n\n'
        '[installers."other-host"]\npath = "other"\nsize = 1\nsha256 = "other"\n',
        encoding="utf-8",
    )
    return index, target


def invalid_installers(site, host, source):
    """Serve one failure at a time, with the expected message and request count."""
    index, binary = installer_index(site, host, source)
    valid = index.read_text()
    original = binary.read_bytes()
    for error, content in (
        ("invalid installers/latest.toml", valid.replace("schema = 1", "schema = 2")),
        ("missing installer", valid.replace(host, "unavailable")),
        (
            "invalid installers/latest.toml",
            valid.replace('scoopup_path = "1.', 'scoopup_path = "../1.'),
        ),
        ("invalid installers/latest.toml", valid.replace("sha256 =", "other =")),
    ):
        index.write_text(content)
        yield error, 1
    index.write_text(valid)
    binary.write_bytes(original + b"!")
    yield "size mismatch", 2
    binary.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    yield "sha-256 mismatch", 2
    installer_index(site, host, source, version="1.7.4")
    yield "version mismatch", 2


def server(test, root, writable=False):
    requests = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=root, **kwargs)

        def do_GET(self):
            requests.append(("GET", self.path))
            super().do_GET()

        def do_PUT(self):
            if not writable:
                self.send_error(405)
                return
            requests.append(("PUT", self.path))
            path = Path(self.translate_path(self.path))
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.headers.get("If-None-Match") == "*" and path.exists():
                self.send_error(412)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    instance = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    test.addCleanup(instance.server_close)
    test.addCleanup(instance.shutdown)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{instance.server_port}", requests
