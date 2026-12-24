import argparse
import json
import logging
import sys
from pathlib import Path

from bess_core.rpc import Rpc
from bess_core.desktop import Desktop


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "--portable-solver-worker":
        from bess_core.integrations.portable_solver import worker

        return worker(args[1:])
    if args and args[0] == "--local-workspace":
        from bess_core.server.local_workspace import main as local_workspace
        return local_workspace(args[1:])
    if args and args[0] == "--c1-mcp":
        from bess_core.server.c1_mcp import main as mcp_main

        return mcp_main(args[1:])
    parser = argparse.ArgumentParser(description="BESS Design Studio JSON-lines sidecar",
                                     epilog="Use --c1-mcp --help for the project-scoped MCP transport.")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--fixtures", required=True, type=Path)
    args = parser.parse_args(args)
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
