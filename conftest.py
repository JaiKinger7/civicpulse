import os
import sys
import tempfile
from pathlib import Path

# Make `app` importable and use a throw-away database for tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CIVICPULSE_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        c.post("/api/reset")
        yield c
