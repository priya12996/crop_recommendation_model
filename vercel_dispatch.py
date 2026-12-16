"""Shared Vercel dispatch helper.

Each file in api/ is an explicit Vercel Python function for ONE route.
The handler knows its Flask path statically, so no rewrite / PATH_INFO
preservation is involved: it invokes the Flask app through its test
client with the known path, forwarding method, query string, body and
content type verbatim.
"""
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit


def make_handler(flask_path):
    class handler(BaseHTTPRequestHandler):
        def _dispatch(self):
            from app import app as flask_app

            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            query = urlsplit(self.path).query
            with flask_app.test_client() as client:
                resp = client.open(
                    flask_path,
                    method=self.command,
                    query_string=query,
                    data=body if body else None,
                    content_type=self.headers.get("Content-Type"),
                )
            payload = resp.get_data()
            self.send_response(resp.status_code)
            for key, value in resp.headers:
                if key.lower() in ("content-length", "transfer-encoding", "connection"):
                    continue
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        do_GET = _dispatch
        do_POST = _dispatch
        do_PUT = _dispatch
        do_PATCH = _dispatch
        do_DELETE = _dispatch
        do_HEAD = _dispatch

        def log_message(self, *args):
            pass

    return handler
