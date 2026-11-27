"""Serve the frozen classifier over HTTP (inside a container on an internal network).

    python scripts/serve_classifier.py --model models/classifier/v1 [--expect-hash sha256:...] [--port 8000]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.classifier.service import create_app  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="models/classifier/v1")
    ap.add_argument("--expect-hash", default=None)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    uvicorn.run(create_app(ROOT / a.model, a.expect_hash), host=a.host, port=a.port, log_level="info")
