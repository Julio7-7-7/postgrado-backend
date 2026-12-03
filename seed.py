import os
from database import SessionLocal
from permiso_dependencias import permisos_faltantes
from models import Rol, Permiso, RolesPermiso, ModalidadAcademica, Requisito, Usuario, UsuarioRol, Persona, Alumno, Docente, Administrativo, TipoPrograma, ModalidadRequisito
from models.tipo_descuento import TipoDescuento
from models.modalidad_tipo_descuento import ModalidadTipoDescuento
from models.tipo_descuento_requisito import TipoDescuentoRequisito
from models.modalidad_tipo_programa import ModalidadTipoPrograma
from passlib.context import CryptContext
from datetime import date

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
db = SessionLocal()


def get_or_create(model, defaults=None, **kwargs):
    instance = db.query(model).filter_by(**kwargs).first()
    if instance:
        return instance, False
    instance = model(**kwargs, **(defaults or {}))
    db.add(instance)
    db.commit()
    db.refresh(instance)
    return instance, True


# El sync debe resolver cada rol del mapa por su nombre canónico (clave del mapa)
# O por la etiqueta visible en BD (p.ej. "adm_academico" vs "Adm Académico").
# Sin esto, los roles con etiqueta en BD se quedan con permisos viejos y un seed
# nuevo duplicaría el rol con el nombre canónico (bug detectado 2026-09-25).
_ALIASES_ROL = {
    "adm_informatico": ["adm_informatico", "Administrativo Informático"],
    "adm_academico": ["adm_academico", "Administrativo Académico"],
    "adm_legal": ["adm_legal", "Administrativo Legal"],
    "adm_contable": ["adm_contable", "Administrativo Contable"],
    "adm_director": ["adm_director", "Director"],
    "adm_pasante": ["adm_pasante"],
    "docente": ["docente"],
    "alumno": ["alumno"],
}


def _resolver_rol(db_, nombre_canonico):
    for nombre in [nombre_canonico] + _ALIASES_ROL.get(nombre_canonico, []):
        rol = db_.query(Rol).filter(Rol.nombre == nombre).first()
        if rol:
            return rol
    return None


def _resolver_roles_todos(db_, nombre_canonico):
    # A diferencia de _resolver_rol (que devuelve el primero y alcanza para
    # crear perfiles/roles_data), el sync de permisos necesita TODAS las filas
    # que coincidan — una instalacion puede tener la fila canonica Y la
    # etiqueta legacy coexistiendo (duplicado real encontrado en produccion
    # 2026-11-19: "adm_informatico" id=9 y "Administrativo Informático" id=1
    # para la misma cuenta), y quedarse solo con la primera deja la otra sin
    # sincronizar para siempre.
    nombres = [nombre_canonico] + _ALIASES_ROL.get(nombre_canonico, [])
    roles = db_.query(Rol).filter(Rol.nombre.in_(nombres)).all()
    vistos = set()
    resultado = []
    for rol in roles:
        if rol.id_rol not in vistos:
            vistos.add(rol.id_rol)
            resultado.append(rol)
    return resultado


