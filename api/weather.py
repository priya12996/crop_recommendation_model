"""Explicit Vercel function for /api/weather (no rewrites)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vercel_dispatch import make_handler  # noqa: E402

handler = make_handler("/api/weather")
