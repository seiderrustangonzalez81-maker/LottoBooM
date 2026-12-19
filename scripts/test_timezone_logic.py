"""Pruebas de límites del override horario temporal de Cuba."""
import unittest
from datetime import date, datetime

from LottoBooM.utils import es_verano_cuba


class CubaSeasonWindowTests(unittest.TestCase):
    def test_historical_winter_is_not_overridden(self):
        self.assertFalse(es_verano_cuba(date(2025, 1, 15)))
        self.assertFalse(es_verano_cuba(date(2026, 1, 15)))

    def test_override_starts_on_explicit_start_date(self):
        self.assertTrue(es_verano_cuba(date(2026, 11, 1)))
        self.assertTrue(es_verano_cuba(datetime(2026, 11, 1, 12, 0)))

    def test_override_includes_last_day(self):
        self.assertTrue(es_verano_cuba(date(2027, 11, 7)))

    def test_after_override_uses_iana_rules(self):
        # En 2027-11-08 la regla normal de America/Havana vuelve a gobernar.
        self.assertFalse(es_verano_cuba(date(2027, 11, 8)))


if __name__ == "__main__":
    unittest.main()
