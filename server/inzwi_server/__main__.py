"""Run the server: python -m inzwi_server [--port 8787]"""
import argparse

import uvicorn

from .app import create_app

parser = argparse.ArgumentParser()
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--port", type=int, default=8787)
args = parser.parse_args()
app = create_app()
app.state.start_sweeper()
uvicorn.run(app, host=args.host, port=args.port)
