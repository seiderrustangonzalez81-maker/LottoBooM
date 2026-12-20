import unittest

from scraper import (
    LOTTERYUSA_CARD_WAIT_MS,
    LOTTERYUSA_MAX_ATTEMPTS,
    LOTTERYUSA_NAVIGATION_TIMEOUT_MS,
    LOTTERYUSA_RETRY_DELAY_SECONDS,
    URLS_MULTI,
    canonicalizar_nombre_sorteo,
    fusionar_historico,
)


class ScraperHistoryTests(unittest.TestCase):
    def test_preserves_records_from_previous_operational_days(self):
        old = {"sorteo_nombre": "Florida 1:35 PM", "fecha": "2026-12-19", "pick3": "123"}
        today = {"sorteo_nombre": "Florida 1:35 PM", "fecha": "2026-12-20", "pick3": "456"}

        result = fusionar_historico([old], [today], "2026-12-20")

        self.assertEqual(len(result), 2)
        self.assertIn(old, result)
        self.assertIn(today, result)

    def test_canonical_aliases_merge_without_losing_existing_fields(self):
        historical = [
            {"sorteo_nombre": "El Quinielon Dia", "fecha": "2026-12-20", "pick3": "123"},
            {"sorteo_nombre": "Quinielón", "fecha": "2026-12-20", "pick4": "4567"},
        ]
        incoming = [{
            "sorteo_nombre": "Quinielón",
            "fecha": "2026-12-20",
            "pick3": "",
            "pick5": "98765",
        }]

        result = fusionar_historico(historical, incoming, "2026-12-20")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["sorteo_nombre"], "Quinielón")
        self.assertEqual(result[0]["pick3"], "123")
        self.assertEqual(result[0]["pick4"], "4567")
        self.assertEqual(result[0]["pick5"], "98765")

    def test_rejects_new_records_outside_current_operational_day(self):
        incoming = [
            {"sorteo_nombre": "Florida 1:35 PM", "fecha": "2026-12-19", "pick3": "123"},
            {"sorteo_nombre": "Florida 1:35 PM", "fecha": "2026-12-20", "pick3": "456"},
        ]

        result = fusionar_historico([], incoming, "2026-12-20")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["fecha"], "2026-12-20")


    def test_lotteryusa_navigation_budget_stays_below_fifteen_minutes(self):
        total_urls = sum(
            len(urls)
            for juegos in URLS_MULTI.values()
            for urls in juegos.values()
        )
        navigation_seconds = LOTTERYUSA_NAVIGATION_TIMEOUT_MS / 1000
        card_wait_seconds = LOTTERYUSA_CARD_WAIT_MS / 1000
        retry_seconds = LOTTERYUSA_RETRY_DELAY_SECONDS
        worst_case_seconds = (
            total_urls * LOTTERYUSA_MAX_ATTEMPTS
            * (navigation_seconds + card_wait_seconds)
            + total_urls * (LOTTERYUSA_MAX_ATTEMPTS - 1) * retry_seconds
        )

        self.assertEqual(total_urls, 30)
        self.assertLessEqual(worst_case_seconds, 15 * 60)

    def test_known_source_aliases_are_canonicalized(self):
        self.assertEqual(canonicalizar_nombre_sorteo("Anguilla 8AM"), "Anguila 8 AM")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quemaito Mayor"), "Quemaito")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quinielon Dia"), "Quinielón")


if __name__ == "__main__":
    unittest.main()
