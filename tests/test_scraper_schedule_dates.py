import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from scraper import calcular_fechas_esperadas_usa, fecha_operativa_cuba


class UsaDrawEligibilityTests(unittest.TestCase):
    def assert_future_draw_is_skipped(self, name, local_time):
        hour_text, ampm = name.rsplit(" ", 2)[-2:]
        hour, minute = (int(x) for x in hour_text.split(":")) if ":" in hour_text else (int(hour_text), 0)
        if ampm.upper() == "PM" and hour != 12:
            hour += 12
        elif ampm.upper() == "AM" and hour == 12:
            hour = 0
        draw_time = local_time.replace(hour=hour, minute=minute, second=0, microsecond=0)
        operational_day = fecha_operativa_cuba(draw_time)
        self.assertEqual(
            calcular_fechas_esperadas_usa(name, local_time, operational_day),
            (None, None),
        )

    def test_eastern_winter_future_draw_is_skipped(self):
        now = datetime(2026, 12, 22, 12, 0, tzinfo=ZoneInfo("America/New_York"))
        self.assert_future_draw_is_skipped("Florida 1:35 PM", now)

    def test_central_winter_future_draw_is_skipped(self):
        now = datetime(2026, 12, 22, 10, 0, tzinfo=ZoneInfo("America/Chicago"))
        self.assert_future_draw_is_skipped("Tennessee 10:20 AM", now)

    def test_eastern_summer_future_draw_is_skipped(self):
        now = datetime(2026, 7, 22, 13, 0, tzinfo=ZoneInfo("America/New_York"))
        self.assert_future_draw_is_skipped("Florida 1:35 PM", now)

    def test_late_night_draw_before_midnight_is_skipped(self):
        now = datetime(2026, 12, 22, 23, 30, tzinfo=ZoneInfo("America/New_York"))
        self.assert_future_draw_is_skipped("Georgia 11:34 PM", now)

    def test_draw_after_local_time_uses_current_local_date(self):
        now = datetime(2026, 12, 22, 13, 40, tzinfo=ZoneInfo("America/New_York"))
        operational_day = fecha_operativa_cuba(now)
        self.assertEqual(
            calcular_fechas_esperadas_usa("Florida 1:35 PM", now, operational_day),
            ("2026-12-22", operational_day),
        )


if __name__ == "__main__":
    unittest.main()
