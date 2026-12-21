# -*- coding: utf-8 -*-
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

SAMPLE_WEEK = "2026-12-20"


@pytest.fixture()
def sample_settings(tmp_path):
    return {
        "GENRANK_FORCE_SAMPLE": "1",
        "GENRANK_SAMPLE_WEEK_START": SAMPLE_WEEK,
        "GENRANK_CACHE_DIR": str(tmp_path / "cache"),
    }


@pytest.fixture()
def sample_app(sample_settings):
    app = create_app(sample_settings)
    app.config.update(TESTING=True)
    return app


@pytest.fixture()
def client(sample_app):
    return sample_app.test_client()


@pytest.fixture()
def demo_items():
    import json
    data = json.loads((ROOT / "data" / "demo_transactions.json").read_text(encoding="utf-8"))
    return data["items"]