def seed():
    roles_data = {
        "adm_informatico": "Acceso total al sistema. Gestiona roles, usuarios y configuración.",
        "adm_academico": "Gestiona estudiantes y docentes: registro de alumnos, inscripciones y alta/edición de docentes.",
        "adm_legal": "Gestiona programas, ediciones, módulos, docentes, contrataciones y revisión documental.",
        "adm_contable": "Registra y consulta pagos de estudiantes. Acceso limitado a alumnos.",
        "adm_director": "Aprueba informes finales, supervisa el sistema.",
        "adm_pasante": "Apoya en revisión de documentación y consulta de alumnos.",
        "docente": "Sube notas, consulta horarios y módulos asignados.",
        "alumno": "Consulta su perfil, documentación, pagos y notas.",
    }

    permisos = [
        "dashboard.ver",

        "programas.ver", "programas.crear", "programas.editar", "programas.eliminar",
        "versiones.ver", "versiones.crear", "versiones.editar",
        "ediciones.ver", "ediciones.crear", "ediciones.editar", "ediciones.eliminar",
        "modulos.ver", "modulos.crear", "modulos.editar", "modulos.eliminar",
        "programacion_modulo.ver", "programacion_modulo.crear", "programacion_modulo.editar",
        "horarios.ver", "horarios.crear", "horarios.editar",

        "docentes.ver", "docentes.crear", "docentes.editar", "docentes.eliminar",
        "contrataciones.ver", "contrataciones.crear", "contrataciones.editar", "contrataciones.eliminar",

        "administrativos.ver", "administrativos.crear", "administrativos.editar",

        "alumnos.ver", "alumnos.crear", "alumnos.editar", "alumnos.retirar_administrativo",
        "alumnos.confirmar_inscripcion_beca",
        "solicitudes.aprobar",
        "documentos.revisar", "documentos.aprobar_inscripcion", "documentos.aprobar_beca",
        "becas.reactivar", "becas.anular",

        "pagos.ver", "pagos.registrar", "pagos.anular",
        "deuda.redistribuir",

        "tipos_programa.ver", "tipos_programa.crear", "tipos_programa.editar",
        "disposicion_horas.ver", "disposicion_horas.crear",
        "escala_calificacion.ver", "escala_calificacion.crear",
        "plazo_calificacion.ver", "plazo_calificacion.crear",
        "plazo_entrega_fisica.ver", "plazo_entrega_fisica.crear",
        "plazo_pago_modulo.ver", "plazo_pago_modulo.crear",
        "modalidades_academicas.ver", "modalidades_academicas.crear", "modalidades_academicas.editar",
        "carreras.ver", "carreras.crear", "carreras.editar",
        "requisitos.ver", "requisitos.crear", "requisitos.editar", "requisitos.eliminar",
        "tipos_descuento.ver", "tipos_descuento.crear", "tipos_descuento.editar", "tipos_descuento.eliminar",
        "tipos_solicitud.ver", "tipos_solicitud.crear", "tipos_solicitud.editar",

        "historial.ver",
        "notas.subir", "notas.ver", "notas.aprobar", "notas.recuperatorio",
        "informes_notas.gestionar", "certificados.gestionar", "compromisos_pago.gestionar",

        "reportes.ver", "reportes.generar",

        "backups.ver", "backups.crear", "backups.restaurar", "backups.eliminar",

        "carga_historica",

        "roles.gestionar",
        "usuarios.gestionar",
    ]

    # adm_informatico = "Acceso total al sistema" (ver roles_data arriba): el seed le
    # asigna TODOS los permisos sin excepción. En una BD recién sembrada (producción
    # fresca) esto evita que el rol quede con huecos silenciosos — pasó con
    # alumnos.ver/docentes.*/administrativos.ver, excluidos antes por una decisión de
    # acotar el alcance del informático a personas, pero eso dejaba una instalación
    # nueva con el "acceso total" incapaz de ver alumnos/docentes/administrativos.
    # Cada instalación que quiera acotar el alcance de este rol lo hace después,
    # a mano, sobre su propia base (ver roles.gestionar en el catálogo de Roles).
    permisos_acceso_total = list(permisos)

    roles_permisos_map = {
        "adm_informatico": permisos_acceso_total,

        # Tabla de casos de uso del usuario (Diagramas.xlsx, Proyecto de Grado):
        # el BLOQUE COMPLETO DE PROGRAMAS (Tipo de Programa, Programa, Versión,
        # Módulo, Edición, Programación Módulo, Horario Módulo, Disposición de
        # horas) + Gestionar Inscripción/Estudiante + Carrera + Control de
        # Documentación + Resumen académico + Informes/Certificados de notas
        # pertenecen a ADM ACAD (antes estaban en adm_legal — alineado acá al
        # 2026-09-25 a pedido del usuario).
        "adm_academico": [
            "dashboard.ver",
            "tipos_programa.ver", "tipos_programa.crear", "tipos_programa.editar",
            "programas.ver", "programas.crear", "programas.editar",
            "versiones.ver", "versiones.crear", "versiones.editar",
            "modulos.ver", "modulos.crear", "modulos.editar",
            "ediciones.ver", "ediciones.crear", "ediciones.editar",
            "programacion_modulo.ver", "programacion_modulo.crear", "programacion_modulo.editar",
            "horarios.ver", "horarios.crear", "horarios.editar",
            "disposicion_horas.ver", "disposicion_horas.crear",
            "escala_calificacion.ver", "escala_calificacion.crear",
            "plazo_calificacion.ver", "plazo_calificacion.crear",
            "plazo_entrega_fisica.ver", "plazo_entrega_fisica.crear",
            "plazo_pago_modulo.ver",
            "alumnos.ver", "alumnos.crear", "alumnos.editar",
            "carreras.ver", "carreras.crear", "carreras.editar",
            # El flujo de Inscripción/Incorporación lee Modalidad Académica y
            # Tipo de Descuento como referencia (selects), pero "Gestionar"
            # esos 2 catálogos es de Adm Legal en la tabla de casos de uso —
            # no hace falta modalidades_academicas.ver/tipos_descuento.ver
            # acá, esa lectura ya está abierta a cualquier logueado (ver
            # routers/academicos/modalidades.py y AGENTS.md). Hasta el
            # 2026-09-28 estuvieron acá como parche puntual para ese select.
            "documentos.revisar", "documentos.aprobar_inscripcion",
            "notas.ver",
            "informes_notas.gestionar", "certificados.gestionar", "compromisos_pago.gestionar",
            "historial.ver",
        ],

        # ADM LEGAL = Gestionar Administrativo + Gestionar Docente + Ruta
        # Documental (config por tipo-programa) + Contratación Docente +
        # Documentación (Requisito, Modalidad, Tipo Descuento, Tipo de Solicitud).
        # Nueva Contratación (contratacion-create.ts) lee Programa/Versión/
        # Edición/Tipo de Programa como referencia (cascada del formulario),
        # pero "Gestionar" esos catálogos no es de Adm Legal en la tabla de
        # casos de uso — no hace falta programas.ver/versiones.ver/
        # ediciones.ver/tipos_programa.ver acá, esa lectura ya está abierta a
        # cualquier logueado (ver routers/academicos/programas.py y AGENTS.md).
        "adm_legal": [
            "dashboard.ver",
            "administrativos.ver", "administrativos.crear", "administrativos.editar",
            "docentes.ver", "docentes.crear", "docentes.editar",
            "contrataciones.ver", "contrataciones.crear", "contrataciones.editar",
            "requisitos.ver", "requisitos.crear", "requisitos.editar",
            "modalidades_academicas.ver", "modalidades_academicas.crear", "modalidades_academicas.editar",
            "tipos_descuento.ver", "tipos_descuento.crear", "tipos_descuento.editar",
            "tipos_solicitud.ver", "tipos_solicitud.crear", "tipos_solicitud.editar",
            "historial.ver",
        ],

        "adm_contable": [
            "dashboard.ver",
            "pagos.ver", "pagos.registrar", "pagos.anular",
            "historial.ver",
            "documentos.revisar", "documentos.aprobar_beca",
            "becas.reactivar", "becas.anular",
            "plazo_pago_modulo.ver", "plazo_pago_modulo.crear",
            "deuda.redistribuir",
            # Informe Económico/Pagos leen Programa/Versión/Edición/Tipo de
            # Descuento/Carrera como referencia (selects, columnas), pero
            # "Gestionar" esos catálogos no es de Adm Contable en la tabla de
            # casos de uso — no hace falta programas.ver/versiones.ver/
            # ediciones.ver/tipos_descuento.ver/carreras.ver acá, esa lectura
            # ya está abierta a cualquier logueado (ver comentario en
            # routers/academicos/programas.py y AGENTS.md). Tenerlos acá solo
            # le agregaría botones de navbar que no le corresponden.
            # Mismo criterio para alumnos.ver/alumnos.editar (bug real
            # 2026-10-19): los 3 endpoints reales de pagos que leen datos de
            # alumno (resumen_ediciones, pagos_por_edicion, buscar_alumnos de
            # routers/pagos/matriz.py) solo exigen pagos.ver — nunca
            # alumnos.ver. Tenerlos acá no sumaba nada funcional y solo le
            # exponía en el navbar Admisión/Inscripción/Reincorporaciones/
            # Migraciones/Solicitudes, dominios ajenos a "Registra y consulta
            # pagos de estudiantes".
        ],

        "adm_director": [
            "dashboard.ver",
            "programas.ver",
            "versiones.ver",
            "ediciones.ver",
            "modulos.ver",
            "programacion_modulo.ver",
            "docentes.ver",
            "contrataciones.ver", "contrataciones.editar",
            "alumnos.ver", "alumnos.editar", "alumnos.retirar_administrativo",
            "alumnos.confirmar_inscripcion_beca",
            "solicitudes.aprobar",
            "pagos.ver",
            "documentos.revisar", "documentos.aprobar_inscripcion", "documentos.aprobar_beca",
            "notas.ver", "notas.aprobar", "notas.recuperatorio",
            "informes_notas.gestionar", "certificados.gestionar", "compromisos_pago.gestionar",
            "reportes.ver", "reportes.generar",
            "historial.ver",
            "modalidades_academicas.ver",
            "carreras.ver",
            "tipos_programa.ver",
            "disposicion_horas.ver",
            "escala_calificacion.ver",
            "plazo_calificacion.ver",
            "plazo_entrega_fisica.ver",
            "plazo_pago_modulo.ver",
            "requisitos.ver",
        ],

        "adm_pasante": [
            "dashboard.ver",
            "programas.ver",
            "versiones.ver",
            "ediciones.ver",
            "alumnos.ver",
            "documentos.revisar",
            "tipos_programa.ver",
            "requisitos.ver",
            "modalidades_academicas.ver",
            "carreras.ver",
            "tipos_descuento.ver",
            "historial.ver",
        ],

        "docente": [
            "modulos.ver",
            "programacion_modulo.ver",
            "horarios.ver",
            "notas.subir", "notas.ver",
        ],

        "alumno": [
            "dashboard.ver",
            "notas.ver",
            "programas.ver",
            "versiones.ver",
            "ediciones.ver",
            "modalidades_academicas.ver",
            "tipos_descuento.ver",
            "carreras.ver",
        ],
    }

    for nombre, desc in roles_data.items():
        rol = _resolver_rol(db, nombre)
        if rol is None:
            rol, created = get_or_create(Rol, defaults={"descripcion": desc}, nombre=nombre)
            print(f"  ✅ Rol {nombre}")
        else:
            print(f"  🔄 Rol {nombre} (BD: {rol.nombre})")

    for codigo in permisos:
        perm, created = get_or_create(
            Permiso,
            defaults={"descripcion": _descripcion_permiso(codigo)},
            codigo=codigo,
        )
        if created:
            print(f"  {'✅' if created else '🔄'} Permiso: {codigo}")

    # Sync autoritativo: cada rol del mapa queda EXACTAMENTE con su set de permisos
    # (agrega los faltantes y elimina los que sobran). Los roles que no están en el
    # mapa (p.ej. "Secretaria") no se tocan.
    for nombre_rol, permisos_rol in roles_permisos_map.items():
        roles_coincidentes = _resolver_roles_todos(db, nombre_rol)
        if not roles_coincidentes:
            continue
        codigos_objetivo = set(permisos_rol)
        for rol in roles_coincidentes:
            links_actuales = (
                db.query(Permiso, RolesPermiso)
                .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
                .filter(RolesPermiso.id_rol == rol.id_rol)
                .all()
            )
            for perm, link in links_actuales:
                if perm.codigo not in codigos_objetivo:
                    db.delete(link)
            db.commit()
            for codigo in permisos_rol:
                perm = db.query(Permiso).filter(Permiso.codigo == codigo).first()
                if perm:
                    exists = db.query(RolesPermiso).filter(
                        RolesPermiso.id_rol == rol.id_rol,
                        RolesPermiso.id_permiso == perm.id_permiso,
                    ).first()
                    if not exists:
                        db.add(RolesPermiso(id_rol=rol.id_rol, id_permiso=perm.id_permiso))
                        db.commit()
        nombres_bd = ", ".join(f"{r.nombre} (id={r.id_rol})" for r in roles_coincidentes)
        print(f"  ✅ Permisos sincronizados a: {nombre_rol} ({len(codigos_objetivo)} permisos) -> {nombres_bd}")

        huecos = permisos_faltantes(permisos_rol)
        for codigo, faltan in huecos.items():
            print(f"  ⚠ {nombre_rol} tiene '{codigo}' pero no {faltan}, que necesita para funcionar")

    # Verificación final: hace explícito y ruidoso cualquier gap entre la lista
    # de permisos del código y lo que efectivamente quedó en la BD. Esto existe
    # porque pasó en producción (2026-10-07): corrieron el seed y "permisos.ver"
    # seguía mostrando menos de los esperados — sin esto, la discrepancia era
    # invisible hasta que alguien pegaba contra un endpoint y recibía un 403.
    codigos_en_bd = {p.codigo for p in db.query(Permiso).all()}
    codigos_esperados = set(permisos)
    faltantes_en_bd = codigos_esperados - codigos_en_bd
    if faltantes_en_bd:
        print(f"  ❌ FALTAN {len(faltantes_en_bd)}/{len(codigos_esperados)} permisos en la BD tras sembrar: {sorted(faltantes_en_bd)}")
        print("     Esto NO debería pasar — revisar si el seed se está corriendo contra la BD/código correctos.")
    else:
        print(f"  ✅ Los {len(codigos_esperados)} permisos del código están en la BD.")

    modalidad_ed_continua = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.nombre_modalidad == "Educación Continua"
    ).first()
    if not modalidad_ed_continua:
        modalidad_ed_continua = ModalidadAcademica(
            nombre_modalidad="Educación Continua",
            descripcion="Modalidad de educación continua para programas de actualización y especialización",
            estado="activo",
        )
        db.add(modalidad_ed_continua)
        db.commit()
        db.refresh(modalidad_ed_continua)
        print(f"  ✅ Modalidad: {modalidad_ed_continua.nombre_modalidad}")
    else:
        print(f"  🔄 Modalidad: {modalidad_ed_continua.nombre_modalidad}")

    requisitos_data = [
        {"nombre": "Fotocopia de Carnet", "descripcion": "Fotocopia simple del carnet de identidad vigente"},
        {"nombre": "Boleta de GRL", "descripcion": "Boleta de pago del Gobierno Regional de La Paz"},
        {"nombre": "Avance Académico de la UAGRM", "descripcion": "Avance académico emitido por la Universidad Autónoma Gabriel René Moreno"},
        {"nombre": "Título de Profesional", "descripcion": "Copia del título profesional o certificado de otorgamiento de título"},
    ]
    requisitos_objs = {}
    for req in requisitos_data:
        existente = db.query(Requisito).filter(Requisito.nombre == req["nombre"]).first()
        if not existente:
            req_obj = Requisito(
                nombre=req["nombre"],
                descripcion=req["descripcion"],
                estado="activo",
            )
            db.add(req_obj)
            db.commit()
            db.refresh(req_obj)
            requisitos_objs[req["nombre"]] = req_obj
            print(f"    ✅ Requisito: {req['nombre']}")
        else:
            requisitos_objs[req["nombre"]] = existente
            print(f"    🔄 Requisito: {existente.nombre}")

    vinculos_ed_continua = [
        "Fotocopia de Carnet", "Boleta de GRL", "Avance Académico de la UAGRM"
    ]
    for nombre_req in vinculos_ed_continua:
        req_obj = requisitos_objs[nombre_req]
        vinculo = db.query(ModalidadRequisito).filter(
            ModalidadRequisito.id_modalidad_academica == modalidad_ed_continua.id_modalidad_academica,
            ModalidadRequisito.id_requisito == req_obj.id_requisito,
        ).first()
        if not vinculo:
            db.add(ModalidadRequisito(
                id_modalidad_academica=modalidad_ed_continua.id_modalidad_academica,
                id_requisito=req_obj.id_requisito,
            ))
            db.commit()
            print(f"    ✅ {nombre_req} → Educación Continua")
        else:
            print(f"    🔄 {nombre_req} → Educación Continua ya vinculado")

    modalidad_profesionales = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.nombre_modalidad == "Profesionales"
    ).first()
    if not modalidad_profesionales:
        modalidad_profesionales = ModalidadAcademica(
            nombre_modalidad="Profesionales",
            descripcion="Modalidad de formación profesional con título oficial",
            estado="activo",
        )
        db.add(modalidad_profesionales)
        db.commit()
        db.refresh(modalidad_profesionales)
        print(f"  ✅ Modalidad: {modalidad_profesionales.nombre_modalidad}")
    else:
        print(f"  🔄 Modalidad: {modalidad_profesionales.nombre_modalidad}")

    requisitos_prof = ["Avance Académico de la UAGRM", "Título de Profesional"]
    for nombre_req in requisitos_prof:
        req_obj = requisitos_objs[nombre_req]
        vinculo = db.query(ModalidadRequisito).filter(
            ModalidadRequisito.id_modalidad_academica == modalidad_profesionales.id_modalidad_academica,
            ModalidadRequisito.id_requisito == req_obj.id_requisito,
        ).first()
        if not vinculo:
            db.add(ModalidadRequisito(
                id_modalidad_academica=modalidad_profesionales.id_modalidad_academica,
                id_requisito=req_obj.id_requisito,
            ))
            db.commit()
            print(f"    ✅ {nombre_req} → Profesionales")
        else:
            print(f"    🔄 {nombre_req} → Profesionales ya vinculado")

    requisito_beca = db.query(Requisito).filter(
        Requisito.nombre == "Media Beca UAGRM"
    ).first()
    if not requisito_beca:
        requisito_beca = Requisito(
            nombre="Media Beca UAGRM",
            descripcion="Documento que acredita media beca de la Universidad Autónoma Gabriel René Moreno",
            estado="activo",
        )
        db.add(requisito_beca)
        db.commit()
        db.refresh(requisito_beca)
        print("  ✅ Requisito (descuento): Media Beca UAGRM")
    else:
        print("  🔄 Requisito (descuento): Media Beca UAGRM")

    tipos_programa_data = [
        {"nombre": "Diplomado", "duracion_minima_dias": 180},
        {"nombre": "Maestría", "duracion_minima_dias": 540},
        {"nombre": "Curso", "duracion_minima_dias": 90},
    ]
    tipos_programa = {}
    for tp_data in tipos_programa_data:
        tp = db.query(TipoPrograma).filter(TipoPrograma.nombre == tp_data["nombre"]).first()
        if not tp:
            tp = TipoPrograma(nombre=tp_data["nombre"], duracion_minima_dias=tp_data["duracion_minima_dias"], estado="activo")
            db.add(tp)
            db.commit()
            db.refresh(tp)
            print(f"  ✅ Tipo de programa: {tp.nombre}")
        else:
            print(f"  🔄 Tipo de programa: {tp.nombre}")
        tipos_programa[tp.nombre] = tp

    modalidades_programa = {
        "Diplomado": [modalidad_ed_continua, modalidad_profesionales],
        "Maestría": [modalidad_profesionales],
        "Curso": [modalidad_profesionales],
    }
    for nombre_tp, mods in modalidades_programa.items():
        tp = tipos_programa[nombre_tp]
        for mod in mods:
            vinculo = db.query(ModalidadTipoPrograma).filter(
                ModalidadTipoPrograma.id_tipo_programa == tp.id_tipo_programa,
                ModalidadTipoPrograma.id_modalidad_academica == mod.id_modalidad_academica,
            ).first()
            if not vinculo:
                db.add(ModalidadTipoPrograma(
                    id_tipo_programa=tp.id_tipo_programa,
                    id_modalidad_academica=mod.id_modalidad_academica,
                ))
                db.commit()
                print(f"  ✅ {nombre_tp} ↔ {mod.nombre_modalidad}")
            else:
                print(f"  🔄 {nombre_tp} ↔ {mod.nombre_modalidad} ya vinculado")

    descuento_beca = db.query(TipoDescuento).filter(
        TipoDescuento.nombre == "Beca 50%"
    ).first()
    if not descuento_beca:
        descuento_beca = TipoDescuento(
            nombre="Beca 50%",
            porcentaje=50.0,
            descripcion="Beca del 50% para estudiantes de Educación Continua. Uso único: el alumno puede reservarla para usarla cuando desee.",
            uso_unico=True,
            estado="activo",
        )
        db.add(descuento_beca)
        db.commit()
        db.refresh(descuento_beca)
        print("  ✅ Tipo descuento: Beca 50%")
    else:
        print("  🔄 Tipo descuento: Beca 50%")

    descuento_contado = db.query(TipoDescuento).filter(
        TipoDescuento.nombre == "Descuento 10% Pago al Contado"
    ).first()
    if not descuento_contado:
        descuento_contado = TipoDescuento(
            nombre="Descuento 10% Pago al Contado",
            porcentaje=10.0,
            descripcion="Descuento del 10% por pago al contado, aplica a todas las modalidades",
            estado="activo",
        )
        db.add(descuento_contado)
        db.commit()
        db.refresh(descuento_contado)
        print("  ✅ Tipo descuento: Descuento 10% Pago al Contado")
    else:
        print("  🔄 Tipo descuento: Descuento 10% Pago al Contado")

    vinculo = db.query(ModalidadTipoDescuento).filter(
        ModalidadTipoDescuento.id_modalidad_academica == modalidad_ed_continua.id_modalidad_academica,
        ModalidadTipoDescuento.id_tipo_descuento == descuento_beca.id_tipo_descuento,
    ).first()
    if not vinculo:
        db.add(ModalidadTipoDescuento(
            id_modalidad_academica=modalidad_ed_continua.id_modalidad_academica,
            id_tipo_descuento=descuento_beca.id_tipo_descuento,
        ))
        db.commit()
        print("  ✅ Beca 50% → Educación Continua")
    else:
        print("  🔄 Beca 50% → Educación Continua ya vinculado")

    vinculo2 = db.query(ModalidadTipoDescuento).filter(
        ModalidadTipoDescuento.id_modalidad_academica == modalidad_ed_continua.id_modalidad_academica,
        ModalidadTipoDescuento.id_tipo_descuento == descuento_contado.id_tipo_descuento,
    ).first()
    if not vinculo2:
        db.add(ModalidadTipoDescuento(
            id_modalidad_academica=modalidad_ed_continua.id_modalidad_academica,
            id_tipo_descuento=descuento_contado.id_tipo_descuento,
        ))
        db.commit()
        print("  ✅ Descuento 10% → Educación Continua")
    else:
        print("  🔄 Descuento 10% → Educación Continua ya vinculado")

    vinculo3 = db.query(ModalidadTipoDescuento).filter(
        ModalidadTipoDescuento.id_modalidad_academica == modalidad_profesionales.id_modalidad_academica,
        ModalidadTipoDescuento.id_tipo_descuento == descuento_contado.id_tipo_descuento,
    ).first()
    if not vinculo3:
        db.add(ModalidadTipoDescuento(
            id_modalidad_academica=modalidad_profesionales.id_modalidad_academica,
            id_tipo_descuento=descuento_contado.id_tipo_descuento,
        ))
        db.commit()
        print("  ✅ Descuento 10% → Profesionales")
    else:
        print("  🔄 Descuento 10% → Profesionales ya vinculado")

    vinculo_req = db.query(TipoDescuentoRequisito).filter(
        TipoDescuentoRequisito.id_tipo_descuento == descuento_beca.id_tipo_descuento,
        TipoDescuentoRequisito.id_requisito == requisito_beca.id_requisito,
    ).first()
    if not vinculo_req:
        db.add(TipoDescuentoRequisito(
            id_tipo_descuento=descuento_beca.id_tipo_descuento,
            id_requisito=requisito_beca.id_requisito,
        ))
        db.commit()
        print("  ✅ Beca 50% requiere: Media Beca UAGRM")
    else:
        print("  🔄 Beca 50% requiere: Media Beca UAGRM ya vinculado")

    email = os.getenv("SEED_ADMIN_EMAIL", "admin@ejemplo.com")
    password = pwd_context.hash(os.getenv("SEED_ADMIN_PASSWORD", "cambiar-esta-clave"))

    usuario = db.query(Usuario).filter(Usuario.email == email).first()
    if not usuario:
        usuario = Usuario(email=email, password_hash=password, activo=True)
        db.add(usuario)
        db.commit()
        db.refresh(usuario)
        print(f"  ✅ Usuario: {email}")
    else:
        print(f"  🔄 Usuario ya existe: {email}")

    persona_julio, _ = get_or_create(
        Persona,
        ci="12345678",
        defaults={
            "nombre": "Admin",
            "apellido": "Demo",
            "fecha_nacimiento": date(1995, 5, 15),
            "genero": "masculino",
            "expedido": "LP",
            "celular": "70000000",
            "correo": email,
            "direccion": "Calle Ficticia 123",
            "id_usuario": usuario.id_usuario,
        },
    )
    if not persona_julio.id_usuario:
        persona_julio.id_usuario = usuario.id_usuario
        db.commit()

    roles_usuario = {
        "adm_informatico": {
            "crear_perfil": lambda usr: get_or_create(
                Administrativo,
                id_persona=persona_julio.id_persona,
                defaults={"cargo": "Administrador Informático"},
            )
        },
        "docente": {
            "crear_perfil": lambda usr: get_or_create(
                Docente,
                id_persona=persona_julio.id_persona,
                defaults={"grado": "Lic.", "titulo": "Ingeniero de Sistemas"},
            )
        },
        "alumno": {
            "crear_perfil": lambda usr: get_or_create(
                Alumno,
                id_persona=persona_julio.id_persona,
            )
        },
    }

    for nombre_rol, cfg in roles_usuario.items():
        rol = _resolver_rol(db, nombre_rol)
        usuario_rol = db.query(UsuarioRol).filter(
            UsuarioRol.id_usuario == usuario.id_usuario,
            UsuarioRol.id_rol == rol.id_rol,
        ).first()
        if not usuario_rol:
            db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol.id_rol, rol_activo=(nombre_rol == "adm_informatico")))
            db.commit()
            print(f"  ✅ Rol asignado: {nombre_rol}")
        else:
            print(f"  🔄 Rol ya asignado: {nombre_rol}")

        cfg["crear_perfil"](usuario)
        print(f"  ✅ Perfil creado: {nombre_rol}")

    db.close()
    print("\nSeed completado: catálogos + roles/permisos + usuario único (Julio multi-rol).")


