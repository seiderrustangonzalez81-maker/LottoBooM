"""Pruebas unitarias de calendario y temporada de sorteos."""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace

from django.test import SimpleTestCase

from LottoBooM.utils import es_verano_cuba
from .utils import obtener_hora_desde_horarios, get_proximo_datetime_sorteo


class TemporadaCubaTests(SimpleTestCase):
    def test_override_cuba_tiene_inicio_y_fin_inclusivos(self):
        self.assertFalse(es_verano_cuba(date(2026, 10, 31)))
        self.assertTrue(es_verano_cuba(date(2026, 11, 1)))
        self.assertTrue(es_verano_cuba(date(2027, 11, 7)))
        self.assertFalse(es_verano_cuba(date(2027, 11, 8)))

    def test_fecha_historica_no_se_marca_como_verano_por_override(self):
        self.assertFalse(es_verano_cuba(date(2025, 11, 15)))


class CalendarioSorteosTests(SimpleTestCase):
    def test_dia_semana_no_depende_del_locale(self):
        sorteo = SimpleNamespace(horarios={
            "verano": {"lunes": "12:30", "martes": "13:30",
                       "miercoles": "14:30", "jueves": "15:30",
                       "viernes": "16:30", "sabado": "17:30",
                       "domingo": "18:30"}
        })
        lunes = date(2026, 6, 1)
        for offset, expected in enumerate(("12:30", "13:30", "14:30", "15:30",
                                           "16:30", "17:30", "18:30")):
            self.assertEqual(
                obtener_hora_desde_horarios(sorteo, lunes + timedelta(days=offset)),
                datetime.strptime(expected, "%H:%M").time(),
            )

    def test_horarios_vacios_devuelven_none(self):
        self.assertIsNone(obtener_hora_desde_horarios(SimpleNamespace(horarios={}), date(2026, 6, 1)))

    def test_proximo_sorteo_se_construye_en_hora_cuba(self):
        sorteo = SimpleNamespace(horarios={"verano": {"miercoles": "12:30"}})
        ahora = datetime(2026, 6, 3, 15, 0, tzinfo=dt_timezone.utc)
        salida, es_hoy = get_proximo_datetime_sorteo(sorteo, ahora)
        self.assertIsNotNone(salida)
        self.assertEqual(salida.utcoffset(), timedelta(hours=-4))
        self.assertTrue(es_hoy)
