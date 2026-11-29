"""Criptografia de credenciais e verificação do token de acesso local."""
from __future__ import annotations

import hmac
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException, Request

from . import config

_fernet = Fernet(config.SECRET_KEY.encode())


def encrypt(data: Any) -> str:
    return _fernet.encrypt(json.dumps(data).encode()).decode()


def decrypt(token: str | None) -> Any:
    if not token:
        return None
    try:
        return json.loads(_fernet.decrypt(token.encode()).decode())
    except (InvalidToken, ValueError):
        return None


def mask(value: str | None) -> str:
    if not value:
        return ""
    return value[:4] + "•" * 8 + value[-3:] if len(value) > 10 else "•" * 8


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


async def require_token(request: Request, x_dme_token: str | None = Header(default=None)) -> None:
    """Toda requisição que altera dados precisa do cabeçalho X-DME-Token.

    Um cabeçalho customizado obriga o navegador a fazer preflight CORS, e o CORS só
    libera a própria interface e a extensão — então sites de terceiros não conseguem
    disparar ações no aplicativo local.
    """
    if request.method in SAFE_METHODS and not request.url.path.startswith("/api/system/secret"):
        return
    token = x_dme_token or request.query_params.get("token")
    if not token or not hmac.compare_digest(token, config.ACCESS_TOKEN):
        raise HTTPException(status_code=401, detail="Token de acesso inválido")
