"""CamView: a small web viewer for HTTP cameras and recorded videos (standard library only)."""

import json
import mimetypes
import shutil
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MEDIA_EXT = {".mp4", ".webm", ".mkv", ".avi", ".mov", ".m4v", ".jpg", ".jpeg", ".png"}
WEB_DIR = Path(__file__).parent / "web"
CHUNK = 64 * 1024


def load_config(path):
    """Read config.json: cameras (name + http/https url, optional refresh seconds) and a recordings folder."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    cameras = []
    for i, cam in enumerate(data.get("cameras", [])):
        url = str(cam.get("url", ""))
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            raise ValueError(f"camera {i}: url must start with http:// or https:// (got {url!r})")
        refresh = float(cam.get("refresh", 0))
        if refresh < 0:
            raise ValueError(f"camera {i}: refresh must be >= 0")
        cameras.append({"name": str(cam.get("name") or f"Camera {i + 1}"), "url": url, "refresh": refresh})
    rec = data.get("recordings_dir")
    rec_dir = (path.parent / rec).resolve() if rec else None
    return {"cameras": cameras, "recordings_dir": rec_dir}


def parse_range(header, size):
    """'bytes=a-b' / 'bytes=a-' / 'bytes=-n' -> (start, end) inclusive. None = no usable range. ValueError = 416."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    first, _, last = header[6:].strip().partition("-")
    try:
        if first == "":
            n = int(last)
            if n <= 0:
                raise ValueError("empty suffix range")
            return max(0, size - n), size - 1
        start = int(first)
        end = int(last) if last else size - 1
    except ValueError:
        if first == "" or first.isdigit():
            raise
        return None
    if start >= size or end < start:
        raise ValueError("range not satisfiable")
    return start, min(end, size - 1)


def safe_join(root, rel):
    """A file inside root, or None (blocks ../ and absolute paths)."""
    root = Path(root).resolve()
    target = (root / rel).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    return target


def list_recordings(root):
    """Media files under root, newest first."""
    root = Path(root)
    if not root.is_dir():
        return []
    items = [
        {"path": p.relative_to(root).as_posix(), "size": p.stat().st_size, "mtime": p.stat().st_mtime}
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in MEDIA_EXT
    ]
    return sorted(items, key=lambda r: r["mtime"], reverse=True)


def open_camera(url, timeout=10):
    """Open a camera URL; user:password in the URL is sent as Basic or Digest auth, not left in the address."""
    parts = urllib.parse.urlsplit(url)
    handlers = []
    if parts.username:
        clean = parts._replace(netloc=parts.hostname + (f":{parts.port}" if parts.port else ""))
        url = urllib.parse.urlunsplit(clean)
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, urllib.parse.unquote(parts.username), urllib.parse.unquote(parts.password or ""))
        handlers = [urllib.request.HTTPBasicAuthHandler(mgr), urllib.request.HTTPDigestAuthHandler(mgr)]
    return urllib.request.build_opener(*handlers).open(url, timeout=timeout)


class Handler(BaseHTTPRequestHandler):
    config = {"cameras": [], "recordings_dir": None}

    def log_message(self, fmt, *args):  # quieter console: errors only
        pass

    def send_json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        try:
            if path in ("/", "/index.html"):
                return self.send_file(WEB_DIR / "index.html")
            if path == "/api/cameras":
                # never send the camera URLs to the browser: they may hold passwords
                return self.send_json([{"id": i, "name": c["name"], "refresh": c["refresh"]}
                                       for i, c in enumerate(self.config["cameras"])])
            if path == "/api/recordings":
                rec = self.config["recordings_dir"]
                return self.send_json(list_recordings(rec) if rec else [])
            if path.startswith("/cam/"):
                return self.proxy_camera(path[5:])
            if path.startswith("/rec/") and self.config["recordings_dir"]:
                target = safe_join(self.config["recordings_dir"], path[5:])
                if target and target.suffix.lower() in MEDIA_EXT:
                    return self.send_file(target)
            self.send_error(404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the browser closed the tab / switched video

    def proxy_camera(self, cam_id):
        cams = self.config["cameras"]
        if not cam_id.isdigit() or int(cam_id) >= len(cams):
            return self.send_error(404)
        try:
            upstream = open_camera(cams[int(cam_id)]["url"])
        except (urllib.error.URLError, OSError, ValueError) as e:
            return self.send_error(502, f"camera unavailable: {e}")
        with upstream:
            self.send_response(200)
            self.send_header("Content-Type", upstream.headers.get("Content-Type", "application/octet-stream"))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            shutil.copyfileobj(upstream, self.wfile, CHUNK)  # MJPEG keeps streaming until the page closes

    def send_file(self, file):
        size = file.stat().st_size
        try:
            rng = parse_range(self.headers.get("Range"), size)
        except ValueError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return
        start, end = rng or (0, size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with file.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(CHUNK, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


def make_server(config, host="127.0.0.1", port=8080):
    handler = type("ConfiguredHandler", (Handler,), {"config": config})
    return ThreadingHTTPServer((host, port), handler)
