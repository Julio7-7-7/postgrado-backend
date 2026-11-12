from datetime import date
from enum import Enum
import math

EDAD_MINIMA_ANIOS = 12


def validar_edad_minima(fecha_nacimiento: date) -> date:
    hoy = date.today()
    edad = hoy.year - fecha_nacimiento.year - (
        (hoy.month, hoy.day) < (fecha_nacimiento.month, fecha_nacimiento.day)
    )
    if fecha_nacimiento > hoy:
        raise ValueError("La fecha de nacimiento no puede ser futura")
    if edad < EDAD_MINIMA_ANIOS:
        raise ValueError(f"Debe tener al menos {EDAD_MINIMA_ANIOS} años")
    return fecha_nacimiento


def validar_numero_registro(v: str | None) -> str | None:
    if v and not v.strip().isdigit():
        raise ValueError("El número de registro debe contener solo números")
    return v.strip() if v else v


class GeneroEnum(str, Enum):
    masculino = "masculino"
    femenino = "femenino"


class ExpedidoEnum(str, Enum):
    lp = "LP"
    cb = "CB"
    sc = "SC"
    ch = "CH"
    oru = "OR"
    pt = "PT"
    trj = "TJ"
    bn = "BN"
    pd = "PD"


class ModalidadEnum(str, Enum):
    presencial = "presencial"
    virtual = "virtual"
    semipresencial = "semipresencial"


class NotaCalificacion(str, Enum):
    ABANDONO = "abandono"
    INSUFICIENTE = "insuficiente"
    SUFICIENTE = "suficiente"
    BUENO = "bueno"
    DISTINGUIDO = "distinguido"
    SOBRESALIENTE = "sobresaliente"


class TipoConceptoEnum(str, Enum):
    cuota = "cuota"
    matricula = "matricula"
    tutoria = "tutoria"
    otros = "otros"


ESTADOS_CON_CALIFICACION = {"inscrito", "incorporado", "finalizado", "graduado"}


def clasificar_nota(nota: float) -> NotaCalificacion:
    if nota == 0:
        return NotaCalificacion.ABANDONO
    if nota <= 65:
        return NotaCalificacion.INSUFICIENTE
    if nota <= 70:
        return NotaCalificacion.SUFICIENTE
    if nota <= 80:
        return NotaCalificacion.BUENO
    if nota <= 90:
        return NotaCalificacion.DISTINGUIDO
    return NotaCalificacion.SOBRESALIENTE


def redondear_nota(nota: float) -> int:
    return math.floor(nota + 0.5)
