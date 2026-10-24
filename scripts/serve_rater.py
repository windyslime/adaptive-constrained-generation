#!/usr/bin/env python3
"""Start the local blind-rating interface."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from adaptive_constraints.webapp import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the local blind-rating interface")
    parser.add_argument("--db", type=Path, default=Path("results/ratings.sqlite3"))
    parser.add_argument("--artifacts", type=Path, default=Path("results/runs"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    app = create_app(args.db, args.artifacts)
    print(f"本地盲评分平台：http://{args.host}:{args.port}/rating")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
