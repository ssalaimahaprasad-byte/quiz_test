"""Vercel Python Serverless Function entrypoint for the Smart AI Quiz FastAPI app."""
import sys
import traceback
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from app.main import app  # noqa: E402, F401
except Exception as exc:
    print(f"[VERCEL BOOT ERROR] Failed to import FastAPI app: {exc}", file=sys.stderr, flush=True)
    traceback.print_exc(file=sys.stderr)
    raise
