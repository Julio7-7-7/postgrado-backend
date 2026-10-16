import os
import time
from collections import defaultdict
from fastapi import HTTPException, status, Request


_login_attempts: dict[str, list[float]] = defaultdict(list)
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 900
RATE_LIMIT_DISABLED = os.getenv("RATE_LIMIT_DISABLED", "").strip().lower() in ("1", "true", "yes")


def check_rate_limit(request: Request):
    if RATE_LIMIT_DISABLED:
        return
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    _login_attempts[ip] = [t for t in _login_attempts[ip] if now - t < WINDOW_SECONDS]
    if len(_login_attempts[ip]) >= MAX_ATTEMPTS:
        remaining = int(WINDOW_SECONDS - (now - _login_attempts[ip][0]))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Demasiados intentos fallidos. Intentá de nuevo en {remaining // 60} minutos",
        )


def record_failed_attempt(request: Request):
    ip = request.client.host if request.client else "unknown"
    _login_attempts[ip].append(time.time())


def clear_attempts(request: Request):
    ip = request.client.host if request.client else "unknown"
    _login_attempts[ip] = []


# Postulación pública: a diferencia del login, acá CUALQUIER request válida
# (no solo las fallidas) escribe Persona+Alumno+Solicitud en la base — por
# eso cuenta todo intento, no solo los que fallan el honeypot/captcha.
_postulacion_attempts: dict[str, list[float]] = defaultdict(list)
POSTULACION_MAX = 3
POSTULACION_WINDOW_SECONDS = 3600


def check_rate_limit_postulacion(request: Request):
    if RATE_LIMIT_DISABLED:
        return
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    _postulacion_attempts[ip] = [t for t in _postulacion_attempts[ip] if now - t < POSTULACION_WINDOW_SECONDS]
    if len(_postulacion_attempts[ip]) >= POSTULACION_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas postulaciones desde esta red. Probá de nuevo más tarde",
        )
    _postulacion_attempts[ip].append(now)


# Mismo motivo que postulación: un registro exitoso también escribe Usuario+
# Persona+Alumno, así que cuenta todo intento, no solo los fallidos (a
# diferencia de check_rate_limit, pensado para fuerza bruta de login).
_registro_attempts: dict[str, list[float]] = defaultdict(list)
REGISTRO_MAX = 3
REGISTRO_WINDOW_SECONDS = 3600


def check_rate_limit_registro(request: Request):
    if RATE_LIMIT_DISABLED:
        return
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    _registro_attempts[ip] = [t for t in _registro_attempts[ip] if now - t < REGISTRO_WINDOW_SECONDS]
    if len(_registro_attempts[ip]) >= REGISTRO_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados registros desde esta red. Probá de nuevo más tarde",
        )
    _registro_attempts[ip].append(now)
