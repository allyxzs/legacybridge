from __future__ import annotations

from fastapi import APIRouter, Security

from app.routers.common import AUTH_ERRORS, VALIDATION_ERROR
from app.schemas import DecodeRequest, DecodeResponse, EncodeRequest, EncodeResponse
from app.security import Principal, authenticate
from app.services.convert import decode_record, encode_record

router = APIRouter(prefix="/api/v1/convert", tags=["Conversão de registros"])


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
    Suporta `PIC X/9/S9V9`, `SIGN … SEPARATE`, sinal *overpunch* e grupos aninhados.
    """
    layout, data = decode_record(payload.copybook, payload.record, payload.strip_prefix, payload.numbers_as_strings)
    return DecodeResponse(layout=layout.name, record_size=layout.size, data=data)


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
    """Faz o caminho inverso: monta o registro de largura fixa a partir de um JSON."""
    layout, record = encode_record(payload.copybook, payload.data, payload.strip_prefix)
    return EncodeResponse(layout=layout.name, record_size=layout.size, record=record)
