from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "public"))

from auth_runtime import candidate, candidate_factory  # noqa: E402, F401
