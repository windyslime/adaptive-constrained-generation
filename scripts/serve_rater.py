#!/usr/bin/env python3
"""Start the local blind-rating interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn

from adaptive_constraints.webapp import create_app, preflight


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the local blind-rating interface")
    parser.add_argument("--db", type=Path, default=Path("results/formal/ratings.sqlite3"))
    parser.add_argument("--artifacts", type=Path, default=Path("results/formal/runs"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    errors, notes = preflight(args.db, args.artifacts)
    for note in notes:
        print(note)
    if errors:
        print("\n未启动：", file=sys.stderr)
        for error in errors:
            print(f"  {error}", file=sys.stderr)
        return 2

    app = create_app(args.db, args.artifacts)
    print(f"\n本地盲评分平台：http://{args.host}:{args.port}/rating")
    print("直接打开根地址 http://%s:%s 会自动跳到 /rating。" % (args.host, args.port))
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
