"""合成试点 API，仅绑定本机。"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        payload = {"items": [{"id": 1, "label": "合成登记"}]} if self.path == "/api/items" else {"error": "not_found"}
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(200 if "items" in payload else 404)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        server.serve_forever()
