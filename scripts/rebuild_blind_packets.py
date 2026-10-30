#!/usr/bin/env python3
"""Rebuild blind packets with retry-aware round selection.

The first packet build read ``round-NN.response.json`` only. When a round was
retried, the first attempt was often an error (``429 Too Many Requests``) with an
empty ``raw_response``, while the successful text lived in
``round-NN.attempt-2.response.json``. The result was a blank round in the packet
for every retried round.

This script keeps the existing packet ids and task fields, and replaces the
``outputs`` with the best available attempt per round: the highest attempt whose
``error`` is null and whose text is non-empty.

Usage:
    python3 scripts/rebuild_blind_packets.py
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ROUND_FILE = re.compile(r"^round-(\d+)(?:\.attempt-(\d+))?\.response\.json$")


def load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def response_text(payload: dict) -> str:
    raw = payload.get("raw_response") or {}
    if not isinstance(raw, dict):
        return ""
    for choice in raw.get("choices") or []:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content.strip():
            return content.strip()
    return ""


def best_round_text(run_dir: Path, round_number: int) -> tuple[str, str]:
    """Return (text, provenance) for one round, preferring a successful attempt."""

    attempts: list[tuple[int, Path]] = []
    for path in run_dir.glob(f"round-{round_number:02d}*.response.json"):
        match = ROUND_FILE.match(path.name)
        if not match or int(match.group(1)) != round_number:
            continue
        attempts.append((int(match.group(2) or 1), path))
    if not attempts:
        return "", "missing"
    attempts.sort()
    for attempt, path in reversed(attempts):  # highest attempt first
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("error"):
            continue
        text = response_text(payload)
        if text:
            return text, f"attempt-{attempt}"
    last = attempts[-1][1]
    return "", f"failed:{last.name}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=Path, default=Path("results/formal/observer_blind_packets.jsonl"))
    parser.add_argument("--design", type=Path, default=Path("results/formal/observer_2_hypothesis_rerating.jsonl"))
    parser.add_argument("--runs", type=Path, default=Path("results/formal/runs"))
    parser.add_argument("--out", type=Path, default=Path("results/formal/observer_blind_packets_v2.jsonl"))
    args = parser.parse_args()

    packets = load_jsonl(args.packets)
    design = {record["sample_id"]: record for record in load_jsonl(args.design)}

    before_empty = after_empty = 0
    filled: Counter[str] = Counter()
    provenance: Counter[str] = Counter()
    rebuilt: list[dict] = []

    for packet in packets:
        cell = design.get(packet["sample_id"])
        record = dict(packet)
        if cell is None:
            rebuilt.append(record)
            continue
        run_dir = args.runs / cell["run_id"]
        old_empty = sum(1 for item in packet["outputs"] if not (item.get("text") or "").strip())
        before_empty += old_empty

        outputs = []
        for item in packet["outputs"]:
            round_number = int(item["round"])
            text, source = best_round_text(run_dir, round_number)
            provenance[source.split(":")[0]] += 1
            if text and not (item.get("text") or "").strip():
                filled[cell["condition"]] += 1
            outputs.append({"round": round_number, "text": text or item.get("text", "")})
        record["outputs"] = outputs
        after_empty += sum(1 for item in outputs if not (item.get("text") or "").strip())
        rebuilt.append(record)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as stream:
        for record in rebuilt:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"samples: {len(rebuilt)}")
    print(f"empty rounds before: {before_empty}  after: {after_empty}")
    print(f"rounds filled from a later attempt, by condition: {dict(filled)}")
    print(f"round provenance: {dict(provenance)}")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
