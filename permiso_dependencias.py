"""
Dependencias declaradas entre permisos — solo para permisos de entidades
SENSIBLES (Alumnos, Pagos, Docentes, Contrataciones, Documentación) donde no
se puede simplemente abrir la lectura a cualquier usuario logueado como se
hizo con los catálogos no sensibles (Programas, Versiones, Ediciones, Tipos
de Programa, Modalidades Académicas, Tipos de Descuento, Carreras,
Requisitos — ver AGENTS.md y los comentarios en routers/academicos/).

Este módulo NUNCA agrega permisos por su cuenta — solo detecta huecos. Que
un caso de uso necesite leer X para funcionar no es motivo para que el rol
tenga automáticamente el botón de navbar de X: eso lo decide a propósito
quien edita el rol (a mano, en seed.py o en el formulario de Rol), nunca el
código solo. Ver el plan que originó esto para el razonamiento completo.

Hoy no hay ningún caso concreto pendiente — el dict arranca vacío. Se
declara acá el día que aparezca uno real, con el mismo formato:

    PERMISO_DEPENDENCIAS = {
        "contrataciones.crear": ["docentes.ver"],
    }
"""

# Permiso -> lista de permisos que necesita para funcionar de verdad.
PERMISO_DEPENDENCIAS: dict[str, list[str]] = {
    # vacío por ahora
}


def permisos_faltantes(codigos: list[str]) -> dict[str, list[str]]:
    """Para cada permiso en `codigos` que tenga dependencias declaradas y no
    cubiertas, devuelve {permiso: [dependencias faltantes]}. No agrega nada
    — solo informa; quien llama decide si completa el set a mano."""
    presentes = set(codigos)
    huecos: dict[str, list[str]] = {}
    for codigo in codigos:
        faltan = [d for d in PERMISO_DEPENDENCIAS.get(codigo, []) if d not in presentes]
        if faltan:
            huecos[codigo] = faltan
    return huecos
