"""Fixtures compartilhadas.

Por padrão os testes usam executáveis "falsos" que chamam a implementação de
referência em Python (``tests/reference_cobol.py``) - assim a suíte roda em
qualquer máquina. Para testar contra os binários GnuCOBOL reais::

    make cobol
    LB_TEST_REAL_COBOL=1 pytest
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_settings  # noqa: E402

PROGRAM_NAMES = ("custinq", "custlist", "custadd", "custdoc", "loancalc")
USE_REAL_COBOL = os.environ.get("LB_TEST_REAL_COBOL") == "1"


def write_fake_binaries(bin_dir: Path) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in PROGRAM_NAMES:
        script = bin_dir / name
        script.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "from tests.reference_cobol import main\n"
            f"main({name!r})\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_env(tmp_path: Path, **overrides: str) -> dict[str, str]:
    data_file = tmp_path / "data" / "customers.dat"
    data_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "cobol" / "data" / "customers.dat", data_file)
    if USE_REAL_COBOL:
        bin_dir = ROOT / "cobol" / "bin"
    else:
        bin_dir = tmp_path / "bin"
        write_fake_binaries(bin_dir)
    env = {
        "LB_ENV": "test",
        "LB_BASE_DIR": str(ROOT),
        "LB_COBOL_BIN_DIR": str(bin_dir),
        "LB_CUSTOMER_FILE": str(data_file),
        "LB_LOG_DIR": str(tmp_path / "logs"),
        "LB_LOG_LEVEL": "WARNING",
        "LB_JWT_SECRET": "test-secret-" + "x" * 40,
    }
    env.update(overrides)
    return env


@pytest.fixture()
def settings(tmp_path):
    return load_settings(make_env(tmp_path))


@pytest.fixture()
def telemetry():
    from app.observability.metrics import Telemetry

    return Telemetry(100, version="test")


@pytest.fixture()
def runner(settings, telemetry):
    from app.cobol.runner import CobolRunner

    return CobolRunner(settings, telemetry)


@pytest.fixture()
def client(settings):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture()
def auth_headers(client):
    resp = client.post("/auth/token", data={"username": "demo-client", "password": "demo-secret"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
