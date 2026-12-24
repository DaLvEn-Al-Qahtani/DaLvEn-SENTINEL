"""Shared pytest fixtures for the SENTINEL backend test-suite.

IMPORTANT: importing ``app.main`` executes ``app = create_app()`` at module level.
To keep the real project ``data/`` directory untouched, SENTINEL_DATA_DIR is
redirected to a throw-away directory *before* any application module is imported.
Every test then builds its own app against a fresh ``tmp_path`` workspace.
"""
from __future__ import annotations

import os
import shutil
import stat
import tempfile

_BOOTSTRAP_DATA_DIR = tempfile.mkdtemp(prefix="sentinel-test-bootstrap-")
os.environ["SENTINEL_DATA_DIR"] = _BOOTSTRAP_DATA_DIR

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from tests.helpers import create_case  # noqa: E402


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_BOOTSTRAP_DATA_DIR, ignore_errors=True)


def _make_writable(root) -> None:
    if not root.exists():
        return
    for path in root.rglob("*"):
        try:
            if path.is_file():
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            elif path.is_dir():
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        except OSError:
            pass


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def app(data_dir):
    application = create_app(data_dir)
    yield application
    # Evidence originals / working copies are read-only; make them writable so
    # pytest can clean up the temporary directory on Windows.
    _make_writable(data_dir)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def ws(app):
    return app.state.ctx.workspace


@pytest.fixture
def case(client):
    return create_case(client)
