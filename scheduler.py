from datetime import date
from sqlalchemy import text
from apscheduler.schedulers.background import BackgroundScheduler
from database import SessionLocal, engine
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.historial_modulo import HistorialModulo
from routers._edition_state import actualizar_estado_edicion
from backups_service import ejecutar_backup_automatico, INTERVALO_HORAS

MOTIVO_AUTO_EN_CURSO = "Cambiado a estado en curso por fechas"
MOTIVO_AUTO_FINALIZADO = "Cambiado a estado finalizado por fecha de fin"

# Clave arbitraria para el advisory lock de Postgres — evita que el scheduler
# corra por duplicado cuando Uvicorn levanta varios workers (cada uno ejecuta
# su propio lifespan): solo el worker que logra el lock lo arranca. El lock
# vive atado a esta conexión dedicada mientras el proceso esté arriba.
_LOCK_KEY = 872_360_501
_lock_conn = None

scheduler = BackgroundScheduler()


def _soy_el_worker_que_corre_el_scheduler() -> bool:
    global _lock_conn
    _lock_conn = engine.connect()
    adquirido = _lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY}).scalar()
    _lock_conn.commit()
    if not adquirido:
        _lock_conn.close()
        _lock_conn = None
    return bool(adquirido)


def auto_actualizar_estados():
    db = SessionLocal()
    try:
        detalles = db.query(DetalleProgramaModulo).all()
        cambios = 0
        hoy = date.today()

        for d in detalles:
            if d.estado == "programado" and d.fecha_inicio and d.fecha_inicio <= hoy:
                d.estado = "en_curso"
                db.add(HistorialModulo(
                    id_detalle_programa_modulo=d.id_detalle_programa_modulo,
                    estado_anterior="programado",
                    estado_nuevo="en_curso",
                    motivo=MOTIVO_AUTO_EN_CURSO,
                    fecha_inicio_original=d.fecha_inicio,
                    fecha_fin_original=d.fecha_fin,
                ))
                cambios += 1

            elif d.estado == "reprogramado" and d.fecha_inicio and d.fecha_inicio <= hoy:
                d.estado = "en_curso"
                db.add(HistorialModulo(
                    id_detalle_programa_modulo=d.id_detalle_programa_modulo,
                    estado_anterior="reprogramado",
                    estado_nuevo="en_curso",
                    motivo=MOTIVO_AUTO_EN_CURSO,
                    fecha_inicio_original=d.fecha_inicio,
                    fecha_fin_original=d.fecha_fin,
                ))
                cambios += 1

            elif d.estado == "en_curso" and d.fecha_fin and d.fecha_fin < hoy:
                d.estado = "finalizado"
                db.add(HistorialModulo(
                    id_detalle_programa_modulo=d.id_detalle_programa_modulo,
                    estado_anterior="en_curso",
                    estado_nuevo="finalizado",
                    motivo=MOTIVO_AUTO_FINALIZADO,
                    fecha_inicio_original=d.fecha_inicio,
                    fecha_fin_original=d.fecha_fin,
                ))
                cambios += 1

        if cambios:
            db.commit()

        ediciones_ids = set(d.id_programa_version_edicion for d in detalles)
        for eid in ediciones_ids:
            actualizar_estado_edicion(eid, db)
        db.commit()

    except Exception as e:
        print(f"[scheduler] Error en auto_actualizar_estados: {e}")
    finally:
        db.close()


def iniciar():
    if not _soy_el_worker_que_corre_el_scheduler():
        return
    scheduler.add_job(
        auto_actualizar_estados,
        trigger="interval",
        hours=1,
        id="auto_estados_modulos",
        name="Auto actualizar estados de módulos según fechas",
        replace_existing=True,
    )
    scheduler.add_job(
        ejecutar_backup_automatico,
        trigger="interval",
        hours=INTERVALO_HORAS,
        id="auto_backup_db",
        name="Generar backup automático de base de datos y media",
        replace_existing=True,
    )
    scheduler.start()


def detener():
    if _lock_conn is None:
        return
    scheduler.shutdown(wait=False)
    _lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
    _lock_conn.close()
