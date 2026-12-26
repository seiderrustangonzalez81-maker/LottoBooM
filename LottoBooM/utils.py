from zoneinfo import ZoneInfo
from datetime import datetime, date, timedelta

CUB = ZoneInfo("America/Havana")

# Decisión temporal: Cuba mantiene UTC-4 desde el 1-nov-2026
# hasta el 7-nov-2027 inclusive. El intervalo tiene inicio y fin
# explícitos para no alterar retrospectivamente temporadas históricas.
_OVERRIDE_UTC4_DESDE = date(2026, 11, 1)
_OVERRIDE_UTC4_HASTA = date(2027, 11, 7)


def es_verano_cuba(fecha=None):
    """
    True si Cuba está en UTC-4 para la fecha consultada.
    El override extraordinario solo se aplica dentro del intervalo publicado.
    Fuera de él se consultan las reglas IANA America/Havana.
    Acepta date o datetime.
    """
    if fecha is None:
        fecha = datetime.now(CUB).date()

    fecha_d = fecha.date() if isinstance(fecha, datetime) else fecha
    if not isinstance(fecha_d, date):
        raise TypeError("fecha debe ser date o datetime")

    if _OVERRIDE_UTC4_DESDE <= fecha_d <= _OVERRIDE_UTC4_HASTA:
        return True

    instante_local = datetime.combine(fecha_d, datetime.min.time()).replace(tzinfo=CUB)
    return instante_local.dst() != timedelta(0)
