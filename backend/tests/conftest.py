"""Tests run against the real SQL Server (read-only) but keep their own data folder: they never touch the real password or chats."""
import os
import sys
import tempfile
import warnings
from pathlib import Path

os.environ["PHARMA_DATA_DIR"] = tempfile.mkdtemp(prefix="pharma-tests-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

TEST_PASSWORD = "test-" + os.urandom(6).hex()


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app, base_url="http://localhost") as c:
        assert c.post("/api/auth/setup", json={"password": TEST_PASSWORD}).status_code == 200
        yield c


@pytest.fixture(scope="session")
def model():
    from app.store import store
    return store.model()
