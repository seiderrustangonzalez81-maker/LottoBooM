import unittest

from scraper import canonicalizar_nombre_sorteo, fusionar_historico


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

    def test_known_source_aliases_are_canonicalized(self):
        self.assertEqual(canonicalizar_nombre_sorteo("Anguilla 8AM"), "Anguila 8 AM")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quemaito Mayor"), "Quemaito")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quinielon Dia"), "Quinielón")


if __name__ == "__main__":
    unittest.main()
