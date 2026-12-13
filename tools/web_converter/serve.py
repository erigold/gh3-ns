#!/usr/bin/env python3
"""Local static HTTP server simulating GitHub Pages hosting (including --base-path /gh3-ns).

Strictly serves static files on 127.0.0.1 with standard GitHub Pages MIME types,
zero COOP/COEP headers, and zero server-side conversion endpoints.
"""
from __future__ import annotations

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from build_poc import DEFAULT_OUT, build_poc


def make_handler(site_dir: Path, base_path: str):
    norm_base = "/" + base_path.strip("/") if base_path.strip("/") else ""

    class GitHubPagesSimHandler(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            ".wasm": "application/wasm",
            ".js": "application/javascript",
            ".mjs": "application/javascript",
            ".css": "text/css",
            ".zip": "application/zip",
            ".json": "application/json",
        }

        def translate_path(self, path: str) -> str:
            raw = unquote(urlsplit(path).path)
            if norm_base:
                if raw == norm_base:
                    rel = "index.html"
                elif raw.startswith(norm_base + "/"):
                    rel = raw[len(norm_base) + 1 :] or "index.html"
                else:
                    return str(site_dir / "__404_outside_base_path__")
            else:
                rel = raw.lstrip("/") or "index.html"
            return str((site_dir / rel).resolve())

        def end_headers(self):
            # Explicitly mimic GitHub Pages (no COOP/COEP headers!)
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    return GitHubPagesSimHandler


def main() -> None:
    ap = argparse.ArgumentParser(description="Serve the static GH3 Switch Portal locally.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--base-path", default="/gh3-ns", help="Simulated base path (default: /gh3-ns)")
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()

    if not args.no_build:
        build_poc(args.dir, verify=True)

    handler = make_handler(args.dir, args.base_path)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    base_url = f"http://127.0.0.1:{args.port}/{args.base_path.strip('/')}/" if args.base_path.strip("/") else f"http://127.0.0.1:{args.port}/"
    print(f"Serving GH3 Switch static portal from {args.dir} at {base_url} (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
