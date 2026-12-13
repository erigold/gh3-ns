#!/usr/bin/env python3
"""Minimal local static file server for testing the Phase 4.1 web converter PoC.

Strictly serves static files on 127.0.0.1 with zero server-side conversion endpoints.
"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build_poc import DEFAULT_OUT, build_poc


class StaticPocHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".zip": "application/zip",
    }

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    ap = argparse.ArgumentParser(description="Serve the static GH3 Web Converter PoC locally.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()

    if not args.no_build:
        build_poc(args.dir)

    handler = partial(StaticPocHandler, directory=str(args.dir))
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Serving static PoC from {args.dir} at http://127.0.0.1:{args.port}/ (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
