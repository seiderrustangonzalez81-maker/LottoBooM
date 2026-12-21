"""Static regression checks for scraper-to-Django draw aliases.

No Django settings, database connection, HTTP request, or scraper execution is used.
"""
import ast
import json
import unicodedata
from pathlib import Path
import unittest
from types import SimpleNamespace
from datetime import date, datetime, timedelta, timezone


ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "sorteos" / "management" / "commands" / "load_results.py"
FIXTURE = ROOT / "sorteos" / "fixtures" / "sorteos.json"


def normalize(value):
    value = unicodedata.normalize("NFD", str(value))
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    return " ".join(value.casefold().split())


def load_aliases():
    tree = ast.parse(IMPORTER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == "MAPEO_NOMBRES"
                   for target in node.targets):
                return ast.literal_eval(node.value)
    raise AssertionError("No se encontró MAPEO_NOMBRES en load_results.py")



def load_constant(name):
    tree = ast.parse(IMPORTER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == name
                   for target in node.targets):
                return ast.literal_eval(node.value)
    raise AssertionError(f"No se encontró {name} en load_results.py")



def load_function(name):
    tree = ast.parse(IMPORTER.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(module, str(IMPORTER), "exec"), namespace)
    return namespace[name]


def load_catalog_names():
    records = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {
        normalize(record.get("fields", {}).get("nombre", ""))
        for record in records
        if record.get("fields", {}).get("nombre")
    }


class ResultAliasTests(unittest.TestCase):

    def test_importer_uses_the_same_operational_day_boundary_as_scraper(self):
        tree = ast.parse(IMPORTER.read_text(encoding="utf-8"))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "fecha_operativa_cuba"
        )
        namespace = {"timedelta": timedelta}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(IMPORTER), "exec"), namespace)
        operational_date = namespace["fecha_operativa_cuba"]

        cuba = timezone(timedelta(hours=-4))
        before_boundary = datetime(2026, 12, 21, 0, 59, tzinfo=cuba)
        at_boundary = datetime(2026, 12, 21, 1, 0, tzinfo=cuba)
        self.assertEqual(operational_date(before_boundary), date(2026, 12, 20))
        self.assertEqual(operational_date(at_boundary), date(2026, 12, 21))


    def test_florida_catalog_uses_official_times_and_five_minute_close(self):
        records = json.loads(FIXTURE.read_text(encoding="utf-8"))
        expected = {"Florida 1:30 PM": ("13:30", 5), "Florida 9:45 PM": ("21:45", 5)}
        by_name = {record.get("fields", {}).get("nombre"): record.get("fields", {}) for record in records}
        for name, (hour, close_minutes) in expected.items():
            with self.subTest(draw=name):
                fields = by_name[name]
                self.assertEqual(fields.get("minutos_cierre"), close_minutes)
                for season in ("invierno", "verano"):
                    self.assertEqual(set(fields["horarios"][season].values()), {hour})

    def test_high_confidence_source_aliases_target_the_expected_draw(self):
        aliases = {normalize(key): value for key, value in load_aliases().items()}
        expected = {
            "King Lottery Día": "King Lottery 12:30 PM",
            "King Lottery Noche": "King Lottery 7:30 PM",
            "Loteka 7:50 PM": "Loteka 7:55 PM",
            "Haiti Bolet 9:30 AM": "Haití 1",
            "Haiti Bolet 10:30 AM": "Haití 2",
            "Haiti Bolet 11:30 AM": "Haití 3",
            "Haiti Bolet 5:30 PM": "Haití 4",
            "Haiti Bolet 6:30 PM": "Haití 5",
            "Haiti Bolet 7:30 PM": "Haití 6",
            "El Quemaito Mayor": "Quemaito",
            "El Quinielón Día": "Quinielón",
            "La Primera": "Primera",
            "La Suerte": "Suerte 12:30 PM",
            "Real": "Real 12:50 PM",
            "Texas 10:12 PM": "Texas 11 PM",
            "Texas 11 AM": "Texas 11 AM",
            "Texas 1:20 PM": "Texas 1:20 PM",
            "Texas 7 PM": "Texas 7 PM",
            "Texas 11 PM": "Texas 11 PM",
            "New Jersey 12:50 PM": "New Jersey 12:50 PM",
            "New Jersey 10:57 PM": "New Jersey 10:50 PM",
            "New Jersey 10:50 PM": "New Jersey 10:50 PM",
            "Tennessee 10:20 AM": "Tennessee 10:20 AM",
            "Tennessee 1:20 PM": "Tennessee 1:20 PM",
            "Tennessee 6:30 PM": "Tennessee 7:20 PM",
            "Tennessee 7:20 PM": "Tennessee 7:20 PM",
            "New York 2:30 PM": "New York 2:30 PM",
            "New York 10:30 PM": "New York 10:30 PM",
            "Florida 1:30 PM": "Florida 1:30 PM",
            "Florida 1:35 PM": "Florida 1:30 PM",
            "Florida 9:45 PM": "Florida 9:45 PM",
            "Florida 9:50 PM": "Florida 9:45 PM",
            "Georgia 11:34 PM": "Georgia 11:40 PM",
        }
        for source, destination in expected.items():
            with self.subTest(source=source):
                self.assertEqual(aliases.get(normalize(source)), destination)

    def test_high_confidence_alias_destinations_exist_in_fixture(self):
        aliases = {normalize(key): value for key, value in load_aliases().items()}
        catalog = load_catalog_names()
        sources = [
            "King Lottery Día", "King Lottery Noche", "Haiti Bolet 9:30 AM", "Haiti Bolet 10:30 AM",
            "Haiti Bolet 11:30 AM", "Haiti Bolet 5:30 PM", "Haiti Bolet 6:30 PM",
            "Haiti Bolet 7:30 PM", "El Quemaito Mayor", "El Quinielón Día",
            "La Primera", "La Suerte", "Real", "Texas 10:12 PM", "Texas 11 AM",
            "Texas 1:20 PM", "Texas 7 PM", "Texas 11 PM", "New Jersey 12:50 PM",
            "New Jersey 10:57 PM", "New Jersey 10:50 PM",
            "Tennessee 10:20 AM", "Tennessee 1:20 PM", "Tennessee 6:30 PM", "Tennessee 7:20 PM",
            "New York 2:30 PM", "New York 10:30 PM",
            "Georgia 11:34 PM", "Florida 1:30 PM", "Florida 1:35 PM",
            "Florida 9:45 PM", "Florida 9:50 PM",
        ]
        for source in sources:
            with self.subTest(source=source):
                destination = aliases[normalize(source)]
                self.assertIn(normalize(destination), catalog)



