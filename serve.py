#!/usr/bin/env python3
"""Photopea 静态文件服务：只用标准库，不需要任何配置文件。

- 目录不列出，路径穿越由标准库处理
- 带 gzip 的请求优先发送构建时预压缩的 .gz
- /rsrc/（字体、图片）缓存 7 天，其余每次校验 Last-Modified（未变化返回 304）
- 附带跨源隔离头（WASM 线程需要）和基础安全头
环境变量：ROOT（默认 /srv/photopea）、PORT（默认 8887）
"""
import os
import signal
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get("ROOT", "/srv/photopea")
PORT = int(os.environ.get("PORT", "8887"))


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "photopea"
    sys_version = ""
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "text/javascript",
        ".mjs": "text/javascript",
    }
    _gzip = False
    _code = 0

    def translate_path(self, path):
        fs = super().translate_path(path)
        self._gzip = False
        if ("gzip" in self.headers.get("Accept-Encoding", "")
                and os.path.isfile(fs) and os.path.isfile(fs + ".gz")):
            self._gzip = True
            return fs + ".gz"
        return fs

    def guess_type(self, path):
        path = str(path)
        if self._gzip and path.endswith(".gz"):
            path = path[:-3]
        return super().guess_type(path)

    def list_directory(self, path):
        self.send_error(404, "Not Found")
        return None

    def send_response(self, code, message=None):
        self._code = code
        super().send_response(code, message)

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Vary", "Accept-Encoding")
        if self._gzip:
            self.send_header("Content-Encoding", "gzip")
        if self._code in (200, 304):
            if self.path.split("?", 1)[0].startswith("/rsrc/"):
                self.send_header("Cache-Control", "public, max-age=604800")
            else:
                self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def main():
    httpd = ThreadingHTTPServer(("", PORT), partial(Handler, directory=ROOT))
    # 容器里本进程是 PID 1，不处理信号的话 docker stop 会等满 10 秒
    stop = lambda *_: threading.Thread(target=httpd.shutdown).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"serving {ROOT} on :{PORT}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
