import unittest
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from LottoBooM.utils import es_verano_cuba, nombre_dia_semana_es


class CubaTimezoneTests(unittest.TestCase):
    def test_historical_winter_is_not_overridden_to_summer(self):
        self.assertFalse(es_verano_cuba(date(2026, 1, 15)))
        self.assertFalse(es_verano_cuba(date(2025, 1, 15)))

    def test_historical_summer_uses_iana_rules(self):
        self.assertTrue(es_verano_cuba(date(2026, 7, 15)))

    def test_override_starts_on_2026_11_01(self):
        self.assertTrue(es_verano_cuba(date(2026, 11, 1)))

    def test_override_includes_its_last_day(self):
        self.assertTrue(es_verano_cuba(date(2027, 11, 7)))

    def test_dates_after_override_follow_iana(self):
        fecha = date(2027, 11, 8)
        dt = datetime.combine(fecha, time.min).replace(tzinfo=ZoneInfo("America/Havana"))
        expected = dt.dst() != None and dt.dst().total_seconds() != 0
        self.assertEqual(es_verano_cuba(fecha), expected)

    def test_datetime_input_uses_its_calendar_date(self):
        self.assertTrue(es_verano_cuba(datetime(2026, 11, 1, 12, 0)))

    def test_weekday_mapping_is_locale_independent_for_all_days(self):
        expected = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
        for weekday, name in enumerate(expected):
            with self.subTest(weekday=weekday):
                self.assertEqual(nombre_dia_semana_es(date(2026, 12, 21 + weekday)), name)


if __name__ == "__main__":
    unittest.main()