class LotekaOfficialScheduleTests(unittest.TestCase):

    def test_catalog_seed_uses_verified_755_pm_in_both_seasons(self):
        seed = ROOT / "cargar_sorteos.py"
        source = seed.read_text(encoding="utf-8")
        start = source.index('"nombre": "Loteka 7:55 PM"')
        end = source.index('{"nombre": "Nacional"', start)
        draw = source[start:end]
        self.assertEqual(draw.count('"19:55"'), 14)
        self.assertNotIn('"19:50"', draw)

    def test_old_label_maps_to_official_catalog_name(self):
        aliases = {normalize(key): value for key, value in load_aliases().items()}
        self.assertEqual(
            aliases[normalize("Loteka 7:50 PM")],
            "Loteka 7:55 PM",
        )

    def test_migration_preserves_identity_and_rejects_duplicate_catalog_rows(self):
        migration = (
            ROOT / "sorteos" / "migrations"
            / "0006_correct_loteka_draw_schedule.py"
        ).read_text(encoding="utf-8")
        self.assertIn('old and new and old.pk != new.pk', migration)
        self.assertIn('draw.nombre = "Loteka 7:55 PM"', migration)
        self.assertIn('_schedule("19:55")', migration)


class ImporterSourceRoutingTests(unittest.TestCase):

    def test_all_new_official_sources_are_in_the_pick_importer_allowlist(self):
        sources = set(load_constant("FUENTES_OFICIALES_PICK"))
        self.assertTrue({
            "king_lottery_official",
            "georgia_lottery_official",
            "florida_lottery_official",
            "texas_lottery_official",
            "nj_lottery_official",
            "tennessee_lottery_official",
            "ny_state_gaming_commission",
        }.issubset(sources))

    def test_king_lottery_is_a_mixed_official_source(self):
        mixed = set(load_constant("FUENTES_OFICIALES_MIXTAS"))
        pick = set(load_constant("FUENTES_OFICIALES_PICK"))
        self.assertEqual(mixed, {"king_lottery_official"})
        self.assertTrue(mixed.issubset(pick))

    def test_official_traditional_sources_use_their_own_allowlist(self):
        traditional = set(load_constant("FUENTES_OFICIALES_TRADICIONAL"))
        source = IMPORTER.read_text(encoding="utf-8")
        self.assertEqual(traditional, {"haiti_bolet_official"})
        self.assertNotIn("anguilla_lottery_official", set(load_constant("FUENTES_OFICIALES_PICK")))
        self.assertIn(
            "FUENTES_OFICIALES = FUENTES_OFICIALES_PICK + FUENTES_OFICIALES_TRADICIONAL",
            source,
        )
        self.assertNotIn("lotedom_provisional", source)

    def test_unknown_sources_cannot_fall_through_to_enloteria_parser(self):
        source = IMPORTER.read_text(encoding="utf-8")
        self.assertIn(
            'if fuente not in FUENTES_OFICIALES:',
            source,
        )
        self.assertNotIn('elif fuente == "enloteria":', source)

    def test_nonofficial_sources_cannot_write_results(self):
        sources = set(load_constant("FUENTES_OFICIALES_PICK"))
        self.assertNotIn("enloteria", sources)
        self.assertNotIn("lotteryusa", sources)
        source = IMPORTER.read_text(encoding="utf-8")
        self.assertNotIn('elif fuente == "enloteria":', source)



