"""Conversão genérica registro COBOL <-> JSON (sem executar COBOL)."""

from __future__ import annotations

import base64
import binascii
from decimal import Decimal
from typing import Any

from app.cobol.copybook import CopybookError, Layout, RecordError, parse_copybook
from app.errors import APIError

MAX_RECORD_BYTES = 100_000


def _layout(copybook: str, prefix: str) -> Layout:
    try:
        return parse_copybook(copybook, name="REQUEST", prefix=prefix)
    except CopybookError as exc:
        raise APIError(422, "invalid_copybook", f"Copybook inválido: {exc}") from exc


def describe_layout(copybook: str, prefix: str) -> Layout:
    """Layout interpretado (campos, offsets, tamanhos) sem converter nada."""
    return _layout(copybook, prefix)


def _jsonable(value: Any, as_strings: bool) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v, as_strings) for k, v in value.items()}
    if isinstance(value, Decimal):
        return str(value) if as_strings else float(value)
    return value


def _record_bytes(record: str, encoding: str) -> bytes:
    if encoding == "base64":
        try:
            raw = base64.b64decode(record, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise APIError(422, "invalid_record", "Registro base64 inválido.") from exc
        if len(raw) > MAX_RECORD_BYTES:
            raise APIError(422, "invalid_record", "Registro excede o tamanho máximo.")
        return raw
    # Quem cola um registro de um arquivo traz o fim de linha junto.
    return record.rstrip("\r\n").encode("utf-8")


def decode_record(
    copybook: str,
    record: str,
    prefix: str,
    as_strings: bool,
    encoding: str = "text",
) -> tuple[Layout, dict[str, Any]]:
    layout = _layout(copybook, prefix)
    try:
        data = layout.decode(_record_bytes(record, encoding))
    except RecordError as exc:
        raise APIError(422, "invalid_record", str(exc)) from exc
    return layout, _jsonable(data, as_strings)


def decode_batch(
    copybook: str,
    records: list[str],
    prefix: str,
    as_strings: bool,
    encoding: str = "text",
) -> tuple[Layout, list[dict[str, Any]]]:
    """Decodifica um lote isolando o erro de cada registro."""
    layout = _layout(copybook, prefix)
    results: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        try:
            if len(record) > MAX_RECORD_BYTES:
                raise RecordError("registro excede o tamanho máximo")
            data = layout.decode(_record_bytes(record, encoding))
            results.append({"index": index, "ok": True, "data": _jsonable(data, as_strings)})
        except (RecordError, APIError) as exc:
            message = exc.message if isinstance(exc, APIError) else str(exc)
            results.append({"index": index, "ok": False, "error": message})
    return layout, results


def encode_record(
    copybook: str, data: dict[str, Any], prefix: str
) -> tuple[Layout, str, str]:
    """Devolve (layout, registro em texto, registro exato em base64)."""
    layout = _layout(copybook, prefix)
    try:
        raw = layout.encode(data)
    except RecordError as exc:
        raise APIError(422, "invalid_data", str(exc)) from exc
    return layout, raw.decode("utf-8", errors="replace"), base64.b64encode(raw).decode("ascii")
