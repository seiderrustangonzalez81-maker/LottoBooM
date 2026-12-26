import logging
from decimal import Decimal

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import User

from roles.models import Fondo, MovimientoFondo, RecursoAsignado, Notificacion, Subordinacion
from pagos.models import FormaPago

logger = logging.getLogger(__name__)


# ============================================================
# DASHBOARD DEL BANCO
# ============================================================
@login_required
def dashboard_banco(request):
    context = {'titulo': 'Panel del Banco'}
    return render(request, 'banco/dashboard.html', context)


# ============================================================
# GESTIÓN DE COMERCIALES
# ============================================================
@login_required
def gestion_comerciales(request):
    context = {'titulo': 'Gestión de Comerciales'}
    return render(request, 'banco/gestion_comerciales.html', context)


# ============================================================
# GESTIÓN DE LÍMITES
# ============================================================
@login_required
def gestion_limites_banco(request):
    context = {'titulo': 'Gestión de Límites'}
    return render(request, 'banco/gestion_limites.html', context)


# ============================================================
# GESTIÓN DE DOSIS
# ============================================================
@login_required
def gestion_dosis_banco(request):
    context = {'titulo': 'Gestión de Dosis'}
    return render(request, 'banco/gestion_dosis.html', context)


# ============================================================
# REPORTE DE VENTAS
# ============================================================
@login_required
def reporte_ventas_banco(request):
    context = {'titulo': 'Reporte de Ventas'}
    return render(request, 'banco/reporte_ventas.html', context)


# ============================================================
# RESUMEN DE RENTABILIDAD
# ============================================================
@login_required
def resumen_rentabilidad(request):
    context = {'titulo': 'Resumen de Rentabilidad'}
    return render(request, 'banco/resumen_rentabilidad.html', context)


# ============================================================
# RESUMEN DE UN COMERCIAL ESPECÍFICO
# ============================================================
@login_required
def resumen_comercial(request, comercial_id):
    context = {
        'titulo': 'Resumen del Comercial',
        'comercial_id': comercial_id,
    }
    return render(request, 'banco/resumen_comercial.html', context)


# ============================================================
# COMPARTIR RESUMEN (VÍA TOKEN)
# ============================================================
def compartir_resumen(request, token):
    context = {
        'titulo': 'Resumen Compartido',
        'token': token,
    }
    return render(request, 'banco/compartir_resumen.html', context)


# ============================================================
# RECARGAR USUARIO (CORREGIDA)
# ============================================================
@login_required
def recargar_usuario(request):
    """Compatibilidad: centraliza todas las recargas en el flujo transaccional."""
    return redirect('roles:recarga_directa')