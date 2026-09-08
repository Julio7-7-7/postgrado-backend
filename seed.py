from database import SessionLocal
from models import Rol, Permiso, RolesPermiso, Usuario, UsuarioRol, Administrativo
from passlib.context import CryptContext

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


def _crear_usuario_admin(email, password, ci, nombre, apellido):
    usuario = db.query(Usuario).filter(Usuario.email == email).first()
    if not usuario:
        usuario = Usuario(email=email, password_hash=pwd_context.hash(password), activo=True)
        db.add(usuario)
        db.commit()
        db.refresh(usuario)
        print(f"  ✅ Usuario: {email}")
    else:
        print(f"  🔄 Usuario ya existe: {email}")

    rol_admin = db.query(Rol).filter(Rol.nombre == "adm_informatico").first()
    vinculo = db.query(UsuarioRol).filter(
        UsuarioRol.id_usuario == usuario.id_usuario,
        UsuarioRol.id_rol == rol_admin.id_rol,
    ).first()
    if not vinculo:
        db.add(UsuarioRol(
            id_usuario=usuario.id_usuario,
            id_rol=rol_admin.id_rol,
            rol_activo=True,
        ))
        db.commit()
        print("  ✅ Role asignado: adm_informatico (acceso total)")
    else:
        print("  🔄 Role ya asignado: adm_informatico (acceso total)")

    get_or_create(
        Administrativo,
        id_usuario=usuario.id_usuario,
        defaults={
            "ci": ci,
            "nombre": nombre,
            "apellido": apellido,
            "cargo": "Administrador Informático",
            "correo": email,
            "celular": "70000000",
        },
    )
    print(f"  ✅ Perfil administrativo: {nombre} {apellido}")


def seed():
    roles_data = {
        "adm_informatico": "Acceso total al sistema. Gestiona roles, usuarios y configuración.",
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
        "ediciones.ver", "ediciones.crear", "ediciones.editar", "ediciones.eliminar",
        "modulos.ver", "modulos.crear", "modulos.editar", "modulos.eliminar",
        "horarios.ver", "horarios.crear", "horarios.editar",

        "docentes.ver", "docentes.crear", "docentes.editar", "docentes.eliminar",
        "contrataciones.ver", "contrataciones.crear", "contrataciones.editar", "contrataciones.eliminar",

        "alumnos.ver", "alumnos.crear", "alumnos.editar",
        "solicitudes.aprobar",
        "documentos.revisar", "documentos.aprobar",

        "pagos.ver", "pagos.registrar", "pagos.anular",

        "tipos_programa.ver", "tipos_programa.crear", "tipos_programa.editar",
        "modalidades_academicas.ver", "modalidades_academicas.crear", "modalidades_academicas.editar",
        "carreras.ver", "carreras.crear", "carreras.editar",
        "requisitos.ver", "requisitos.crear", "requisitos.editar", "requisitos.eliminar",
        "tipos_descuento.ver", "tipos_descuento.crear", "tipos_descuento.editar", "tipos_descuento.eliminar",
        "tipos_solicitud.ver", "tipos_solicitud.crear", "tipos_solicitud.editar",

        "historial.ver",
        "notas.subir", "notas.ver", "notas.aprobar",
        "informes_notas.gestionar", "certificados.gestionar",

        "reportes.ver", "reportes.generar",

        "backups.ver", "backups.crear", "backups.restaurar", "backups.eliminar",

        "roles.gestionar",
        "usuarios.gestionar",
    ]

    roles_permisos_map = {
        "adm_informatico": permisos,

        "adm_legal": [
            "dashboard.ver",
            "programas.ver", "programas.crear", "programas.editar", "programas.eliminar",
            "ediciones.ver", "ediciones.crear", "ediciones.editar", "ediciones.eliminar",
            "modulos.ver", "modulos.crear", "modulos.editar", "modulos.eliminar",
            "horarios.ver", "horarios.crear", "horarios.editar",
            "docentes.ver",
            "contrataciones.ver", "contrataciones.crear", "contrataciones.editar", "contrataciones.eliminar",
            "alumnos.ver",
            "documentos.revisar", "documentos.aprobar",
            "tipos_programa.ver", "tipos_programa.crear", "tipos_programa.editar",
            "modalidades_academicas.ver", "modalidades_academicas.crear", "modalidades_academicas.editar",
            "carreras.ver", "carreras.crear", "carreras.editar",
            "requisitos.ver", "requisitos.crear", "requisitos.editar", "requisitos.eliminar",
            "tipos_descuento.ver", "tipos_descuento.crear", "tipos_descuento.editar", "tipos_descuento.eliminar",
            "tipos_solicitud.ver", "tipos_solicitud.crear", "tipos_solicitud.editar",
            "historial.ver",
        ],

        "adm_contable": [
            "dashboard.ver",
            "alumnos.ver", "alumnos.editar",
            "pagos.ver", "pagos.registrar", "pagos.anular",
            "ediciones.ver",
            "tipos_descuento.ver",
            "carreras.ver",
            "historial.ver",
        ],

        "adm_director": [
            "dashboard.ver",
            "programas.ver",
            "ediciones.ver",
            "modulos.ver",
            "docentes.ver",
            "contrataciones.ver", "contrataciones.editar",
            "alumnos.ver", "alumnos.editar",
            "solicitudes.aprobar",
            "pagos.ver",
            "documentos.revisar", "documentos.aprobar",
            "notas.ver", "notas.aprobar",
            "informes_notas.gestionar", "certificados.gestionar",
            "reportes.ver", "reportes.generar",
            "historial.ver",
            "modalidades_academicas.ver",
            "carreras.ver",
            "tipos_programa.ver",
            "requisitos.ver",
        ],

        "adm_pasante": [
            "dashboard.ver",
            "programas.ver",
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
            "horarios.ver",
            "notas.subir", "notas.ver",
        ],

        "alumno": [
            "dashboard.ver",
            "alumnos.ver",
            "notas.ver",
            "programas.ver",
            "ediciones.ver",
            "modalidades_academicas.ver",
            "tipos_descuento.ver",
            "carreras.ver",
        ],
    }

    for nombre, desc in roles_data.items():
        rol, created = get_or_create(Rol, nombre=nombre, descripcion=desc)
        print(f"  {'✅' if created else '🔄'} Rol {nombre}")

    for codigo in permisos:
        perm, created = get_or_create(
            Permiso,
            codigo=codigo,
            descripcion=_descripcion_permiso(codigo),
        )
        if created:
            print(f"  {'✅' if created else '🔄'} Permiso: {codigo}")

    for nombre_rol, permisos_rol in roles_permisos_map.items():
        rol = db.query(Rol).filter(Rol.nombre == nombre_rol).first()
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
        print(f"  ✅ Permisos asignados a: {nombre_rol}")

    # Reconciliación: el rol legacy "Adm Informatico" (acceso total) debe tener
    # el mismo set de permisos que "adm_informatico" (no-op en BD recién creadas).
    for nombre_rol_legacy in ("Adm Informatico",):
        rol_legacy = db.query(Rol).filter(Rol.nombre == nombre_rol_legacy).first()
        if rol_legacy:
            for codigo in permisos:
                perm = db.query(Permiso).filter(Permiso.codigo == codigo).first()
                if not perm:
                    continue
                exists = db.query(RolesPermiso).filter(
                    RolesPermiso.id_rol == rol_legacy.id_rol,
                    RolesPermiso.id_permiso == perm.id_permiso,
                ).first()
                if not exists:
                    db.add(RolesPermiso(id_rol=rol_legacy.id_rol, id_permiso=perm.id_permiso))
                    db.commit()
            print(f"  ✅ Permisos sincronizados a rol legacy: {nombre_rol_legacy}")

    _crear_usuario_admin(
        email="julio.toledo2030@gmail.com",
        password="cambiar-esta-clave",
        ci="12345678",
        nombre="Julio",
        apellido="Toledo",
    )
    _crear_usuario_admin(
        email="admin2@ejemplo.com",
        password="admin",
        ci="88888888",
        nombre="Benjamin",
        apellido="Vaca",
    )

    db.close()
    print("\nSeed completado: roles + permisos + admins (Julio y Benjamin). El resto queda vacío para configurar en la oficina.")


