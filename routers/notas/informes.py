from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from dependencies import get_current_user, require_permiso
from models.informe_notas import InformeNotas
from models.certificado_notas import CertificadoNotas
from models.usuario import Usuario
from models.persona import Persona
from schemas.auth import UserResponse
from schemas.informe_notas import InformeNotasRequest
from routers.notas._builder_informes import (
    armar_contenido, resolver_edicion, calcular_elegibilidad, datos_certificado,
    contexto_certificados_batch, _es_educacion_continua,
)

router = APIRouter(
    prefix="/informes-notas",
    tags=["Informes de Notas"],
    dependencies=[Depends(get_current_user)],
)


def _serializar_informe(informe: InformeNotas, cert_count: int = 0) -> dict:
    return {
        "id_informe": informe.id_informe,
        "id_programa_version_edicion": informe.id_programa_version_edicion,
        "numero_tanda": informe.numero_tanda,
        "tipo": informe.tipo,
        "fecha_emision": str(informe.fecha_emision),
        "generado_at": informe.generado_at.isoformat() if informe.generado_at else None,
        "estado": informe.estado,
        "observaciones": informe.observaciones,
        "contenido": informe.contenido,
        "certificados_count": cert_count,
        "emitido_por": informe.emitido_por,
        "emitido_por_nombre": informe.emitido_por_nombre,
        "created_at": informe.created_at.isoformat() if informe.created_at else None,
        "updated_at": informe.updated_at.isoformat() if informe.updated_at else None,
    }


def _siguiente_tanda(db: Session, id_edicion: int) -> int:
    ultimo = db.query(func.max(InformeNotas.numero_tanda)).filter(
        InformeNotas.id_programa_version_edicion == id_edicion,
        InformeNotas.numero_tanda.isnot(None),
    ).scalar()
    return (ultimo or 0) + 1


def _certificados_por_informe(db: Session, id_informe: int) -> int:
    return db.query(CertificadoNotas).filter(
        CertificadoNotas.id_informe == id_informe
    ).count()


def _certificados_por_informe_batch(db: Session, ids_informe: list[int]) -> dict[int, int]:
    if not ids_informe:
        return {}
    return dict(
        db.query(CertificadoNotas.id_informe, func.count(CertificadoNotas.id_certificado))
        .filter(CertificadoNotas.id_informe.in_(ids_informe))
        .group_by(CertificadoNotas.id_informe)
        .all()
    )


def _nombre_usuario(db: Session, id_usuario: int) -> str | None:
    """Nombre y apellido de la persona asociada al usuario (administrativo, docente o alumno)."""
    usuario = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        return None
    for perfil in (usuario.administrativo, usuario.docente, usuario.alumno):
        if perfil:
            nombre = f"{perfil.apellido} {perfil.nombre}".strip()
            return nombre if nombre else None
    return None


def nombres_usuario_batch(db: Session, ids_usuario: set) -> dict:
    """Versión por lote de _nombre_usuario(): una sola consulta (con los 3
    perfiles precargados) para todos los ids, en vez de una consulta por id
    dentro de un loop — usar siempre que se serialice una LISTA (ej. varios
    certificados), nunca para un solo registro."""
    ids_usuario = {i for i in ids_usuario if i}
    if not ids_usuario:
        return {}
    # Usuario.administrativo/.docente/.alumno son @property (delegan a
    # Usuario.persona.*, ver models/usuario.py) — no son relationship, no se
    # pueden pasar a joinedload directo. Precargamos vía Usuario.persona.
    usuarios = db.query(Usuario).options(
        joinedload(Usuario.persona).joinedload(Persona.administrativo),
        joinedload(Usuario.persona).joinedload(Persona.docente),
        joinedload(Usuario.persona).joinedload(Persona.alumno),
    ).filter(Usuario.id_usuario.in_(ids_usuario)).all()
    resultado: dict = {}
    for usuario in usuarios:
        for perfil in (usuario.administrativo, usuario.docente, usuario.alumno):
            if perfil:
                nombre = f"{perfil.apellido} {perfil.nombre}".strip()
                resultado[usuario.id_usuario] = nombre if nombre else None
                break
    return resultado


