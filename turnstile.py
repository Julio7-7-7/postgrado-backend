import os
import requests

TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verificar_turnstile(token: str | None, remote_ip: str | None = None) -> bool:
    """Valida el token de Cloudflare Turnstile contra la API de Cloudflare.
    Sin TURNSTILE_SECRET_KEY configurada (todavía no se creó la cuenta en
    Cloudflare) se omite la verificación — mismo criterio que
    RATE_LIMIT_DISABLED, para no bloquear desarrollo local antes de tener
    las credenciales reales."""
    if not TURNSTILE_SECRET_KEY:
        return True
    if not token:
        return False
    try:
        resp = requests.post(
            TURNSTILE_VERIFY_URL,
            data={"secret": TURNSTILE_SECRET_KEY, "response": token, "remoteip": remote_ip or ""},
            timeout=5,
        )
        return bool(resp.json().get("success"))
    except requests.RequestException:
        return False
