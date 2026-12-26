"""Shared test fixtures."""
import sys
from pathlib import Path

# Make `nahrain-backend/` importable as a package root when running pytest from anywhere.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
