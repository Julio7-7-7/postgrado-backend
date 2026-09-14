import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from routers import all_routers
from fastapi.middleware.cors import CORSMiddleware
from routers.media import MEDIA_ROOT, router as media_router
from scheduler import iniciar, detener

ENV = os.getenv("APP_ENV", "local")
MEDIA_ROOT.mkdir(exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    iniciar()
    yield
    detener()


app = FastAPI(lifespan=lifespan)

allow_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:4200").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# /media: mount estático anónimo sirve las <img>/<a> locales sin token.
# No se incluye el router protegido /media para evitar que lo intercepte.
if ENV == "production":
    # Producción: /media solo por el endpoint autenticado (router protegido).
    # No se monta estático anónimo. Resto de routers igual.
    for router in all_routers:
        app.include_router(router)
else:
    # Local/dev: mount estático anónimo sirve /media (git pull funciona sin
    # config). NO se incluye el router protegido /media para evitar que lo
    # intercepte y exija token a las <img>/<a> locales.
    app.mount("/media", StaticFiles(directory=str(MEDIA_ROOT)), name="media")
    for router in all_routers:
        if router is not media_router:
            app.include_router(router)


_literal_routes: set[str] | None = None


def _rutas_literal() -> set[str]:
    global _literal_routes
    if _literal_routes is None:
        _literal_routes = {
            r.path for r in app.routes
            if getattr(r, "path", None) and "{" not in r.path
        }
    return _literal_routes


@app.middleware("http")
async def normalizar_slash(request: Request, call_next):
    """Evita el redirect 307 de Starlette (redirect_slashes por defecto).

    Las rutas de colección se registran con slash final (`/programas/`, ...);
    una llamada a la variante sin slash disparaba un 307 que rompe el CORS
    preflight en el navegador y a proxies estrictos. Se resuelve la variante
    internamente (sin redirect) para que ambas formas lleguen a la misma ruta.
    """
    path = request.scope["path"]
    rutas = _rutas_literal()
    if path in rutas:
        return await call_next(request)
    if path.endswith("/") and path[:-1] in rutas:
        request.scope["path"] = path[:-1]
    elif f"{path}/" in rutas:
        request.scope["path"] = f"{path}/"
    return await call_next(request)


@app.get("/")
def root():
    return {"message": "API Posgrado funcionando al 100 ✅"}