from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm

from app.schemas import ErrorResponse, TokenResponse
from app.security import AuthService, get_auth_service

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="Obter token de acesso (JWT)",
    responses={
        401: {"model": ErrorResponse, "description": "client_id/client_secret inválidos."},
        403: {"model": ErrorResponse, "description": "Escopo solicitado não permitido ao cliente."},
        429: {"model": ErrorResponse, "description": "Muitas tentativas malsucedidas."},
    },
)
def issue_token(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    auth: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Troca credenciais de cliente por um **Bearer token** JWT.

    Envie `application/x-www-form-urlencoded` com:

    * `username` = *client_id*
    * `password` = *client_secret*
    * `scope` *(opcional)* = escopos separados por espaço; vazio concede todos os do cliente.
    """
    ip = request.client.host if request.client else "unknown"
    client = auth.authenticate_client(form.username, form.password, ip)
    token, scopes = auth.issue_token(client, form.scopes)
    return TokenResponse(
        access_token=token,
        expires_in=request.app.state.settings.token_ttl_seconds,
        scope=" ".join(scopes),
    )
