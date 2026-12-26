# -*- coding: utf-8 -*-
"""
FASE1_RECONCILIACION_V1
Crea premios tardíos: cuando una jugada se inserta DESPUÉS de que
el resultado ya salió, esta función verifica si ganó y crea el Premio.
"""
from decimal import Decimal
import logging

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def reconciliar_premio_jugada(jugada, resultado=None, usuario_sistema=None):
    """
    Verifica si una jugada ganó y crea/acredita su premio de forma atómica.
    La fila de Jugada serializa reconciliaciones concurrentes.
    Returns (premio, created, error_msg).
    """
    from resultados.models import Resultado, Premio
    from roles.models import MovimientoFondo
    from resultados.views import jugada_es_ganadora

    if not jugada or not jugada.sorteo_id or not jugada.fecha_sorteo:
        return None, False, 'jugada sin sorteo/fecha'

    if resultado is None:
        resultado = Resultado.objects.filter(
            sorteo_id=jugada.sorteo_id,
            fecha=jugada.fecha_sorteo,
        ).first()
    if not resultado:
        return None, False, 'sin resultado'

    try:
        with transaction.atomic():
            # Bloquear primero la jugada y volver a consultar el premio dentro
            # del bloqueo evita dos creaciones simultáneas para la misma jugada.
            jugada = type(jugada).objects.select_for_update().select_related(
                'usuario', 'destinatario', 'forma_pago', 'sorteo'
            ).get(pk=jugada.pk)
            existente = Premio.objects.select_for_update().filter(jugada=jugada).first()
            if existente:
                return existente, False, None

            es_ganadora, multiplicador = jugada_es_ganadora(jugada, resultado)
            if not es_ganadora or multiplicador <= 0:
                return None, False, None

            monto_premio = Decimal(str(jugada.monto)) * Decimal(str(multiplicador))
            jugada.estado = 'ganadora'
            jugada.monto_premio = monto_premio
            jugada.save(update_fields=['estado', 'monto_premio'])

            premio = Premio.objects.create(
                jugada=jugada,
                monto_premio=monto_premio,
                multiplicador_aplicado=multiplicador,
                estado='pendiente',
                cobrado=False,
                metadata={'resultado_id': resultado.id, 'reconciliado_tardio': True},
            )

            if jugada.forma_pago:
                from roles.utils import _aplicar_ingreso_a_fondo
                cliente = jugada.usuario
                gestor = jugada.destinatario or cliente
                extra_mov = {
                    'tipo': 'premio_automatico',
                    'premio_id': premio.id,
                    'jugada_id': jugada.id,
                    'sorteo': resultado.sorteo.nombre,
                    'reconciliado_tardio': True,
                }
                al_fondo, descuento_postpago, descuento_prestamo, pagos_prestamos = (
                    _aplicar_ingreso_a_fondo(
                        cliente=cliente,
                        gestor=gestor,
                        forma_pago=jugada.forma_pago,
                        monto=monto_premio,
                        tipo_mov='premio',
                        extra_data=extra_mov,
                        _return_detalle=True,
                    )
                )
                movimientos = list(MovimientoFondo.objects.filter(
                    datos_transferencia__premio_id=premio.id
                ).values('id', 'tipo', 'monto', 'emisor_id', 'receptor_id'))
                distribuido = al_fondo + descuento_postpago + descuento_prestamo
                if distribuido != monto_premio or not movimientos:
                    raise RuntimeError(
                        f'Acreditación incompleta del premio #{premio.id}: '
                        f'bruto={monto_premio}, distribuido={distribuido}, '
                        f'movimientos={len(movimientos)}.'
                    )

                metadata = dict(premio.metadata or {})
                metadata['acreditacion'] = {
                    'monto_bruto': str(monto_premio),
                    'monto_al_fondo': str(al_fondo),
                    'descuento_postpago': str(descuento_postpago),
                    'descuento_prestamo': str(descuento_prestamo),
                    'pagos_prestamos': pagos_prestamos,
                    'movimientos': [
                        {
                            'id': mov['id'], 'tipo': mov['tipo'],
                            'monto': str(mov['monto']),
                            'emisor_id': mov['emisor_id'],
                            'receptor_id': mov['receptor_id'],
                        }
                        for mov in movimientos
                    ],
                }
                premio.metadata = metadata
                premio.cobrado = True
                premio.estado = 'pagado'
                premio.fecha_pago = timezone.now()
                if usuario_sistema:
                    premio.pagado_por = usuario_sistema
                premio.save(update_fields=[
                    'metadata', 'cobrado', 'estado', 'fecha_pago', 'pagado_por'
                ])

            return premio, True, None
    except Exception as e:
        logger.error(f'reconciliar_premio_jugada: create/payment: {e}', exc_info=True)
        return None, False, f'error crear/acreditar premio: {e}'

def reconciliar_lote(jugadas_qs, usuario_sistema=None, limite=500):
    """
    Reconciliación masiva. Devuelve (creados, errores).
    """
    creados = 0
    errores = 0
    for j in jugadas_qs[:limite]:
        _, created, _err = reconciliar_premio_jugada(j, usuario_sistema=usuario_sistema)
        if created:
            creados += 1
        elif _err:
            errores += 1
    return creados, errores


def reconciliar_lote_optimizado(jugadas_qs, resultado, usuario_sistema=None):
    """
    FIX_N1_V1: versión optimizada que pre-carga premios existentes
    y evita 1 query por jugada solo para el chequeo de duplicados.
    """
    from resultados.models import Premio

    jugadas = list(jugadas_qs.select_related(
        'sorteo', 'forma_juego', 'forma_pago', 'usuario', 'destinatario'
    ))
    if not jugadas:
        return 0, 0

    jugada_ids = [j.id for j in jugadas]
    premios_existentes = set(
        Premio.objects.filter(jugada_id__in=jugada_ids)
        .values_list('jugada_id', flat=True)
    )

    creados = 0
    errores = 0
    for j in jugadas:
        if j.id in premios_existentes:
            continue
        try:
            _, created, err = reconciliar_premio_jugada(j, resultado=resultado, usuario_sistema=usuario_sistema)
            if created:
                creados += 1
            elif err:
                errores += 1
                logger.warning(f'reconciliar_lote_optimizado: jugada {j.id}: {err}')
        except Exception as e:
            errores += 1
            logger.error(f'reconciliar_lote_optimizado: jugada {j.id}: {e}', exc_info=True)
    return creados, errores
