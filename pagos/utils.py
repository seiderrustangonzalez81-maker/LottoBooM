# pagos/utils.py
# -*- coding: utf-8 -*-
"""
Fuente unica de formas de pago activas.
Todos los flujos (recarga, postpago, apuestas) usan esta funcion.
Sin filtros por nombre. Todas las formas activas, siempre.
"""


def get_formas_pago_activas(gestor=None):
    """
    Devuelve formas de pago activas.
    Si se indica un gestor, limita el resultado a las vías activas con las que
    ese gestor puede recibir pagos; nunca hace fallback a todas las formas.
    """
    from .models import FormaPago
    formas = FormaPago.objects.filter(activo=True)
    if gestor is None:
        return formas.order_by('nombre')
    es_superadmin = (
        getattr(gestor, 'is_superuser', False)
        or gestor.roles.filter(tipo='superadmin', activo=True).exists()
    )
    if es_superadmin:
        return formas.order_by('nombre')
    from roles.models import ViaPago
    formas_ids = ViaPago.objects.filter(
        gestor=gestor,
        activo=True,
        direccion__in=['recibir', 'ambos'],
        forma_pago__activo=True,
    ).values_list('forma_pago_id', flat=True)
    return formas.filter(id__in=formas_ids).distinct().order_by('nombre')
