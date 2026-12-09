from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import common  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
NOW = datetime(2026, 12, 10, 6, 45, tzinfo=timezone.utc)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated data/ and state/ dirs; real config/."""
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    monkeypatch.setattr(common, "DATA_DIR", data)
    monkeypatch.setattr(common, "STATE_DIR", state)
    return type("Env", (), {"data": data, "state": state, "tmp": tmp_path})


@pytest.fixture
def offline_http():
    return common.OfflineHttp()


@pytest.fixture
def ctx(env, offline_http):
    from scripts.fetchers import FetchContext

    return FetchContext(http=offline_http, now_iso="2026-12-10T06:45:00Z", data_dir=env.data,
                        state_dir=env.state, offline=True)


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if anything tries the real network."""
    import socket

    def guard(*a, **k):
        raise AssertionError("network access in tests")

    monkeypatch.setattr(socket, "create_connection", guard)


@pytest.fixture(autouse=True)
def _block_network(no_network):
    yield
