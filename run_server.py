"""Dedicated TagRush server.  Usage: python run_server.py [port] [name]"""
import asyncio
import os
import sys

from tagrush.server import Server, DEFAULT_PORT

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", DEFAULT_PORT))
    name = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("SERVER_NAME", "TagRush server")
    srv = Server(port=port, name=name, data_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    print(f"TagRush server '{name}' listening on 0.0.0.0:{port}")
    try:
        asyncio.run(srv.serve_forever())
    except KeyboardInterrupt:
        pass