def _descripcion_permiso(codigo: str) -> str:
    descs = {
        "dashboard.ver": "Ver dashboard principal",
        "programas.ver": "Ver listado de programas",
        "programas.crear": "Crear nuevos programas",
        "programas.editar": "Editar programas existentes",
        "programas.eliminar": "Eliminar programas",
        "versiones.ver": "Ver versiones de programas",
        "versiones.crear": "Crear versiones de programas",
        "versiones.editar": "Editar versiones de programas (incluye marcar versión vigente)",
        "ediciones.ver": "Ver ediciones de programas",
        "ediciones.crear": "Crear nuevas ediciones",
        "ediciones.editar": "Editar ediciones existentes",
        "ediciones.eliminar": "Eliminar ediciones",
        "modulos.ver": "Ver módulos",
        "modulos.crear": "Crear módulos",
        "modulos.editar": "Editar módulos",
        "modulos.eliminar": "Eliminar módulos",
        "programacion_modulo.ver": "Ver la programación de módulos (en qué fecha arranca cada módulo)",
        "programacion_modulo.crear": "Crear la programación de módulos (fechas de inicio)",
        "programacion_modulo.editar": "Editar la programación de módulos (fechas, orden y estados)",
        "docentes.ver": "Ver listado de docentes",
        "docentes.crear": "Crear docentes",
        "docentes.editar": "Editar docentes",
        "docentes.eliminar": "Eliminar docentes",
        "administrativos.ver": "Ver listado de administrativos",
        "administrativos.crear": "Crear administrativos",
        "administrativos.editar": "Editar administrativos",
        "contrataciones.ver": "Ver contrataciones",
        "contrataciones.crear": "Crear contrataciones",
        "contrataciones.editar": "Editar contrataciones",
        "horarios.ver": "Ver horarios",
        "horarios.crear": "Crear horarios",
        "horarios.editar": "Editar horarios",
        "alumnos.ver": "Ver listado de alumnos",
        "alumnos.crear": "Crear alumnos",
        "alumnos.editar": "Editar alumnos",
        "alumnos.retirar_administrativo": "Retiro administrativo de un alumno (inscrito/incorporado/finalizado): anula la beca y rechaza documentos pendientes",
        "alumnos.confirmar_inscripcion_beca": "Confirmar o rechazar explícitamente la inscripción y la beca de un alumno (SCRUM-8)",
        "solicitudes.aprobar": "Aprobar o rechazar solicitudes académicas",
        "documentos.revisar": "Revisar documentos de alumnos",
        "documentos.aprobar_inscripcion": "Aprobar o rechazar documentos de inscripción",
        "documentos.aprobar_beca": "Aprobar o rechazar documentos de beca",
        "becas.reactivar": "Reactivar una beca perdida por reprobación de módulo (SCRUM-9)",
        "becas.anular": "Anular manualmente la beca de un alumno sin retirarlo del programa (SCRUM-9)",
        "deuda.redistribuir": "Redistribuir la deuda de alumnos retirados entre los activos de la edición (SCRUM-10)",
        "pagos.ver": "Ver registro de pagos",
        "pagos.registrar": "Registrar pagos",
        "pagos.anular": "Anular transacciones de pago (dar de baja)",
        "tipos_programa.ver": "Ver tipos de programa",
        "tipos_programa.crear": "Crear tipos de programa",
        "tipos_programa.editar": "Editar tipos de programa",
        "disposicion_horas.ver": "Ver disposición de horas por tipo de programa",
        "disposicion_horas.crear": "Crear disposición de horas por tipo de programa (activa la nueva, desactiva la anterior)",
        "escala_calificacion.ver": "Ver escala de calificación por tipo de programa",
        "escala_calificacion.crear": "Crear/activar escala de calificación por tipo de programa",
        "plazo_calificacion.ver": "Ver plazo de calificación por tipo de programa",
        "plazo_calificacion.crear": "Crear/activar plazo de calificación por tipo de programa (activa el nuevo, desactiva el anterior)",
        "plazo_entrega_fisica.ver": "Ver plazo de entrega de carpeta física por tipo de programa",
        "plazo_entrega_fisica.crear": "Crear/activar plazo de entrega de carpeta física por tipo de programa (activa el nuevo, desactiva el anterior)",
        "plazo_pago_modulo.ver": "Ver plazo de pago de la cuota de módulo por tipo de programa",
        "plazo_pago_modulo.crear": "Crear/activar plazo de pago de módulo por tipo de programa (activa el nuevo, desactiva el anterior)",
        "modalidades_academicas.ver": "Ver modalidades académicas",
        "modalidades_academicas.editar": "Editar modalidades académicas",
        "carreras.ver": "Ver carreras",
        "carreras.editar": "Editar carreras",
        "requisitos.ver": "Ver requisitos",
        "requisitos.crear": "Crear requisitos",
        "requisitos.editar": "Editar requisitos",
        "tipos_descuento.ver": "Ver tipos de descuento",
        "tipos_descuento.crear": "Crear tipos de descuento",
        "tipos_descuento.editar": "Editar tipos de descuento",
        "historial.ver": "Ver historial de cambios",
        "notas.subir": "Subir notas de módulos",
        "notas.ver": "Ver notas",
        "notas.aprobar": "Aprobar informe final de notas",
        "notas.recuperatorio": "Subir/editar notas de módulos vencidos (recuperatorio con comprobante)",
        "contrataciones.eliminar": "Eliminar (truncar) contrataciones",
        "tipos_solicitud.ver": "Ver tipos de solicitud",
        "tipos_solicitud.crear": "Crear tipos de solicitud",
        "tipos_solicitud.editar": "Editar tipos de solicitud",
        "informes_notas.gestionar": "Generar y gestionar informes de notas",
        "certificados.gestionar": "Generar certificados de notas",
        "compromisos_pago.gestionar": "Redactar y gestionar plantillas y documentos de compromiso de pago",
        "reportes.ver": "Consultar los reportes de gestión",
        "reportes.generar": "Generar e imprimir reportes de gestión",
        "backups.ver": "Consultar el historial de backups",
        "backups.crear": "Generar backups de la base de datos y archivos",
        "backups.restaurar": "Restaurar un backup (sobreescribe los datos)",
        "backups.eliminar": "Eliminar backups",
        "carga_historica": "Cargar datos de ediciones históricas (módulos, docentes, alumnos, notas y pagos)",
        "roles.gestionar": "Gestionar roles y permisos",
        "usuarios.gestionar": "Gestionar usuarios del sistema",
    }
    return descs.get(codigo, "")


if __name__ == "__main__":
    print("Sembrando datos...")
    seed()