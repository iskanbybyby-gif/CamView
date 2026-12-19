import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from camview.server import load_config, make_server, parse_range, safe_join


class RangeTest(unittest.TestCase):
    def test_ranges(self):
        self.assertIsNone(parse_range(None, 100))
        self.assertEqual(parse_range("bytes=0-9", 100), (0, 9))
        self.assertEqual(parse_range("bytes=90-", 100), (90, 99))
        self.assertEqual(parse_range("bytes=-10", 100), (90, 99))
        self.assertEqual(parse_range("bytes=50-500", 100), (50, 99))
        with self.assertRaises(ValueError):
            parse_range("bytes=100-", 100)


class PathTest(unittest.TestCase):
    def test_no_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "rec"
            root.mkdir()
            (root / "a.mp4").write_bytes(b"x")
            (Path(d) / "secret.txt").write_text("no")
            self.assertIsNotNone(safe_join(root, "a.mp4"))
            self.assertIsNone(safe_join(root, "../secret.txt"))
            self.assertIsNone(safe_join(root, str(Path(d) / "secret.txt")))


class ConfigTest(unittest.TestCase):
    def test_rejects_non_http(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            p.write_text(json.dumps({"cameras": [{"name": "x", "url": "rtsp://cam/1"}]}))
            with self.assertRaises(ValueError):
                load_config(p)


class FakeCamera(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b"\xff\xd8fake-jpeg\xff\xd9"
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ServerTest(unittest.TestCase):
    def test_end_to_end(self):
        cam = ThreadingHTTPServer(("127.0.0.1", 0), FakeCamera)
        threading.Thread(target=cam.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as d:
            rec = Path(d) / "rec"
            rec.mkdir()
            (rec / "clip.mp4").write_bytes(bytes(range(256)) * 4)
            cfg = Path(d) / "config.json"
            cfg.write_text(json.dumps({
                "cameras": [{"name": "Door", "url": f"http://user:pa%40ss@127.0.0.1:{cam.server_port}/snap.jpg"}],
                "recordings_dir": "rec",
            }))
            srv = make_server(load_config(cfg), port=0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_port}"
            try:
                cams = json.load(urllib.request.urlopen(base + "/api/cameras"))
                self.assertEqual(cams, [{"id": 0, "name": "Door", "refresh": 0.0}])   # no url / password leaked
                self.assertIn(b"fake-jpeg", urllib.request.urlopen(base + "/cam/0").read())
                recs = json.load(urllib.request.urlopen(base + "/api/recordings"))
                self.assertEqual(recs[0]["path"], "clip.mp4")
                r = urllib.request.urlopen(urllib.request.Request(base + "/rec/clip.mp4", headers={"Range": "bytes=10-19"}))
                self.assertEqual(r.status, 206)
                self.assertEqual(r.read(), bytes(range(10, 20)))
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(base + "/rec/..%2Fconfig.json")
                self.assertEqual(e.exception.code, 404)
                self.assertIn(b"CamView", urllib.request.urlopen(base + "/").read())
            finally:
                srv.shutdown()
                srv.server_close()
                cam.shutdown()


if __name__ == "__main__":
    unittest.main()
