"""Las pruebas se hacen contra la API corriendo de verdad (uvicorn), sin dependencias extra."""
import json
import os
import urllib.error
import urllib.request

import pytest

BASE_URL = os.getenv("API_URL", "http://localhost:8000")
ADMIN_EMAIL = os.getenv("SEED_ADMIN_EMAIL", "admin@ejemplo.com")
ADMIN_PASSWORD = os.getenv("SEED_ADMIN_PASSWORD", "cambiar-esta-clave")


class Respuesta:
    def __init__(self, status, headers, body):
        self.status_code = status
        self.headers = headers
        self._body = body

    def json(self):
        return json.loads(self._body)


def pedir(metodo, ruta, cuerpo=None, headers=None):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(BASE_URL + ruta, data=datos, method=metodo,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return Respuesta(r.status, r.headers, r.read())
    except urllib.error.HTTPError as e:
        return Respuesta(e.code, e.headers, e.read())


@pytest.fixture(scope="session")
def token():
    r = pedir("POST", "/auth/login", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r._body
    datos = r.json()
    rol = next(x for x in datos["roles"] if "inform" in x["nombre"].lower())
    r = pedir("POST", "/auth/seleccionar-rol", {"id_usuario": datos["id_usuario"], "id_rol": rol["id_rol"]})
    assert r.status_code == 200, r._body
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def auth(token):
    return {"Authorization": f"Bearer {token}"}
