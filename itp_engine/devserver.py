"""Режим разработки: интерфейс desktop/ui и модуль схемы в обычном браузере, только 127.0.0.1."""
from __future__ import annotations

import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .core import Engine

UI = Path(__file__).resolve().parents[1] / "desktop" / "ui"


class Handler(SimpleHTTPRequestHandler):
    engine: Engine
    lock = threading.Lock()     # по одному запросу, как у программы (Mutex над модулем схемы)

    def do_POST(self):  # noqa: N802
        if self.path != "/rpc":
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        with self.lock:
            resp = self.engine.handle(json.loads(body.decode("utf-8")))
        data = json.dumps(resp, ensure_ascii=True).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def serve(port: int) -> None:
    Handler.engine = Engine()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(UI)))
    print(f"http://127.0.0.1:{port}/  (интерфейс из {UI})")
    httpd.serve_forever()
