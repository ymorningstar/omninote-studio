"""CLI for omninote-studio."""

from __future__ import annotations

import argparse
import json
import sys

VERSION = "0.1.0"


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .app import create_app

    app = create_app()
    print(f"omninote-studio {VERSION} on http://{args.host}:{args.port}", file=sys.stderr)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def cmd_info(_args: argparse.Namespace) -> int:
    from .providers import PROVIDERS

    print(json.dumps({"version": VERSION, "providers": len(PROVIDERS)}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omninote", description="LAN-accessible, source-grounded studio.")
    parser.add_argument("--version", action="version", version=f"omninote {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run FastAPI + the built React app")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)
    serve.set_defaults(func=cmd_serve)
    info = sub.add_parser("info", help="print provider count")
    info.set_defaults(func=cmd_info)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (RuntimeError, ValueError) as error:
        print(f"omninote: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
