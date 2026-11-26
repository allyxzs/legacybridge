"""Conversão genérica registro COBOL <-> JSON (sem executar COBOL)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.cobol.copybook import CopybookError, Layout, RecordError, parse_copybook
from app.errors import APIError


def _layout(copybook: str, prefix: str) -> Layout:
    try:
        return parse_copybook(copybook, name="REQUEST", prefix=prefix)
    except CopybookError as exc:
        raise APIError(422, "invalid_copybook", f"Copybook inválido: {exc}") from exc


def _jsonable(value: Any, as_strings: bool) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v, as_strings) for k, v in value.items()}
    if isinstance(value, Decimal):
        return str(value) if as_strings else float(value)
    return value


def decode_record(copybook: str, record: str, prefix: str, as_strings: bool) -> tuple[Layout, dict[str, Any]]:
    layout = _layout(copybook, prefix)
    try:
        data = layout.decode(record)
    except RecordError as exc:
        raise APIError(422, "invalid_record", str(exc)) from exc
    return layout, _jsonable(data, as_strings)


def encode_record(copybook: str, data: dict[str, Any], prefix: str) -> tuple[Layout, str]:
    layout = _layout(copybook, prefix)
    try:
        raw = layout.encode(data)
    except RecordError as exc:
        raise APIError(422, "invalid_data", str(exc)) from exc
    return layout, raw.decode("utf-8", errors="replace")
