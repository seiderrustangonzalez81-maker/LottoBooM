# -*- coding: utf-8 -*-
"""
Tests para roles: vías de pago, formulario dinámico y flujo de retiro.
"""
from django.test import TestCase
from django.contrib.auth.models import User
from decimal import Decimal

from roles.models import Rol, Fondo, ViaPago, SolicitudRetiro, SolicitudRecarga, MovimientoFondo, Postpago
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


class RechargeAtomicityTests(TestCase):
    def setUp(self):
        self.gestor = User.objects.create_user("banco_recarga_test", password="test")
        Rol.objects.create(usuario=self.gestor, tipo="banco", activo=True)
        self.cliente = User.objects.create_user("cliente_recarga_test", password="test")
        self.forma_pago = FormaPago.objects.create(id=1000, nombre="FP recarga test", activo=True)
        self.via = ViaPago.objects.create(
            gestor=self.gestor,
            forma_pago=self.forma_pago,
            tipo="otros",
            nombre="Cuenta de prueba",
            numero="TEST-001",
            direccion="recibir",
            activo=True,
        )

    def _solicitud_aceptada(self, cliente=None, monto="100.00"):
        return SolicitudRecarga.objects.create(
            cliente=cliente or self.cliente,
            gestor=self.gestor,
            forma_pago=self.forma_pago,
            via_pago=self.via,
            monto=Decimal(monto),
            estado="aceptada",
        )

    def test_pagar_solicitud_es_idempotente_y_crea_vinculo_financiero(self):
        solicitud = self._solicitud_aceptada()
        success, _ = solicitud.pagar(Decimal("100.00"))
        self.assertTrue(success)

        success_second, message_second = solicitud.pagar(Decimal("100.00"))
        self.assertFalse(success_second)
        self.assertIn("aceptada", message_second.lower())

        fondo = Fondo.objects.get(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo__isnull=True,
        )
        self.assertEqual(fondo.monto, Decimal("100.00"))
        self.assertTrue(
            Rol.objects.filter(usuario=self.cliente, tipo="cliente", activo=True).exists()
        )
        self.assertEqual(
            MovimientoFondo.objects.filter(
                emisor=self.gestor,
                receptor=self.cliente,
                forma_pago=self.forma_pago,
                tipo="recarga",
            ).count(),
            1,
        )

    def test_fallo_de_libro_contable_revierte_solicitud_fondo_y_rol(self):
        solicitud = self._solicitud_aceptada()
        with patch(
            "roles.models.MovimientoFondo.objects.create",
            side_effect=RuntimeError("fallo de libro"),
        ):
            with self.assertRaisesRegex(RuntimeError, "fallo de libro"):
                solicitud.pagar(Decimal("100.00"))

        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "aceptada")
        self.assertFalse(
            Fondo.objects.filter(
                usuario=self.cliente,
                forma_pago=self.forma_pago,
                asignado_por=self.gestor,
                sorteo__isnull=True,
            ).exists()
        )
        self.assertFalse(
            Rol.objects.filter(usuario=self.cliente, tipo="cliente").exists()
        )
        self.assertFalse(MovimientoFondo.objects.filter(receptor=self.cliente).exists())

    def test_primera_recarga_crea_fondo_aunque_todo_se_aplique_a_postpago(self):
        deuda = Postpago.objects.create(
            cliente=self.cliente,
            gestor=self.gestor,
            forma_pago=self.forma_pago,
            saldo=Decimal("-50.00"),
        )
        solicitud = self._solicitud_aceptada(monto="50.00")
        success, _ = solicitud.pagar(Decimal("50.00"))
        self.assertTrue(success)

        deuda.refresh_from_db()
        self.assertEqual(deuda.saldo, Decimal("0.00"))
        fondo = Fondo.objects.get(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo__isnull=True,
        )
        self.assertEqual(fondo.monto, Decimal("0.00"))
        self.assertTrue(
            Rol.objects.filter(usuario=self.cliente, tipo="cliente", activo=True).exists()
        )

    def test_saldos_separados_por_gestor_y_forma_de_pago(self):
        otro_gestor = User.objects.create_user("otro_banco_recarga", password="test")
        Rol.objects.create(usuario=otro_gestor, tipo="banco", activo=True)
        from roles.utils import _aplicar_ingreso_a_fondo

        _aplicar_ingreso_a_fondo(
            cliente=self.cliente,
            gestor=self.gestor,
            forma_pago=self.forma_pago,
            monto=Decimal("100.00"),
        )
        _aplicar_ingreso_a_fondo(
            cliente=self.cliente,
            gestor=otro_gestor,
            forma_pago=self.forma_pago,
            monto=Decimal("40.00"),
        )
        fondos = Fondo.objects.filter(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            sorteo__isnull=True,
        )
        self.assertEqual(fondos.count(), 2)
        self.assertEqual(
            fondos.get(asignado_por=self.gestor).monto,
            Decimal("100.00"),
        )
        self.assertEqual(
            fondos.get(asignado_por=otro_gestor).monto,
            Decimal("40.00"),
        )

    def test_fondos_generales_duplicados_bloquean_la_acreditacion(self):
        Fondo.objects.create(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo=None,
            monto=Decimal("5.00"),
            activo=True,
        )
        Fondo.objects.create(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo=None,
            monto=Decimal("7.00"),
            activo=True,
        )
        from roles.utils import _aplicar_ingreso_a_fondo
        with self.assertRaisesRegex(RuntimeError, "fondos generales duplicados"):
            _aplicar_ingreso_a_fondo(
                cliente=self.cliente,
                gestor=self.gestor,
                forma_pago=self.forma_pago,
                monto=Decimal("20.00"),
            )

    def test_formas_de_pago_se_filtran_por_vias_activas_del_gestor(self):
        from pagos.utils import get_formas_pago_activas

        otra_forma = FormaPago.objects.create(id=1001, nombre="FP no asignada", activo=True)
        vias_gestor = get_formas_pago_activas(self.gestor)
        self.assertEqual(list(vias_gestor), [self.forma_pago])
        otro_gestor = User.objects.create_user("sin_vias_recarga", password="test")
        Rol.objects.create(usuario=otro_gestor, tipo="banco", activo=True)
        self.assertFalse(get_formas_pago_activas(otro_gestor).exists())
        self.assertTrue(get_formas_pago_activas().filter(id=otra_forma.id).exists())

    def test_recarga_directa_solo_lista_clientes_sin_vinculo_con_este_gestor(self):
        vinculado = User.objects.create_user("cliente_ya_vinculado", password="test")
        Rol.objects.create(usuario=vinculado, tipo="cliente", activo=True)
        Fondo.objects.create(
            usuario=vinculado,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo=None,
            monto=Decimal("0.00"),
            activo=True,
        )
        otro_vinculado = User.objects.create_user("cliente_otro_gestor", password="test")
        Rol.objects.create(usuario=otro_vinculado, tipo="cliente", activo=True)
        otro_gestor = User.objects.create_user("banco_ajeno", password="test")
        Rol.objects.create(usuario=otro_gestor, tipo="banco", activo=True)
        Fondo.objects.create(
            usuario=otro_vinculado,
            forma_pago=self.forma_pago,
            asignado_por=otro_gestor,
            sorteo=None,
            monto=Decimal("20.00"),
            activo=True,
        )

        self.client.force_login(self.gestor)
        response = self.client.get("/roles/recarga-directa/")
        self.assertEqual(response.status_code, 200)
        ids = {usuario.id for usuario in response.context["usuarios"]}
        self.assertNotIn(vinculado.id, ids)
        self.assertIn(otro_vinculado.id, ids)
        self.assertIn(self.cliente.id, ids)

    def test_recarga_directa_rechaza_duplicado_reciente(self):
        self.client.force_login(self.gestor)
        payload = {
            "usuario_id": self.cliente.id,
            "monto": "100.00",
            "forma_pago": self.forma_pago.id,
            "tipo_movimiento": "recarga",
        }
        first = self.client.post("/roles/recarga-directa/", payload)
        self.assertEqual(first.status_code, 302)
        second = self.client.post("/roles/recarga-directa/", payload)
        self.assertEqual(second.status_code, 302)

        fondo = Fondo.objects.get(
            usuario=self.cliente,
            forma_pago=self.forma_pago,
            asignado_por=self.gestor,
            sorteo__isnull=True,
        )
        self.assertEqual(fondo.monto, Decimal("100.00"))
        self.assertEqual(
            SolicitudRecarga.objects.filter(
                cliente=self.cliente, gestor=self.gestor, estado="pagada"
            ).count(),
            1,
        )

    def test_recarga_directa_revierte_solicitud_y_fondo_si_falla_movimiento(self):
        self.client.force_login(self.gestor)
        payload = {
            "usuario_id": self.cliente.id,
            "monto": "100.00",
            "forma_pago": self.forma_pago.id,
            "tipo_movimiento": "recarga",
        }
        with patch(
            "roles.models.MovimientoFondo.objects.create",
            side_effect=RuntimeError("fallo de libro"),
        ):
            response = self.client.post("/roles/recarga-directa/", payload)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            SolicitudRecarga.objects.filter(cliente=self.cliente, gestor=self.gestor).exists()
        )
        self.assertFalse(
            Fondo.objects.filter(
                usuario=self.cliente,
                forma_pago=self.forma_pago,
                asignado_por=self.gestor,
                sorteo__isnull=True,
            ).exists()
        )
        self.assertFalse(
            Rol.objects.filter(usuario=self.cliente, tipo="cliente").exists()
        )


    def test_cliente_solicita_recarga_sin_duplicar_pendientes_y_solo_con_via_receptora(self):
        Rol.objects.create(usuario=self.cliente, tipo="cliente", activo=True)
        self.client.force_login(self.cliente)
        url = "/roles/solicitar/recarga/"
        payload = {
            "gestor": self.gestor.id,
            "monto": "75.00",
            "forma_pago": self.forma_pago.id,
            "mensaje": "Primera recarga",
        }
        first = self.client.post(url, payload)
        self.assertEqual(first.status_code, 302)
        second = self.client.post(url, payload)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(
            SolicitudRecarga.objects.filter(
                cliente=self.cliente,
                gestor=self.gestor,
                forma_pago=self.forma_pago,
                estado="pendiente",
            ).count(),
            1,
        )

        self.via.direccion = "enviar"
        self.via.save(update_fields=["direccion"])
        third = self.client.post(url, {
            **payload,
            "monto": "80.00",
        })
        self.assertEqual(third.status_code, 302)
        self.assertEqual(
            SolicitudRecarga.objects.filter(
                cliente=self.cliente,
                gestor=self.gestor,
                forma_pago=self.forma_pago,
            ).count(),
            1,
        )