@router.post("/", status_code=201)
def generar_informe(
    data: InformeNotasRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("informes_notas.gestionar")),
):
    contenido = armar_contenido(db, data)
    es_final = data.tipo == "final"

    numero_tanda = None
    if es_final:
        numero_tanda = _siguiente_tanda(db, data.id_programa_version_edicion)
        pve, _, _ = resolver_edicion(db, data.id_programa_version_edicion)
        if pve.estado != "finalizado":
            raise HTTPException(status_code=400, detail="Informe final: la edicion no esta finalizada")
        dpas = {d.id_alumno: d for d in _dpas_por_edicion(db, data.id_programa_version_edicion)}
        elegibles = _elegibles_final(db, data.id_programa_version_edicion, contenido, dpas)

    alumnos_ids = sorted({
        a["id_alumno"]
        for c in contenido["carreras"]
        for a in c["matriz_filas"]
    })

    emitido_por_nombre = _nombre_usuario(db, current_user.id_usuario)

    informe = InformeNotas(
        id_programa_version_edicion=data.id_programa_version_edicion,
        numero_tanda=numero_tanda,
        tipo=data.tipo,
        fecha_emision=date.today(),
        generado_at=datetime.now(timezone.utc),
        alumnos_ids=alumnos_ids,
        contenido=contenido,
        estado="enviado",
        emitido_por=current_user.id_usuario,
        emitido_por_nombre=emitido_por_nombre,
    )
    db.add(informe)
    db.flush()

    cert_count = 0
    if es_final:
        numero = _siguiente_numero_certificado(db, data.id_programa_version_edicion)
        now = datetime.now(timezone.utc)
        contexto = contexto_certificados_batch(db, data.id_programa_version_edicion, elegibles)
        for alumno_id in elegibles:
            db.add(CertificadoNotas(
                id_alumno=alumno_id,
                id_programa_version_edicion=data.id_programa_version_edicion,
                id_informe=informe.id_informe,
                fecha_emision=date.today(),
                datos=datos_certificado(db, data.id_programa_version_edicion, alumno_id, contexto=contexto),
                procedencia="informe",
                emitido_por=current_user.id_usuario,
                emitido_at=now,
                numero_certificado=numero,
                codigo=f"CERT-{pve.anio}-{numero:03d}",
                n_impresiones=0,
            ))
            numero += 1
            cert_count += 1

    db.commit()
    db.refresh(informe)
    return {**_serializar_informe(informe, cert_count), "contenido": informe.contenido}


def _dpas_por_edicion(db: Session, id_edicion: int):
    from models.detalle_programa_alumno import DetalleProgramaAlumno
    return db.query(DetalleProgramaAlumno).options(
        joinedload(DetalleProgramaAlumno.modalidad_academica),
        joinedload(DetalleProgramaAlumno.carrera),
    ).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == id_edicion
    ).all()


def _siguiente_numero_certificado(db: Session, id_edicion: int) -> int:
    ultimo = db.query(func.max(CertificadoNotas.numero_certificado)).filter(
        CertificadoNotas.id_programa_version_edicion == id_edicion,
        CertificadoNotas.numero_certificado.isnot(None),
    ).scalar()
    return (ultimo or 0) + 1


def _elegibles_final(db: Session, id_edicion: int, contenido: dict, dpas_map: dict) -> list[int]:
    """Alumnos que reciben certificado con el informe final (cruza la matriz congelada).

    Solo Educación Continua: los no-EC reciben su certificado por la vía individual.
    """
    dpas = [d for d in dpas_map.values()
            if d.estado in ("inscrito", "incorporado", "finalizado", "graduado")
            and _es_educacion_continua(d)]
    if not dpas:
        return []
    nota_map = {}
    for c in contenido["carreras"]:
        for f in c["matriz_filas"]:
            id_dpa = f["id_detalle_programa_alumno"]
            for id_dpm, nota in zip(
                [col["id_detalle_programa_modulo"] for col in c["matriz_columnas"]],
                f["notas"],
            ):
                if nota is not None:
                    nota_map[(id_dpa, id_dpm)] = nota
    id_dmps = []
    for c in contenido["carreras"]:
        for col in c["matriz_columnas"]:
            if col["id_detalle_programa_modulo"] not in id_dmps:
                id_dmps.append(col["id_detalle_programa_modulo"])
    eleg = calcular_elegibilidad(db, id_edicion, dpas, nota_map, id_dmps)
    return [d.id_alumno for d in dpas if eleg.get(d.id_detalle_programa_alumno, {}).get("elegible")]


@router.get("/por-edicion/{id_edicion}")
def informes_por_edicion(
    id_edicion: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("informes_notas.gestionar")),
):
    informes = db.query(InformeNotas).filter(
        InformeNotas.id_programa_version_edicion == id_edicion
    ).order_by(InformeNotas.generado_at.desc()).all()
    cert_counts = _certificados_por_informe_batch(db, [i.id_informe for i in informes])
    return [
        _serializar_informe(i, cert_counts.get(i.id_informe, 0))
        for i in informes
    ]


@router.get("/{id_informe}")
def obtener_informe(
    id_informe: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("informes_notas.gestionar")),
):
    informe = db.query(InformeNotas).filter(
        InformeNotas.id_informe == id_informe
    ).first()
    if not informe:
        raise HTTPException(status_code=404, detail="Informe no encontrado")
    return _serializar_informe(informe, _certificados_por_informe(db, id_informe))