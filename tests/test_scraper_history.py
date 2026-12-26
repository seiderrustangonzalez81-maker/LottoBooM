import unittest
from contextlib import redirect_stdout
from io import StringIO

from scraper import (
    LOTTERYUSA_CARD_WAIT_MS,
    LOTTERYUSA_MAX_ATTEMPTS,
    LOTTERYUSA_NAVIGATION_TIMEOUT_MS,
    LOTTERYUSA_RETRY_DELAY_SECONDS,
    URLS_MULTI,
    canonicalizar_nombre_sorteo,
    extraer_fecha_resultado_enloteria,
    extraer_resultados_florida_pdf_texto,
    extraer_resultados_texas_html,
    extraer_resultados_nj_html,
    extraer_resultados_tennessee_html,
    extraer_resultados_ny_json,
    extraer_resultados_georgia_html,
    extraer_resultados_king_html,
    extraer_resultados_anguilla_html,
    extraer_resultado_haiti_api,
    extraer_resultados_lotedom_api,
    extraer_resultado_reciente_enloteria,
    fusionar_historico,
    informar_cobertura,
)


class ScraperHistoryTests(unittest.TestCase):
    def test_preserves_records_from_previous_operational_days(self):
        old = {"sorteo_nombre": "Florida 1:30 PM", "fecha": "2026-12-19", "pick3": "123"}
        today = {"sorteo_nombre": "Florida 1:30 PM", "fecha": "2026-12-20", "pick3": "456"}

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


    def test_legacy_florida_result_merges_into_corrected_draw_without_losing_fields(self):
        historical = [{"sorteo_nombre": "Florida 1:35 PM", "fecha": "2026-12-20", "pick3": "123"}]
        incoming = [{"sorteo_nombre": "Florida 1:30 PM", "fecha": "2026-12-20", "pick4": "4567"}]
        result = fusionar_historico(historical, incoming, "2026-12-20")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["sorteo_nombre"], "Florida 1:30 PM")
        self.assertEqual(result[0]["pick3"], "123")
        self.assertEqual(result[0]["pick4"], "4567")

    def test_rejects_new_records_outside_current_operational_day(self):
        incoming = [
            {"sorteo_nombre": "Florida 1:30 PM", "fecha": "2026-12-19", "pick3": "123"},
            {"sorteo_nombre": "Florida 1:30 PM", "fecha": "2026-12-20", "pick3": "456"},
        ]

        result = fusionar_historico([], incoming, "2026-12-20")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["fecha"], "2026-12-20")


    def test_extracts_georgia_cash3_and_cash4_from_official_draw_labels(self):
        cash3 = """
        LAST DRAW RESULTS
        Night (12/19/2026) 3 4 4
        Midday (12/20/2026) 8 0 7
        Evening (12/20/2026) 6 9 2
        """
        cash4 = """
        LAST DRAW RESULTS
        Night (12/19/2026) 1 2 3 4
        Midday (12/20/2026) 0 0 7 8
        Evening (12/20/2026) 6 9 2 1
        """

        self.assertEqual(
            extraer_resultados_georgia_html(cash3, 3)["Midday"],
            {"fecha_local": "2026-12-20", "numeros": "807"},
        )
        self.assertEqual(
            extraer_resultados_georgia_html(cash4, 4)["Evening"],
            {"fecha_local": "2026-12-20", "numeros": "6921"},
        )


    def test_georgia_official_times_are_canonicalized(self):
        self.assertEqual(canonicalizar_nombre_sorteo("Georgia 12:29 PM"), "Georgia 12:30 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Georgia 6:59 PM"), "Georgia 7 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Georgia 11:34 PM"), "Georgia 11:40 PM")


    def test_haiti_bolet_api_maps_official_time_and_traditional_positions(self):
        payload = {
            "statusCode": 200,
            "data": {
                "date": "2026-12-20T00:00:00.000Z",
                "name_sorteo": "HAITI BOLET 18:30",
                "numeros_ganadores": {"tradicional": ["76", "23", "94"]},
            },
        }
        rows = extraer_resultado_haiti_api(payload, "2026-12-20")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sorteo_nombre"], "Haití 6")
        self.assertEqual(
            (rows[0]["fijo"], rows[0]["corrido_1"], rows[0]["corrido_2"]),
            ("76", "23", "94"),
        )

    def test_haiti_bolet_api_rejects_stale_or_unknown_draws(self):
        payload = {
            "statusCode": 200,
            "data": {
                "date": "2026-12-19T00:00:00.000Z",
                "name_sorteo": "HAITI BOLET 18:30",
                "numeros_ganadores": {"tradicional": ["76", "23", "94"]},
            },
        }
        self.assertEqual(extraer_resultado_haiti_api(payload, "2026-12-20"), [])
        payload["data"]["date"] = "2026-12-20T00:00:00.000Z"
        payload["data"]["name_sorteo"] = "HAITI BOLET 20:30"
        self.assertEqual(extraer_resultado_haiti_api(payload, "2026-12-20"), [])

    def test_lotedom_api_selects_only_catalogued_midday_quiniela(self):
        payload = {
            "presentacion_lotedom": [
                {
                    "fecha": "2026-12-20", "hora_sorteo": "12:00:00",
                    "juego_nombre": "QUINIELA", "loteria_nombre": "LOTEDOM",
                    "resultado": "70 97 99",
                },
                {
                    "fecha": "2026-12-20", "hora_sorteo": "22:00:00",
                    "juego_nombre": "QUINIELA", "loteria_nombre": "LOTEDOM",
                    "resultado": "42 97 67",
                },
                {
                    "fecha": "2026-12-20", "hora_sorteo": "12:00:00",
                    "juego_nombre": "SP LTD QUEMAITO", "loteria_nombre": "LOTEDOM",
                    "resultado": "70 97 99 68",
                },
            ]
        }
        rows = extraer_resultados_lotedom_api(payload, "2026-12-20")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sorteo_nombre"], "Lotedom")
        self.assertEqual(
            (rows[0]["fijo"], rows[0]["corrido_1"], rows[0]["corrido_2"]),
            ("70", "97", "99"),
        )

    def test_lotedom_api_rejects_stale_or_ambiguous_data(self):
        payload = {
            "presentacion_lotedom": [{
                "fecha": "2026-12-19", "hora_sorteo": "12:00:00",
                "juego_nombre": "QUINIELA", "loteria_nombre": "LOTEDOM",
                "resultado": "70 97 99",
            }]
        }
        self.assertEqual(extraer_resultados_lotedom_api(payload, "2026-12-20"), [])

    def test_anguilla_official_parser_reads_published_hours_and_ignores_pale(self):
        html = """
        <main>
          <h2>Quiniela</h2>
          <p>Draw 9:00PM. 20/12/2026</p>
          <p>FIRST 12 SECOND 34 THIRD 56</p>
          <p>9:00AM 20/12/2026 01 02 03</p>
          <h2>Anguilla Pale</h2>
          <p>Draw 9:00PM. 20/12/2026</p>
          <p>FIRST 1234 SECOND 5678 THIRD 9012 FOURTH 3456</p>
          <p>9:00AM 20/12/2026 1111 2222 3333 4444</p>
        </main>
        """
        rows = extraer_resultados_anguilla_html(html, "2026-12-20")
        by_name = {row["sorteo_nombre"]: row for row in rows}
        self.assertEqual(set(by_name), {"Anguila 9 AM", "Anguila 9 PM"})
        self.assertEqual(
            (by_name["Anguila 9 AM"]["fijo"],
             by_name["Anguila 9 AM"]["corrido_1"],
             by_name["Anguila 9 AM"]["corrido_2"]),
            ("01", "02", "03"),
        )
        self.assertEqual(by_name["Anguila 9 PM"]["fijo"], "12")
        self.assertEqual(by_name["Anguila 9 PM"]["corrido_2"], "56")

    def test_anguilla_official_parser_rejects_stale_dates(self):
        html = """
        <main><h2>Quiniela</h2>
        <p>Draw 10:00PM. 19/12/2026</p>
        <p>FIRST 12 SECOND 34 THIRD 56</p></main>
        """
        self.assertEqual(extraer_resultados_anguilla_html(html, "2026-12-20"), [])

    def test_king_official_parser_combines_quiniela_positions_and_pick3(self):
        html = """
        <main>
          <h2>Quiniela SXM</h2>
          <h3>Medio día</h3>
          <p>18 1.ER PREMIO 59 2.º PREMIO 43 3.ER PREMIO</p>
          <p>jueves 17 diciembre 2026</p>
          <h3>Noche</h3>
          <p>57 1.ER PREMIO 39 2.º PREMIO 54 3.ER PREMIO</p>
          <p>jueves 17 diciembre 2026</p>
          <h2>SXM Pick 3 &amp; Pick 4</h2>
          <h3>Medio día</h3>
          <p>318 PICK 3 5943 PICK 4</p>
          <p>jueves 17 diciembre 2026</p>
          <h3>Noche</h3>
          <p>257 PICK 3 3954 PICK 4</p>
          <p>jueves 17 diciembre 2026</p>
        </main>
        """
        rows = extraer_resultados_king_html(html, "2026-12-17")
        self.assertEqual(
            [
                (row["sorteo_nombre"], row["pick3"], row["fijo"],
                 row["corrido_1"], row["corrido_2"])
                for row in rows
            ],
            [
                ("King Lottery Día", "318", "18", "59", "43"),
                ("King Lottery Noche", "257", "57", "39", "54"),
            ],
        )
        self.assertTrue(all(not row["pick4"] for row in rows))

    def test_king_official_parser_rejects_stale_results(self):
        html = """
        <main>
          <h2>Quiniela SXM</h2>
          <h3>Medio día</h3>
          <p>18 1.ER PREMIO 59 2.º PREMIO 43 3.ER PREMIO</p>
          <p>jueves 17 diciembre 2026</p>
          <h2>SXM Pick 3 &amp; Pick 4</h2>
          <h3>Medio día</h3>
          <p>318 PICK 3 5943 PICK 4</p>
          <p>jueves 17 diciembre 2026</p>
        </main>
        """
        self.assertEqual(extraer_resultados_king_html(html, "2026-12-20"), [])

    def test_lotteryusa_navigation_budget_stays_below_fifteen_minutes(self):
        self.assertNotIn("Florida 1:30 PM", URLS_MULTI)
        self.assertNotIn("Florida 9:45 PM", URLS_MULTI)
        self.assertNotIn("Texas 1:20 PM", URLS_MULTI)
        self.assertNotIn("Texas 10:12 PM", URLS_MULTI)
        self.assertNotIn("New Jersey 12:50 PM", URLS_MULTI)
        self.assertNotIn("New Jersey 10:57 PM", URLS_MULTI)
        self.assertNotIn("Tennessee 10:20 AM", URLS_MULTI)
        self.assertNotIn("Tennessee 1:20 PM", URLS_MULTI)
        self.assertNotIn("Tennessee 6:30 PM", URLS_MULTI)
        self.assertNotIn("New York 2:30 PM", URLS_MULTI)
        self.assertNotIn("New York 10:30 PM", URLS_MULTI)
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

        self.assertEqual(total_urls, 6)
        self.assertLessEqual(worst_case_seconds, 15 * 60)



    def test_florida_official_pdf_parser_reads_midday_and_evening_and_keeps_leading_zeroes(self):
        text = (
            "FLORIDA LOTTERY\nPICK 2\nLast Queried: 12/20/2026\n"
            "Draw Date Midday Evening\n"
            "12/19/2026 0 - 4 FB 8 1 - 2 FB 3\n"
        )
        result = extraer_resultados_florida_pdf_texto(text, 2)
        self.assertEqual(result, [{
            "fecha_local": "2026-12-19",
            "midday": "04",
            "evening": "12",
        }])

    def test_florida_official_pdf_parser_accepts_midday_before_evening_is_published(self):
        text = "12/20/2026 0 - 7 - 3 FB 2\n"
        result = extraer_resultados_florida_pdf_texto(text, 3)
        self.assertEqual(result, [{
            "fecha_local": "2026-12-20",
            "midday": "073",
            "evening": "",
        }])

    def test_florida_pdf_parser_keeps_previous_evening_when_new_midday_row_exists(self):
        text = (
            "Last Queried: 12/20/2026 as of 02:00 PM\n"
            "Draw Date Midday Evening\n"
            "12/20/2026 0 - 7 - 3 FB 2\n"
            "12/19/2026 4 - 4 - 8 FB 4 7 - 0 - 5 FB 2\n"
        )
        rows = extraer_resultados_florida_pdf_texto(text, 3)
        by_date = {row["fecha_local"]: row for row in rows}
        self.assertEqual(by_date["2026-12-20"]["midday"], "073")
        self.assertEqual(by_date["2026-12-19"]["evening"], "705")


    def test_texas_official_parser_extracts_four_draws_and_preserves_leading_zeroes(self):
        html = '<table><tr><th>Draw Date</th><th>Morning Winning Numbers</th><th>FIREBALL</th><th>Day Winning Numbers</th><th>FIREBALL</th><th>Evening Winning Numbers</th><th>FIREBALL</th><th>Night Winning Numbers</th><th>FIREBALL</th></tr><tr><td>12/19/2026</td><td>0 - 5 - 1</td><td>6</td><td>0 - 2 - 3</td><td>1</td><td>4 - 0 - 8</td><td>2</td><td>0 - 0 - 7</td><td>5</td></tr></table>'
        rows = extraer_resultados_texas_html(html, 3)
        self.assertEqual(rows, [{"fecha_local": "2026-12-19", "morning": "051", "day": "023", "evening": "408", "night": "007"}])


    def test_nj_official_parser_extracts_midday_and_evening_without_fireball(self):
        html = '<table><tr><th>Date</th><th>Draw</th><th>Winning Numbers</th></tr><tr><td>12/19/2026 MIDDAY</td><td>MID</td><td>0 7 5 2</td></tr><tr><td>12/19/2026 EVENING</td><td>EVE</td><td>0 8 1 4 5</td></tr></table>'
        rows = extraer_resultados_nj_html(html, 3)
        self.assertEqual(rows, [{"fecha_local": "2026-12-19", "draw": "midday", "numero": "075"}, {"fecha_local": "2026-12-19", "draw": "evening", "numero": "081"}])


    def test_tennessee_official_parser_reads_three_daily_draws(self):
        html = '<div>SEARCH FOR WINNING NUMBERS BY DATE</div><div>Sat, December 19, 2026</div><div>Draw Results</div><div>Wild Ball</div><div>Total Payout</div><div>morning</div><div>5</div><div>6</div><div>0</div><div>4</div><div>Total Payout:$12,625</div><div>midday</div><div>7</div><div>4</div><div>6</div><div>8</div><div>Total Payout:$21,570</div><div>evening</div><div>9</div><div>6</div><div>3</div><div>8</div><div>Total Payout:$77,590</div>'
        rows = extraer_resultados_tennessee_html(html, 3)
        self.assertEqual(rows, [{"fecha_local": "2026-12-19", "draw": "morning", "numero": "560"}, {"fecha_local": "2026-12-19", "draw": "midday", "numero": "746"}, {"fecha_local": "2026-12-19", "draw": "evening", "numero": "963"}])


    def test_new_york_official_dataset_parser_keeps_pick3_and_win4_leading_zeroes(self):
        data = [{"draw_date": "2026-12-19T00:00:00.000", "midday_daily": "023", "evening_daily": "674", "midday_win_4": "0789", "evening_win_4": "7488"}]
        self.assertEqual(extraer_resultados_ny_json(data), [{"fecha_local": "2026-12-19", "midday_pick3": "023", "midday_pick4": "0789", "evening_pick3": "674", "evening_pick4": "7488"}])

    def test_reads_published_spanish_date_from_enloteria(self):
        from bs4 import BeautifulSoup

        examples = (
            ("<div>Lunes 14 de abril, 2025</div>", "2025-04-14"),
            ("<div>20 de diciembre de 2026</div>", "2026-12-20"),
        )
        for html, expected in examples:
            with self.subTest(html=html):
                soup = BeautifulSoup(html, "html.parser")
                self.assertEqual(extraer_fecha_resultado_enloteria(soup), expected)


    def test_specific_enloteria_pages_keep_only_latest_single_number(self):
        from bs4 import BeautifulSoup

        html = """
        <section>
          <h5>El Quemaito Mayor</h5>
          <span>Domingo 20 de diciembre, 2026</span>
          <span class="result-number">68</span>
        </section>
        <section>
          <h5>El Quemaito Mayor</h5>
          <span>Sábado 19 de diciembre, 2026</span>
          <span class="result-number">36</span>
        </section>
        <section>
          <h5>El Quemaito Mayor</h5>
          <span>Viernes 18 de diciembre, 2026</span>
          <span class="result-number">02</span>
        </section>
        """
        result = extraer_resultado_reciente_enloteria(
            BeautifulSoup(html, "html.parser")
        )

        self.assertEqual(result, {"fecha": "2026-12-20", "numeros": ["68"]})

    def test_missing_source_date_is_not_guessed(self):
        from bs4 import BeautifulSoup

        soup = BeautifulSoup("<div>Resultado: 42</div>", "html.parser")
        self.assertIsNone(extraer_fecha_resultado_enloteria(soup))


    def test_observed_enloteria_names_match_fifteen_catalog_entries(self):
        source_names = [
            "Anguilla 8AM", "Anguilla 9AM", "Anguilla 10AM",
            "Haiti Bolet 9:30 AM", "Anguilla 11AM",
            "Haiti Bolet 10:30 AM", "El Quinielon Dia", "Anguilla 12PM",
            "La Primera", "LoteDom", "Haiti Bolet 11:30 AM",
            "King Lottery Día", "La Suerte", "Real", "Anguilla 1PM",
        ]
        output = StringIO()
        with redirect_stdout(output):
            informar_cobertura([{"sorteo_nombre": name} for name in source_names])

        self.assertIn("Nombres distintos obtenidos: 15/53", output.getvalue())

    def test_known_source_aliases_are_canonicalized(self):
        self.assertEqual(canonicalizar_nombre_sorteo("Anguilla 8AM"), "Anguila 8 AM")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quemaito Mayor"), "Quemaito")
        self.assertEqual(canonicalizar_nombre_sorteo("El Quinielon Dia"), "Quinielón")
        self.assertEqual(canonicalizar_nombre_sorteo("King Lottery Día"), "King Lottery 12:30 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("La Suerte"), "Suerte 12:30 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Real"), "Real 12:50 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Florida 1:35 PM"), "Florida 1:30 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Florida 9:50 PM"), "Florida 9:45 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Texas 10:12 PM"), "Texas 11 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("New Jersey 10:57 PM"), "New Jersey 10:50 PM")
        self.assertEqual(canonicalizar_nombre_sorteo("Tennessee 6:30 PM"), "Tennessee 7:20 PM")


if __name__ == "__main__":
    unittest.main()
