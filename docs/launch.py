"""Serve the complete offline directory on loopback using the Python standard library."""
from __future__ import annotations

import argparse
import functools
import json
import os
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import urllib.request
import webbrowser


def _http_date(value):
    if not value:
        return None
    try:
        date = parsedate_to_datetime(value)
    except (TypeError, IndexError, OverflowError, ValueError):
        return None
    if date.tzinfo is None:  # obsolete HTTP dates have implicit UTC
        return date.replace(tzinfo=timezone.utc)
    return date if date.tzinfo is timezone.utc else None


class StaticHandler(SimpleHTTPRequestHandler):
    # Chromium requests the field, slices and script dependencies concurrently.
    protocol_version = "HTTP/1.1"

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def do_GET(self):
        match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", self.headers.get("Range", ""), re.I)
        if not match or not any(match.groups()):
            return super().do_GET()
        conditions = {name.lower() for name in self.headers if name.lower().startswith("if-")}
        if conditions - {"if-modified-since", "if-unmodified-since", "if-range"}:
            return super().do_GET()
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().do_GET()
        try:
            stream = open(path, "rb")
        except OSError:
            return self.send_error(404, "File not found")
        with stream:
            stat = os.fstat(stream.fileno())
            if conditions:
                modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).replace(microsecond=0)
                unmodified_since = _http_date(self.headers.get("If-Unmodified-Since"))
                modified_since = _http_date(self.headers.get("If-Modified-Since"))
                if unmodified_since is not None and modified > unmodified_since:
                    self.send_response(412)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if modified_since is not None and modified <= modified_since:
                    self.send_response(304)
                    self.end_headers()
                    return
                # File timestamps alone cannot guarantee a strong If-Range match.
                if "if-range" in conditions:
                    return super().do_GET()
            size = stat.st_size
            first, last = match.groups()
            start = int(first) if first else max(0, size - int(last))
            end = min(size - 1, int(last)) if first and last else size - 1
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            remaining = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(remaining))
            self.send_header("Last-Modified", self.date_time_string(stat.st_mtime))
            self.end_headers()
            stream.seek(start)
            while remaining:
                chunk = stream.read(min(remaining, 64 * 1024))
                if not chunk:
                    self.close_connection = True
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 64
    allow_reuse_address = False


def already_serving(port: int, version: str) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/release.json", timeout=.45) as response:
            info = json.load(response)
        return info.get("edition") == version
    except (ValueError, OSError, AttributeError):
        return False


def serve(root: Path, port: int = 8765, open_page: bool = False) -> None:
    if not (root / "data" / "manifest.json").is_file():
        raise SystemExit("C04 data/manifest.json missing. Start from the complete offline folder.")
    version = json.loads((root / "release.json").read_text(encoding="utf-8"))["edition"]
    handler = functools.partial(StaticHandler, directory=str(root))
    for candidate in range(port, min(port + 20, 65536)):
        url = f"http://127.0.0.1:{candidate}/"
        if already_serving(candidate, version):
            print(f"FlowScope is already running at {url}", flush=True)
            if open_page:
                webbrowser.open(url)
            return
        try:
            server = LocalServer(("127.0.0.1", candidate), handler)
        except OSError:
            if already_serving(candidate, version):
                print(f"FlowScope is already running at {url}", flush=True)
                if open_page:
                    webbrowser.open(url)
                return
            continue
        print(f"FlowScope 3D V2.0   {url}\nClose this window to stop the local server.", flush=True)
        if open_page:
            webbrowser.open(url)
        with server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    raise SystemExit("No available loopback port. Supply a different --port.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    serve(Path(__file__).resolve().parent, args.port, args.open)
