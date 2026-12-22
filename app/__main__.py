"""起動: python -m app"""
import argparse
import json
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .masker import AlreadyTagged
from .service import Service
from .store import DEFAULT_DIR, Store, SyncedFolder

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}
MAX_BYTES = 5_000_000


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windowsでは、True だと同じ番号で二重に起動できてしまう


def make_handler(service, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    actions = {
        "/api/preview": lambda b: service.preview(b["text"], b.get("off", ()), b.get("add", ()), b.get("choice")),
        "/api/confirm": lambda b: service.confirm(b["text"], b.get("off", ()), b.get("add", ()), b.get("choice")),
        "/api/restore": lambda b: service.restore(b["text"], b.get("sent", ())),
        "/api/entries": lambda b: service.entries(),
        "/api/remove": lambda b: service.remove(b.get("id"), b.get("word")) or {},
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 記録を残さない
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self._json(403, {"error": "このPC以外からは開けません。"})
            if self.path == "/api/ping":
                return self._json(200, {"app": "name-masking", "version": __version__})
            if self.path not in FILES:
                return self._json(404, {"error": "見つかりません。"})
            name, ctype = FILES[self.path]
            self._send(200, (STATIC / name).read_bytes(), ctype)

        def do_POST(self):
            # ほかのWebサイトから、こっそり対応表を読まれないようにする
            origin = self.headers.get("Origin", "")
            size = int(self.headers.get("Content-Length") or 0)
            if (self.headers.get("Host") not in hosts or origin.removeprefix("http://") not in hosts
                    or self.headers.get("Content-Type") != "application/json"):
                return self._json(403, {"error": "この画面以外からは使えません。"})
            if size > MAX_BYTES:
                return self._json(413, {"error": "文章が長すぎます。分けて貼り付けてください。"})
            body = self.rfile.read(size)
            if self.path not in actions:
                return self._json(404, {"error": "見つかりません。"})
            try:
                self._json(200, actions[self.path](json.loads(body)))
            except AlreadyTagged as e:
                self._json(400, {"error": f"元の文章に、最初から {e} と書かれています。元に戻すときに区別できなくなるため、"
                                          "置き換えを止めました。その部分を書き換えてから、もう一度押してください。"})
            except SyncedFolder as e:
                self._json(400, {"error": str(e)})
            except Exception as e:  # 文章の中身は出さず、種類だけ知らせる
                self._json(500, {"error": f"うまくいきませんでした（{type(e).__name__}）。対応表は変えていません。"})

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(DEFAULT_DIR), help="対応表の保存先")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}/"
    try:
        service = Service(Store(a.data_dir))
    except SyncedFolder as e:
        sys.exit(str(e))
    try:
        server = Server(("127.0.0.1", a.port), make_handler(service, a.port))
    except OSError:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if json.load(opener.open(url + "api/ping", timeout=3)).get("app") == "name-masking":
                print("すでに起動しています。画面を開きます。")
                if not a.no_browser:
                    webbrowser.open(url)
                return
        except Exception:
            pass
        sys.exit(f"{a.port} 番がほかのソフトに使われています。--port 8766 のように番号を変えて起動してください。")
    print("準備しています（10秒ほど）…", flush=True)
    from .detect import load
    load()
    print(f"起動しました: {url}\n終わるときは、この黒い画面を閉じてください。", flush=True)
    if not a.no_browser:
        threading.Timer(0.3, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