def _descripcion_permiso(codigo: str) -> str:
    descs = {
        "dashboard.ver": "Ver dashboard principal",
        "programas.ver": "Ver listado de programas",
        "programas.crear": "Crear nuevos programas",
        "programas.editar": "Editar programas existentes",
        "programas.eliminar": "Eliminar programas",
        "ediciones.ver": "Ver ediciones de programas",
        "ediciones.crear": "Crear nuevas ediciones",
        "ediciones.editar": "Editar ediciones existentes",
        "ediciones.eliminar": "Eliminar ediciones",
        "modulos.ver": "Ver módulos",
        "modulos.crear": "Crear módulos",
        "modulos.editar": "Editar módulos",
        "modulos.eliminar": "Eliminar módulos",
        "docentes.ver": "Ver listado de docentes",
        "docentes.crear": "Crear docentes",
        "docentes.editar": "Editar docentes",
        "docentes.eliminar": "Eliminar docentes",
        "contrataciones.ver": "Ver contrataciones",
        "contrataciones.crear": "Crear contrataciones",
        "contrataciones.editar": "Editar contrataciones",
        "horarios.ver": "Ver horarios",
        "horarios.crear": "Crear horarios",
        "horarios.editar": "Editar horarios",
        "alumnos.ver": "Ver listado de alumnos",
        "alumnos.crear": "Crear alumnos",
        "alumnos.editar": "Editar alumnos",
        "solicitudes.aprobar": "Aprobar o rechazar solicitudes académicas",
        "documentos.revisar": "Revisar documentos de alumnos",
        "documentos.aprobar": "Aprobar o rechazar documentos",
        "pagos.ver": "Ver registro de pagos",
        "pagos.registrar": "Registrar pagos",
        "pagos.anular": "Anular transacciones de pago (dar de baja)",
        "tipos_programa.ver": "Ver tipos de programa",
        "tipos_programa.crear": "Crear tipos de programa",
        "tipos_programa.editar": "Editar tipos de programa",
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
        "contrataciones.eliminar": "Eliminar (truncar) contrataciones",
        "tipos_solicitud.ver": "Ver tipos de solicitud",
        "tipos_solicitud.crear": "Crear tipos de solicitud",
        "tipos_solicitud.editar": "Editar tipos de solicitud",
        "informes_notas.gestionar": "Generar y gestionar informes de notas",
        "certificados.gestionar": "Generar certificados de notas",
        "reportes.ver": "Consultar los reportes de gestión",
        "reportes.generar": "Generar e imprimir reportes de gestión",
        "backups.ver": "Consultar el historial de backups",
        "backups.crear": "Generar backups de la base de datos y archivos",
        "backups.restaurar": "Restaurar un backup (sobreescribe los datos)",
        "backups.eliminar": "Eliminar backups",
        "roles.gestionar": "Gestionar roles y permisos",
        "usuarios.gestionar": "Gestionar usuarios del sistema",
    }
    return descs.get(codigo, "")


if __name__ == "__main__":
    print("Sembrando datos...")
    seed()