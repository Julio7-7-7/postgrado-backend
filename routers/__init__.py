from routers.auth import login, permisos, postulacion
from routers.personas import alumnos as persona_alumnos
from routers.personas import docentes as persona_docentes
from routers.personas import administrativos as persona_administrativos
from routers.personas import usuarios, roles, persona
from routers.academicos import (
    programas, programa_version, programa_version_edicion,
    modulos, detalle_programa_modulo, horarios, modalidades,
    tipo_programa, tipo_descuento, requisitos, carreras,
    disposicion_horas, escala_calificacion, plazo_calificacion, plazo_entrega_fisica,
    plazo_pago_modulo,
)
from routers.inscripciones import (
    detalle_alumno, solicitudes, documentos,
    requisitos as solicitud_requisito,
    historial_modulo,
)
from routers.docentes import (
    contrataciones, documentos_control, tipo_programa_requisito,
)
from routers.notas import calificaciones, informes, certificados
from routers.pagos import matriz, transacciones, ordenes, redistribucion
from routers.compromisos_pago import plantillas as compromiso_pago_plantillas, documentos as compromiso_pago_documentos
from routers.reportes import reportes
from routers.sistema import backups
from routers import dashboard, media

all_routers = [
    # Auth
    login.router,
    permisos.router,
    postulacion.router,
    # Personas
    persona_alumnos.router,
    persona_docentes.router,
    persona_administrativos.router,
    usuarios.router,
    roles.router,
    persona.router,
    # Académicos
    tipo_programa.router,
    disposicion_horas.router,
    escala_calificacion.router,
    plazo_calificacion.router,
    plazo_entrega_fisica.router,
    plazo_pago_modulo.router,
    programas.router,
    programa_version.router,
    modulos.router,
    modalidades.router,
    carreras.router,
    programa_version_edicion.router,
    detalle_programa_modulo.router,
    horarios.router,
    tipo_descuento.router,
    requisitos.router,
    # Inscripciones
    detalle_alumno.router,
    documentos.router,
    solicitud_requisito.router,
    historial_modulo.router,
    solicitudes.router,
    # Docentes
    contrataciones.router,
    documentos_control.router,
    tipo_programa_requisito.router,
    # Notas
    calificaciones.router,
    informes.router,
    certificados.router,
    # Pagos
    matriz.router,
    redistribucion.router,
    transacciones.router,
    ordenes.router,
    compromiso_pago_plantillas.router,
    compromiso_pago_documentos.router,
    # Reportes
    reportes.router,
    # Sistema
    backups.router,
    # Media (archivos autenticados)
    media.router,
    # Dashboard
    dashboard.router,
]
