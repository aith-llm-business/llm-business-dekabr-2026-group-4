import json
from pathlib import Path

import pytest

from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DB", str(tmp_path / "test.db"))
    return create_app().test_client()


@pytest.fixture
def control_case():
    return json.loads((ROOT / "data/golden/control_case.json").read_text(encoding="utf-8"))
