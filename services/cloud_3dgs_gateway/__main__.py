from __future__ import annotations

import argparse
import sys

from .config import GatewaySettings
from .crypto import generate_master_key_b64


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.cloud_3dgs_gateway")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("keygen", help="generate a GATEWAY_ENCRYPTION_KEY value")
    sub.add_parser("check", help="validate GATEWAY_* configuration without listening")
    serve = sub.add_parser("serve", help="run the gateway with uvicorn")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--log-level", default="info")
    args = parser.parse_args(argv)

    if args.command == "keygen":
        print(f"GATEWAY_ENCRYPTION_KEY={generate_master_key_b64()}")
        return 0
    if args.command == "check":
        try:
            GatewaySettings().validate_for_startup()
        except Exception as exc:
            print(f"configuration invalid: {exc}", file=sys.stderr)
            return 2
        print("configuration ok")
        return 0

    import uvicorn

    from .app import create_app

    try:
        app = create_app()
    except Exception as exc:
        print(f"startup configuration invalid: {exc}", file=sys.stderr)
        return 2
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        access_log=False,
        server_header=False,
        proxy_headers=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
