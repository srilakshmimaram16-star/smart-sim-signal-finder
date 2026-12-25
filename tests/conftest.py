"""Pytest fixtures for Smart SIM Signal Finder."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app
from migrations.init_db import init_database
from models import db
from services.security import rate_limiter


@pytest.fixture()
def app(tmp_path):
    db_file = tmp_path / "test_smart_sim.db"
    test_app = create_app(
        test_config={
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
            "ADMIN_API_TOKEN": "test-admin-secret-123",
            "ENABLE_DEMO_DATA": False,
            "COVERAGE_PROVIDER": "database",
            "ROUTING_PROVIDER": "none",
            "LLM_PROVIDER": "none",
            "RATE_LIMIT_PER_MINUTE": 120,
        },
        run_init=False,
    )
    init_database(test_app, load_demo=False)
    rate_limiter.reset()
    with test_app.app_context():
        yield test_app
        db.close_conn()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def demo_app(tmp_path):
    db_file = tmp_path / "test_demo_smart_sim.db"
    test_app = create_app(
        test_config={
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
            "ADMIN_API_TOKEN": "test-admin-secret-123",
            "ENABLE_DEMO_DATA": True,
            "COVERAGE_PROVIDER": "database",
            "ROUTING_PROVIDER": "none",
            "LLM_PROVIDER": "none",
            "RATE_LIMIT_PER_MINUTE": 120,
        },
        run_init=False,
    )
    init_database(test_app, load_demo=True)
    rate_limiter.reset()
    with test_app.app_context():
        yield test_app
        db.close_conn()


@pytest.fixture()
def demo_client(demo_app):
    return demo_app.test_client()
