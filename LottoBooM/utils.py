from zoneinfo import ZoneInfo
from datetime import datetime, date, timedelta

CUB = ZoneInfo("America/Havana")

# Override temporal confirmado: Cuba permanece en UTC-4 desde el 1-nov-2026
# hasta el 7-nov-2027 inclusive. Fuera de este intervalo manda tzdata/IANA.
_OVERRIDE_UTC4_DESDE = date(2026, 11, 1)
_OVERRIDE_UTC4_HASTA = date(2027, 11, 7)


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

    # No extender el override a fechas históricas anteriores a su inicio.
    if _OVERRIDE_UTC4_DESDE <= fecha_d <= _OVERRIDE_UTC4_HASTA:
        return True

    dt = datetime.combine(fecha_d, datetime.min.time()).replace(tzinfo=CUB)
    return dt.dst() != timedelta(0)
