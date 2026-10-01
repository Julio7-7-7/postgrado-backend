from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os

ENV = os.getenv("APP_ENV", "local")
load_dotenv(".env.prod" if ENV == "production" else ".env")
DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL:
    DATABASE_URL = DATABASE_URL.strip()
if not DATABASE_URL:
    if ENV == "production":
        raise RuntimeError(
            "Falta la variable de entorno DATABASE_URL. "
            "En producción no se permite usar credenciales por defecto."
        )
    DATABASE_URL = "postgresql://julius:cambiar-esta-clave@localhost/postgrado"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()