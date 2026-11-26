"""Logging estruturado (JSON) com arquivos rotativos.

* ``legacybridge.log`` - tudo (nível configurável)
* ``errors.log``       - somente ERROR/CRITICAL, com stack trace
* stdout               - mesmo conteúdo, para ``docker logs`` / agregadores
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from app.config import Settings
from app.observability.context import get_request_id

_STANDARD_ATTRS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": get_request_id(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(settings: Settings) -> None:
    """Configura o logger raiz. Pode ser chamada mais de uma vez com segurança."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(settings.log_level)

    formatter = JsonFormatter()
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)

    try:
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        main_file = RotatingFileHandler(
            settings.log_dir / "legacybridge.log",
            maxBytes=5_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        main_file.setFormatter(formatter)
        root.addHandler(main_file)

        error_file = RotatingFileHandler(
            settings.log_dir / "errors.log",
            maxBytes=5_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        error_file.setLevel(logging.ERROR)
        error_file.setFormatter(formatter)
        root.addHandler(error_file)
    except OSError as exc:  # sistema de arquivos somente leitura, etc.
        root.warning("arquivos de log indisponíveis, usando apenas stdout: %s", exc)

    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False  # o middleware já registra cada requisição
