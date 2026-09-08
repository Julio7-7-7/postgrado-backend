import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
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


@app.get("/")
def root():
    return {"message": "API Posgrado funcionando al 100 ✅"}