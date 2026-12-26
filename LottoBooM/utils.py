from zoneinfo import ZoneInfo
from datetime import datetime, date, timedelta

CUB = ZoneInfo("America/Havana")

# Override temporal confirmado para Cuba: UTC-4 desde 2026-11-01
# hasta 2027-11-07 inclusive. Fuera de esta ventana se consulta tzdb/IANA.
_OVERRIDE_UTC4_DESDE = date(2026, 11, 1)
_OVERRIDE_UTC4_HASTA = date(2027, 11, 7)

_DIAS_SEMANA_ES = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")


def nombre_dia_semana_es(fecha):
    """Nombre español del día usando weekday(), sin depender del locale del runtime."""
    return _DIAS_SEMANA_ES[fecha.weekday()]


def es_verano_cuba(fecha=None):
    """
    True si Cuba está en horario de verano (UTC-4).
    Acepta date o datetime.
    """
    if fecha is None:
        fecha = date.today()

    if isinstance(fecha, datetime):
        fecha_d = fecha.date()
    else:
        fecha_d = fecha

    # Aplicar el override solo dentro de la ventana confirmada; no reescribir
    # el historial anterior al 2026-11-01 ni extenderlo después del 2027-11-07.
    if _OVERRIDE_UTC4_DESDE <= fecha_d <= _OVERRIDE_UTC4_HASTA:
        return True

    dt = datetime.combine(fecha_d, datetime.min.time()).replace(tzinfo=CUB)
    return dt.dst() != timedelta(0)
