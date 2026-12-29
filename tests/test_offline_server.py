import functools
import http.client
from pathlib import Path
import tempfile
import threading
import unittest

from docs.launch import LocalServer, StaticHandler


class OfflineServerTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = directory.name
        self.movie = bytes(range(256)) * 512
        Path(root, "wake.mp4").write_bytes(self.movie)
        Path(root, "empty.mp4").touch()
        handler = functools.partial(StaticHandler, directory=root)
        server = LocalServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, args=(0.02,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.client = http.client.HTTPConnection(*server.server_address, timeout=2)
        self.addCleanup(self.client.close)

    def test_seeks_on_one_connection(self):
        for value, start, end in [
            ("0-1", 0, 1), ("101-70000", 101, 70000), ("131070-999999", 131070, 131071),
            ("500-", 500, 131071), ("-4", 131068, 131071), ("-999999", 0, 131071),
        ]:
            with self.subTest(value=value):
                self.client.request("GET", "/wake.mp4?v=1", headers={"Range": "bytes=" + value})
                response = self.client.getresponse()
                self.assertEqual(response.status, 206)
                self.assertEqual(response.getheader("Content-Range"), f"bytes {start}-{end}/131072")
                self.assertEqual(response.read(), self.movie[start:end+1])

    def test_out_of_bounds_and_empty_file(self):
        for path, value, size in [("wake.mp4", "131072-", 131072), ("empty.mp4", "0-", 0),
                                  ("wake.mp4", "-0", 131072), ("wake.mp4", "10-5", 131072)]:
            self.client.request("GET", "/" + path, headers={"Range": "bytes=" + value})
            response = self.client.getresponse()
            self.assertEqual(response.status, 416)
            self.assertEqual(response.getheader("Content-Range"), f"bytes */{size}")
            self.assertEqual(response.read(), b"")

    def test_date_conditions_before_seeking_on_one_connection(self):
        self.client.request("HEAD", "/wake.mp4")
        head = self.client.getresponse()
        modified = head.getheader("Last-Modified")
        self.assertIsNotNone(modified)
        self.assertEqual(head.read(), b"")
        connection = self.client.sock
        stale = "Sat, 01 Jan 2000 00:00:00 GMT"
        for conditions, status in [
            ({"If-Modified-Since": stale}, 206),
            ({"If-Modified-Since": modified}, 304),
            ({"If-Unmodified-Since": stale}, 412),
            ({"If-Unmodified-Since": modified}, 206),
            ({"If-Unmodified-Since": stale, "If-Modified-Since": modified}, 412),
            ({"If-Unmodified-Since": stale, "If-Range": '"stale"'}, 412),
            ({"If-Modified-Since": "invalid"}, 206),
        ]:
            with self.subTest(conditions=conditions):
                headers = {"Range": "bytes=1-2", **conditions}
                self.client.request("GET", "/wake.mp4", headers=headers)
                response = self.client.getresponse()
                body = response.read()
                self.assertEqual(response.status, status)
                self.assertEqual(response.getheader("Content-Range"),
                                 "bytes 1-2/131072" if status == 206 else None)
                self.assertEqual(body, self.movie[1:3] if status == 206 else b"")
                if status != 304:
                    self.assertEqual(response.getheader("Content-Length"), str(len(body)))
                self.assertIs(self.client.sock, connection)
        self.client.request("GET", "/wake.mp4")
        self.assertEqual(self.client.getresponse().read(), self.movie)
        self.assertIs(self.client.sock, connection)

    def test_full_response_and_head(self):
        for headers in [{}, {"Range": "bytes=0-1,4-5"}, {"Range": "bytes=-"},
                        {"Range": "bytes=10-", "If-Range": '"stale"'}]:
            self.client.request("GET", "/wake.mp4", headers=headers)
            response = self.client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), self.movie)
        self.client.request("HEAD", "/wake.mp4")
        response = self.client.getresponse()
        self.assertEqual(response.getheader("Accept-Ranges"), "bytes")
        self.assertEqual(response.getheader("Content-Length"), str(len(self.movie)))
        self.assertEqual(response.read(), b"")
