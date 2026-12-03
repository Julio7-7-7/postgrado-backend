"""Pruebas de humo: la API arranca, migra, autentica y responde con datos válidos."""
from tests.conftest import ADMIN_EMAIL, pedir


def test_contrato_openapi():
    r = pedir("GET", "/openapi.json")
    assert r.status_code == 200
    operaciones = sum(len(m) for m in r.json()["paths"].values())
    assert operaciones >= 240


def test_login_con_clave_incorrecta_es_rechazado():
    r = pedir("POST", "/auth/login", {"email": ADMIN_EMAIL, "password": "incorrecta"})
    assert r.status_code == 401


def test_endpoint_protegido_sin_token():
    assert pedir("GET", "/programas/").status_code in (401, 403)


def test_token_invalido():
    r = pedir("GET", "/programas/", headers={"Authorization": "Bearer no-es-un-jwt"})
    assert r.status_code == 401


def test_usuario_actual(auth):
    r = pedir("GET", "/auth/me", headers=auth)
    assert r.status_code == 200
    assert r.json()["email"] == ADMIN_EMAIL


def test_listar_programas(auth):
    r = pedir("GET", "/programas/", headers=auth)
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_cabeceras_de_seguridad():
    r = pedir("GET", "/openapi.json")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
