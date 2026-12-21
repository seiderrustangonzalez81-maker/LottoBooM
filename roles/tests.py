# -*- coding: utf-8 -*-
"""
Tests para roles: vías de pago, formulario dinámico y flujo de retiro.
"""
from django.test import TestCase
from django.contrib.auth.models import User
from decimal import Decimal

from roles.models import Rol, Fondo, ViaPago, SolicitudRetiro, MovimientoFondo
from roles.forms import ViaPagoForm
from pagos.models import FormaPago


class BaseSetup(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Formas de pago
        cls.fp_tarjeta = FormaPago.objects.create(nombre='Tarjeta', activo=True)
        cls.fp_saldo = FormaPago.objects.create(nombre='Saldo móvil', activo=True)
        cls.fp_efectivo = FormaPago.objects.create(nombre='Efectivo', activo=True)

        # Banco
        cls.banco = User.objects.create_user('banco_test', password='Test1234!')
        Rol.objects.create(usuario=cls.banco, tipo='banco', activo=True)

        # Cliente
        cls.cliente = User.objects.create_user('cliente_test', password='Test1234!')
        Rol.objects.create(usuario=cls.cliente, tipo='cliente', activo=True)

        # Fondo del cliente con el banco
        cls.fondo = Fondo.objects.create(
            usuario=cls.cliente,
            forma_pago=cls.fp_tarjeta,
            asignado_por=cls.banco,
            monto=Decimal('100.00'),
            activo=True,
        )


class ViaPagoFormTests(BaseSetup):
    def test_tarjeta_valida_guarda_16_digitos(self):
        form = ViaPagoForm({
            'forma_pago': self.fp_tarjeta.id,
            'nombre': 'Mi Visa',
            'numero_tarjeta': '1234567890123456',
            'telefono': '+53 5555 0001',
        }, gestor=self.banco)
        self.assertTrue(form.is_valid(), form.errors)
        via = form.save()
        self.assertEqual(via.numero_tarjeta, '1234 5678 9012 3456')
        self.assertEqual(via.telefono, '+53 5555 0001')

    def test_tarjeta_con_menos_de_16_digitos_falla(self):
        form = ViaPagoForm({
            'forma_pago': self.fp_tarjeta.id,
            'nombre': 'Mi Visa',
            'numero_tarjeta': '1234567890',
            'telefono': '+53 5555 0001',
        }, gestor=self.banco)
        self.assertFalse(form.is_valid())

    def test_tarjeta_sin_telefono_falla(self):
        form = ViaPagoForm({
            'forma_pago': self.fp_tarjeta.id,
            'nombre': 'Mi Visa',
            'numero_tarjeta': '1234567890123456',
        }, gestor=self.banco)
        self.assertFalse(form.is_valid())

    def test_saldo_movil_solo_requiere_telefono(self):
        form = ViaPagoForm({
            'forma_pago': self.fp_saldo.id,
            'nombre': 'Mi saldo',
            'telefono': '+53 5555 0002',
        }, gestor=self.banco)
        self.assertTrue(form.is_valid(), form.errors)


class SolicitudRetiroTests(BaseSetup):
    def test_cliente_puede_crear_solicitud(self):
        self.client.force_login(self.cliente)
        r = self.client.post('/roles/solicitar/retiro/', {
            'gestor': self.banco.id,
            'forma_pago': self.fp_tarjeta.id,
            'monto': '10.00',
            'numero_tarjeta': '1234567890123456',
            'telefono_via': '+53 5555 0001',
            'mensaje': 'Test',
        })
        self.assertEqual(r.status_code, 302)
        sol = SolicitudRetiro.objects.filter(cliente=self.cliente).first()
        self.assertIsNotNone(sol)
        self.assertEqual(sol.estado, 'pendiente')
        self.assertEqual(sol.monto, Decimal('10.00'))

    def test_monto_mayor_al_saldo_falla(self):
        self.client.force_login(self.cliente)
        self.client.post('/roles/solicitar/retiro/', {
            'gestor': self.banco.id,
            'forma_pago': self.fp_tarjeta.id,
            'monto': '500.00',
            'numero_tarjeta': '1234567890123456',
            'telefono_via': '+53 5555 0001',
        })
        self.assertFalse(SolicitudRetiro.objects.filter(cliente=self.cliente).exists())

    def test_flujo_completo_retiro(self):
        # 1) Cliente crea
        self.client.force_login(self.cliente)
        self.client.post('/roles/solicitar/retiro/', {
            'gestor': self.banco.id,
            'forma_pago': self.fp_tarjeta.id,
            'monto': '10.00',
            'numero_tarjeta': '1234567890123456',
            'telefono_via': '+53 5555 0001',
        })
        sol = SolicitudRetiro.objects.get(cliente=self.cliente)

        # 2) Banco acepta
        self.client.force_login(self.banco)
        self.client.post(f'/roles/responder-solicitud/retiro/{sol.id}/aceptar/', {})
        sol.refresh_from_db()
        self.assertEqual(sol.estado, 'aceptada')

        # 3) Banco confirma pago
        self.client.post(f'/roles/responder-solicitud/retiro/{sol.id}/confirmar/', {
            'monto_pagado': '10.00',
        })
        sol.refresh_from_db()
        self.assertEqual(sol.estado, 'pagada')

        # 4) Verificar Fondo y MovimientoFondo
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.monto, Decimal('90.00'))

        mov = MovimientoFondo.objects.filter(
            emisor=self.cliente, receptor=self.banco, tipo='retiro'
        ).first()
        self.assertIsNotNone(mov)
        self.assertEqual(mov.monto, Decimal('10.00'))


