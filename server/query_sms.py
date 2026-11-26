#!/usr/bin/env python3
"""CLI tool to query stored FCONNECT SMS messages from sms.db."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from fconnect_server.db import SmsDatabase


def build_parser() -> argparse.ArgumentParser:
    default_db = os.environ.get(
        "FCONNECT_DB_PATH",
        str(Path(__file__).resolve().parent / "sms.db"),
    )
    parser = argparse.ArgumentParser(description="Query FCONNECT local SMS database.")
    parser.add_argument(
        "-n",
        "--limit",
        type=int,
        default=20,
        help="Maximum number of latest messages to show (default: 20)",
    )
    parser.add_argument("--device", type=str, default=None, help="Filter by exact device name")
    parser.add_argument("--sender", type=str, default=None, help="Filter by sender substring")
    parser.add_argument("--search", type=str, default=None, help="Search substring in sender/body")
    parser.add_argument("--db", type=Path, default=Path(default_db), help="Path to sms.db")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.db.exists():
        print(f"Database not found: {args.db}", file=sys.stderr)
        return 1

    db = SmsDatabase(args.db)
    records = db.list_messages(
        limit=args.limit,
        device=args.device,
        sender=args.sender,
        search=args.search,
    )

    if args.as_json:
        print(
            json.dumps(
                [
                    {
                        "device": r.device,
                        "id": r.id,
                        "sender": r.sender,
                        "ts": r.ts,
                        "body": r.body,
                        "received_at": r.received_at,
                    }
                    for r in records
                ],
                indent=2,
            )
        )
        return 0

    if not records:
        print("No matching SMS messages found.")
        return 0

    for rec in records:
        print(f"[{rec.ts}] ({rec.device}) {rec.sender} [id={rec.id}]")
        print(f"  {rec.body}")
        print("-" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
