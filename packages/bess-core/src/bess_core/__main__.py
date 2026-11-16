import argparse
import json
import logging
import sys
from pathlib import Path

from bess_core.rpc import Rpc
from bess_core.desktop import Desktop


def main() -> int:
    parser = argparse.ArgumentParser(description="BESS Design Studio JSON-lines sidecar")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--fixtures", required=True, type=Path)
    args = parser.parse_args()
    try:
        rpc = Rpc(args.db, args.fixtures, desktop=Desktop(args.db.resolve().parent, args.fixtures))
    except (ValueError, OSError):
        logging.exception("Cannot initialize the study")
        return 1

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        response = json.dumps(rpc.respond(line), ensure_ascii=False, allow_nan=False)
        print(response, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
