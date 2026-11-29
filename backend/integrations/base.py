"""Interface comum das integrações de publicação."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import httpx

from backend.core import config
from backend.services import settings


class IntegrationError(RuntimeError):
    def __init__(self, msg: str, retryable: bool = True, auth: bool = False):
        super().__init__(msg)
        self.retryable = retryable
        self.auth = auth


@dataclass
class PublishResult:
    status: str  # published | processing | draft (enviado aos rascunhos; falta ação manual)
    external_id: str = ""
    url: str = ""
    state: dict = field(default_factory=dict)


def redirect_uri(platform: str) -> str:
    base = (config.PUBLIC_BASE_URL or f"http://localhost:{config.PORT}").rstrip("/")
    return f"{base}/api/integrations/oauth/callback/{platform}"


def app_credentials(platform: str) -> dict:
    """Client ID / Secret do app de desenvolvedor (cadastrados em Integrações)."""
    return settings.get_secret(f"secret:app:{platform}") or {}


# Limite de chamadas da Meta (app, usuário, página): passageiro. NÃO é falta de permissão —
# tratar como "acesso negado" marcava a conta com erro e parava as publicações.
_RATE_CODES = ('"code":4,', '"code":17,', '"code":32,', '"code":613,', '"code":80001,', '"code":80004,')


def is_rate_limit(r: httpx.Response) -> bool:
    t = (r.text or "").replace(" ", "")
    return r.status_code == 429 or any(c in t for c in _RATE_CODES) or ('"is_transient":true' in t and r.status_code in (400, 403))


def check(r: httpx.Response, what: str) -> dict:
    if is_rate_limit(r):
        raise IntegrationError(f"{what}: limite de chamadas da rede atingido, tentando de novo mais tarde. {r.text[:300]}",
                               retryable=True)
    if r.status_code in (401, 403):
        raise IntegrationError(f"{what}: acesso negado ({r.status_code}) {r.text[:400]}", retryable=False, auth=True)
    if r.status_code == 400 and '"code":190' in r.text.replace(" ", ""):
        raise IntegrationError(f"{what}: token expirado/inválido — reconecte a conta. {r.text[:300]}", retryable=False, auth=True)
    if r.status_code == 429 or r.status_code >= 500:
        raise IntegrationError(f"{what}: {r.status_code} {r.text[:400]}", retryable=True)
    if r.status_code >= 400:
        raise IntegrationError(f"{what}: {r.status_code} {r.text[:600]}", retryable=False)
    try:
        return r.json()
    except ValueError:
        return {}


class Integration:
    platform = ""
    label = ""
    api_publish = True
    daily_limit = 25
    needs_app = ("client_id", "client_secret")
    notes = ""

    def auth_url(self, state: str) -> str:
        raise NotImplementedError

    def exchange(self, code: str) -> dict:
        raise NotImplementedError

    def refresh(self, creds: dict) -> dict:
        return creds

    def identities(self, creds: dict) -> list[dict]:
        """Contas/páginas/canais disponíveis para este login: [{id, name, extra}]."""
        return []

    def publish(self, creds: dict, account_extra: dict, video: Path, caption: str, title: str,
                state: dict) -> PublishResult:
        raise NotImplementedError

    def check_status(self, creds: dict, account_extra: dict, external_id: str, state: dict) -> PublishResult:
        return PublishResult("published", external_id)

    def update_caption(self, creds: dict, account_extra: dict, external_id: str, caption: str) -> None:
        raise IntegrationError("Esta rede não permite editar a legenda pela API — edite no app da rede", retryable=False)

    def set_thumbnail(self, creds: dict, external_id: str, cover: Path) -> None:
        raise IntegrationError("Esta rede não permite trocar a capa pela API", retryable=False)

    def metrics(self, creds: dict, account_extra: dict, external_id: str) -> dict:
        return {}