from unittest.mock import patch


class PrizeMovementMetadataTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user(
            username="premio_audit_test",
            password="test-only-password",
        )
        self.forma_pago = FormaPago.objects.create(
            nombre="Forma premio audit",
            activo=True,
        )

    def test_premio_movement_persists_correlation_metadata(self):
        from roles.utils import _aplicar_ingreso_a_fondo

        resultado = _aplicar_ingreso_a_fondo(
            cliente=self.usuario,
            gestor=self.usuario,
            forma_pago=self.forma_pago,
            monto=Decimal("100.00"),
            tipo_mov="premio",
            extra_data={
                "tipo": "premio_automatico",
                "premio_id": 77001,
                "jugada_id": 88001,
                "sorteo": "Florida 9:45 PM",
            },
            _return_detalle=True,
        )

        self.assertEqual(resultado, (
            Decimal("100.00"),
            Decimal("0.00"),
            Decimal("0.00"),
            [],
        ))
        movimiento = MovimientoFondo.objects.get(
            datos_transferencia__premio_id=77001
        )
        self.assertEqual(movimiento.tipo, "premio")
        self.assertEqual(movimiento.datos_transferencia["jugada_id"], 88001)
        self.assertEqual(movimiento.datos_transferencia["monto_bruto"], 100.0)

    def test_missing_prize_movement_rolls_back_fund_credit(self):
        from roles.utils import _aplicar_ingreso_a_fondo

        with patch(
            "roles.models.MovimientoFondo.objects.create",
            side_effect=RuntimeError("simulated ledger failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated ledger failure"):
                _aplicar_ingreso_a_fondo(
                    cliente=self.usuario,
                    gestor=self.usuario,
                    forma_pago=self.forma_pago,
                    monto=Decimal("100.00"),
                    tipo_mov="premio",
                    extra_data={"premio_id": 77002, "jugada_id": 88002},
                )

        self.assertFalse(
            Fondo.objects.filter(
                usuario=self.usuario,
                forma_pago=self.forma_pago,
            ).exists()
        )
        # El rol automático tampoco debe sobrevivir a un ingreso revertido.
        self.assertFalse(
            Rol.objects.filter(usuario=self.usuario, tipo="cliente").exists()
        )


    def test_prize_allocation_tracks_postpago_and_loan_splits(self):
        from roles.models import Postpago, Prestamo
        from roles.utils import _aplicar_ingreso_a_fondo

        gestor = User.objects.create_user(username="gestor_premio_test", password="test")
        prestamista = User.objects.create_user(username="prestamista_premio_test", password="test")
        postpago = Postpago.objects.create(
            cliente=self.usuario,
            gestor=gestor,
            forma_pago=self.forma_pago,
            saldo=Decimal("-30.00"),
        )
        prestamo = Prestamo.objects.create(
            solicitante=self.usuario,
            prestamista=prestamista,
            gestor=gestor,
            forma_pago=self.forma_pago,
            monto=Decimal("20.00"),
            monto_pagado=Decimal("0.00"),
            saldo_pendiente=Decimal("20.00"),
            estado="aprobado",
        )

        monto_fondo, descuento_postpago, descuento_prestamo, pagos = _aplicar_ingreso_a_fondo(
            cliente=self.usuario,
            gestor=gestor,
            forma_pago=self.forma_pago,
            monto=Decimal("100.00"),
            tipo_mov="premio",
            extra_data={
                "tipo": "premio_automatico",
                "premio_id": 77003,
                "jugada_id": 88003,
                "sorteo": "Florida 9:45 PM",
            },
            _return_detalle=True,
        )

        self.assertEqual(monto_fondo, Decimal("50.00"))
        self.assertEqual(descuento_postpago, Decimal("30.00"))
        self.assertEqual(descuento_prestamo, Decimal("20.00"))
        self.assertEqual(
            monto_fondo + descuento_postpago + descuento_prestamo,
            Decimal("100.00"),
        )
        self.assertEqual(pagos[0]["prestamo_id"], prestamo.id)
        self.assertEqual(postpago.__class__.objects.get(pk=postpago.pk).saldo, Decimal("0.00"))
        prestamo.refresh_from_db()
        self.assertEqual(prestamo.saldo_pendiente, Decimal("0.00"))
        self.assertEqual(
            Fondo.objects.get(usuario=self.usuario, forma_pago=self.forma_pago).monto,
            Decimal("50.00"),
        )
        self.assertEqual(
            Fondo.objects.get(usuario=prestamista, forma_pago=self.forma_pago).monto,
            Decimal("20.00"),
        )
        movimientos = MovimientoFondo.objects.filter(
            datos_transferencia__premio_id=77003
        )
        self.assertGreaterEqual(movimientos.count(), 4)
        for movimiento in movimientos:
            self.assertEqual(movimiento.datos_transferencia["jugada_id"], 88003)