class ImporterScheduleTests(unittest.TestCase):

    def setUp(self):
        self.sorteo_corre_hoy = load_function("sorteo_corre_hoy")

    def test_missing_schedule_is_not_treated_as_always_open(self):
        self.assertFalse(
            self.sorteo_corre_hoy(
                SimpleNamespace(horarios=None), "lunes", "verano"
            )
        )

    def test_requires_explicit_current_season_and_day(self):
        sorteo = SimpleNamespace(horarios={
            "verano": {"lunes": "12:30"},
            "invierno": {"lunes": "11:30"},
        })
        self.assertTrue(self.sorteo_corre_hoy(sorteo, "lunes", "verano"))
        self.assertFalse(self.sorteo_corre_hoy(sorteo, "martes", "verano"))
        self.assertFalse(self.sorteo_corre_hoy(sorteo, "lunes", "primavera"))


class TraditionalResultPayloadTests(unittest.TestCase):

    def setUp(self):
        self.validar = load_function("validar_numeros_tradicionales")

    def test_accepts_three_two_digit_positions(self):
        self.assertEqual(self.validar("01", "02", "03"), (True, ""))

    def test_rejects_missing_or_malformed_positions(self):
        self.assertFalse(self.validar("01", "02", "")[0])
        self.assertFalse(self.validar("1", "02", "03")[0])
        self.assertFalse(self.validar("01", "0A", "03")[0])


class OfficialResultPayloadTests(unittest.TestCase):

    def setUp(self):
        self.validar = load_function("validar_numeros_oficiales")

    def test_rejects_empty_official_payload(self):
        valido, motivo = self.validar("", "", "", "")
        self.assertFalse(valido)
        self.assertIn("no publicó", motivo)

    def test_accepts_zero_padded_pick3(self):
        self.assertEqual(self.validar("", "007", "", ""), (True, ""))

    def test_rejects_wrong_length(self):
        valido, motivo = self.validar("", "07", "", "")
        self.assertFalse(valido)
        self.assertIn("Pick3 inválido", motivo)

    def test_rejects_non_numeric_values(self):
        valido, motivo = self.validar("", "1A7", "", "")
        self.assertFalse(valido)
        self.assertIn("Pick3 inválido", motivo)

if __name__ == "__main__":
    unittest.main()
