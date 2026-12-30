import argparse
import os
import secrets
import socket
from contextlib import closing

import uvicorn

from .server import create_app


def main():
    parser = argparse.ArgumentParser(description="Lark Mail Hub · 本地网页版")
    parser.add_argument("--demo", action="store_true", help="只使用虚构数据")
    parser.add_argument("--port", type=int, default=8765, help="本机端口，默认 8765")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口应为 1 至 65535")
    if os.name == "posix":
        import resource

        os.umask(0o077)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    key = "" if args.demo else secrets.token_urlsafe(24)
    try:
        listener = socket.create_server(("127.0.0.1", args.port))
    except OSError as exc:
        parser.exit(
            1,
            f"无法监听 127.0.0.1:{args.port}，{exc.strerror}。请检查本机端口权限或使用 --port 另选端口。\n",
        )
    with closing(listener):
        app = create_app(args.port, demo=args.demo, key=key)
        url = f"http://127.0.0.1:{args.port}/"
        print("Lark Mail Hub · " + ("离线演示" if args.demo else "本机私有会话，请勿分享以下链接"))
        print(url + ("#" + key if key else ""), flush=True)
        print("按 Ctrl+C 停止服务", flush=True)
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
            ws="none",
            lifespan="on",
            timeout_graceful_shutdown=2,
        )
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
