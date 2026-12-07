"""Run the server: python -m inzwi_server [--port 8787]"""
import argparse
import os

import uvicorn

from .app import create_app

parser = argparse.ArgumentParser()
parser.add_argument("--host", default="0.0.0.0")
# Hosts such as Render say which port to use in $PORT.
parser.add_argument("--port", type=int, default=int(os.getenv("PORT") or 8787))
args = parser.parse_args()
app = create_app()
app.state.start_sweeper()
# Behind a host's proxy (Render sets RENDER), trust X-Forwarded-For so rate limits see each
# person's own address instead of the proxy's.
trusted = os.getenv("FORWARDED_ALLOW_IPS") or ("*" if os.getenv("RENDER") else "127.0.0.1")
uvicorn.run(app, host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips=trusted)
