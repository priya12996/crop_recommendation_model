"""Vercel Python serverless entry point.

Vercel rewrites every request to this function (see vercel.json), which
means Flask would otherwise see PATH_INFO=/api/index for all URLs and
404 everything. The rewrite therefore passes the original path as the
``path`` query parameter, and this WSGI wrapper restores it as
PATH_INFO before handing the request to the Flask app.
"""
import os
import sys
from urllib.parse import parse_qsl, urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app as _flask_app  # noqa: E402


def app(environ, start_response):
    if "debug=1" in environ.get("QUERY_STRING", ""):
        import json as _json
        body = _json.dumps({k: str(v) for k, v in environ.items() if k.isupper()}).encode()
        start_response("200 OK", [("Content-Type", "application/json")])
        return [body]
    if environ.get("PATH_INFO", "").startswith("/api/index/"):
        environ["PATH_INFO"] = environ["PATH_INFO"][len("/api/index"):]
    pairs = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    original_path = None
    kept = []
    for key, value in pairs:
        if key == "path" and original_path is None:
            original_path = value
        else:
            kept.append((key, value))
    if original_path:
        environ["PATH_INFO"] = original_path if original_path.startswith("/") else "/" + original_path
        environ["QUERY_STRING"] = urlencode(kept)
        environ["SCRIPT_NAME"] = ""
    return _flask_app(environ, start_response)
