from __future__ import annotations

from fastapi import APIRouter, Security

from app.routers.common import AUTH_ERRORS, VALIDATION_ERROR
from app.schemas import (
    BatchDecodeItem,
    BatchDecodeRequest,
    BatchDecodeResponse,
    DecodeRequest,
    DecodeResponse,
    EncodeRequest,
    EncodeResponse,
    LayoutField,
    LayoutRequest,
    LayoutResponse,
)
from app.security import Principal, authenticate
from app.services.convert import decode_batch, decode_record, describe_layout, encode_record

router = APIRouter(prefix="/api/v1/convert", tags=["Conversão de registros"])


@router.post(
    "/layout",
    response_model=LayoutResponse,
    summary="Inspecionar o layout de um copybook",
    responses={**AUTH_ERRORS, **VALIDATION_ERROR},
)
def layout(
    payload: LayoutRequest,
    _: Principal = Security(authenticate, scopes=["tools:convert"]),
) -> LayoutResponse:
    """Mostra como o conversor enxerga o copybook: campo a campo, com
    offset, tamanho, escala e uso (`display`/`comp-3`) — útil para conferir
    um layout antes de converter um arquivo inteiro."""
    parsed = describe_layout(payload.copybook, payload.strip_prefix)
    return LayoutResponse(
        layout=parsed.name,
        record_size=parsed.size,
        binary=parsed.binary,
        fields=[LayoutField(**f) for f in parsed.describe()],
    )


@router.post(
    "/decode",
    response_model=DecodeResponse,
    summary="Registro COBOL → JSON",
    responses={**AUTH_ERRORS, **VALIDATION_ERROR},
)
def decode(
    payload: DecodeRequest,
    _: Principal = Security(authenticate, scopes=["tools:convert"]),
) -> DecodeResponse:
    """Converte **qualquer** registro de largura fixa em JSON usando o texto do copybook.

    Não executa COBOL: é útil para inspecionar arquivos legados e depurar layouts.
    Suporta `PIC X/9/S9V9`, `SIGN … SEPARATE`, sinal *overpunch*, grupos
    aninhados e **`COMP-3`/`PACKED-DECIMAL`** (neste caso envie o registro
    com `record_encoding: "base64"`).
    """
    layout_, data = decode_record(
        payload.copybook,
        payload.record,
        payload.strip_prefix,
        payload.numbers_as_strings,
        payload.record_encoding,
    )
    return DecodeResponse(layout=layout_.name, record_size=layout_.size, data=data)


@router.post(
    "/decode-batch",
    response_model=BatchDecodeResponse,
    summary="Lote de registros COBOL → JSON",
    responses={**AUTH_ERRORS, **VALIDATION_ERROR},
)
def decode_batch_endpoint(
    payload: BatchDecodeRequest,
    _: Principal = Security(authenticate, scopes=["tools:convert"]),
) -> BatchDecodeResponse:
    """Decodifica até 1000 registros de uma vez (ex.: as linhas de um arquivo
    legado). Cada item traz `ok` e, quando falha, o motivo — um registro
    estragado não derruba o lote."""
    layout_, results = decode_batch(
        payload.copybook,
        payload.records,
        payload.strip_prefix,
        payload.numbers_as_strings,
        payload.record_encoding,
    )
    succeeded = sum(1 for r in results if r["ok"])
    return BatchDecodeResponse(
        layout=layout_.name,
        record_size=layout_.size,
        total=len(results),
        succeeded=succeeded,
        failed=len(results) - succeeded,
        results=[BatchDecodeItem(**r) for r in results],
    )


@router.post(
    "/encode",
    response_model=EncodeResponse,
    summary="JSON → registro COBOL",
    responses={**AUTH_ERRORS, **VALIDATION_ERROR},
)
def encode(
    payload: EncodeRequest,
    _: Principal = Security(authenticate, scopes=["tools:convert"]),
) -> EncodeResponse:
    """Faz o caminho inverso: monta o registro de largura fixa a partir de um JSON.

    `record_base64` traz os bytes exatos — é o que você quer quando o layout
    tem campos `COMP-3`.
    """
    layout_, record, record_base64 = encode_record(
        payload.copybook, payload.data, payload.strip_prefix
    )
    return EncodeResponse(
        layout=layout_.name,
        record_size=layout_.size,
        record=record,
        record_base64=record_base64,
    )
