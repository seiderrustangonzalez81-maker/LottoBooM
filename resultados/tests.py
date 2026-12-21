# -*- coding: utf-8 -*-
"""
Tests para resultados: permisos de creación.
"""
from django.test import TestCase
from django.contrib.auth.models import User

from roles.models import Rol


class ResultadoPermissionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = User.objects.create_user('sa_t', password='Test1234!')
        Rol.objects.create(usuario=cls.superadmin, tipo='superadmin', activo=True)

        cls.banco = User.objects.create_user('b_t', password='Test1234!')
        Rol.objects.create(usuario=cls.banco, tipo='banco', activo=True)

        cls.cliente = User.objects.create_user('c_t', password='Test1234!')
        Rol.objects.create(usuario=cls.cliente, tipo='cliente', activo=True)

        cls.auditor = User.objects.create_user('a_t', password='Test1234!')
        Rol.objects.create(usuario=cls.auditor, tipo='auditor', activo=True)

        cls.sin_rol = User.objects.create_user('sr_t', password='Test1234!')

    def test_permisos_gestionar_resultados(self):
        from resultados.views import _puede_gestionar_resultados
        self.assertTrue(_puede_gestionar_resultados(self.superadmin))
        self.assertTrue(_puede_gestionar_resultados(self.banco))
        self.assertTrue(_puede_gestionar_resultados(self.auditor))
        self.assertFalse(_puede_gestionar_resultados(self.cliente))
        self.assertFalse(_puede_gestionar_resultados(self.sin_rol))


from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase


class PrizeReversalSafetyTests(SimpleTestCase):
    def setUp(self):
        from resultados.views import _resultado_tiene_cambios, _validar_reversion_premios_segura
        self.resultado_tiene_cambios = _resultado_tiene_cambios
        self.validar_reversion = _validar_reversion_premios_segura
        self.campos = {
            "pick2": "12",
            "pick3": "123",
            "pick4": "",
            "pick5": "",
            "pf": "23",
            "fijo": "23",
            "corrido_1": "",
            "corrido_2": "",
            "centena_corrida_1": "123",
            "centena_corrida_2": "",
            "parlet": "12 34",
            "posicion": "12 34",
            "tripleta": "",
            "vspf": "",
            "vspick2": "",
            "pick2vspf": "",
            "numero_ganador": "123",
            "derivados": {"pf": "23", "centena_corrida_1": "123"},
        }
        self.resultado = SimpleNamespace(**self.campos)

    def test_detecta_cambios_en_modalidades_no_base(self):
        for campo in ("centena_corrida_1", "parlet", "posicion", "tripleta", "vspf", "vspick2", "pick2vspf"):
            with self.subTest(campo=campo):
                nuevos = dict(self.campos)
                nuevos[campo] = "cambio"
                self.assertTrue(self.resultado_tiene_cambios(self.resultado, nuevos))

    def test_no_detecta_cambios_si_todos_los_campos_coinciden(self):
        self.assertFalse(self.resultado_tiene_cambios(self.resultado, self.campos))

    def test_bloquea_correccion_automatica_si_hay_premio_acreditado(self):
        sorteo = SimpleNamespace(nombre="Florida 9:45 PM")
        premio = SimpleNamespace(id=987, cobrado=True)
        with patch("roles.models.MovimientoFondo.objects.filter") as movimientos:
            movimientos.return_value.exists.return_value = False
            with self.assertRaisesRegex(ValueError, "premios pagados"):
                self.validar_reversion([premio], sorteo, date(2026, 12, 20))

    def test_permite_reprocesar_si_el_premio_no_fue_acreditado(self):
        sorteo = SimpleNamespace(nombre="Florida 9:45 PM")
        premio = SimpleNamespace(id=988, cobrado=False)
        with patch("roles.models.MovimientoFondo.objects.filter") as movimientos:
            movimientos.return_value.exists.return_value = False
            self.validar_reversion([premio], sorteo, date(2026, 12, 20))

    def test_bloquea_reprocesamiento_si_existe_movimiento_aunque_no_figure_cobrado(self):
        sorteo = SimpleNamespace(nombre="Florida 9:45 PM")
        premio = SimpleNamespace(id=989, cobrado=False)
        with patch("roles.models.MovimientoFondo.objects.filter") as movimientos:
            movimientos.return_value.exists.return_value = True
            with self.assertRaisesRegex(ValueError, "movimientos contables asociados"):
                self.validar_reversion([premio], sorteo, date(2026, 12, 20))
        movimientos.assert_called_once_with(datos_transferencia__premio_id=989)
