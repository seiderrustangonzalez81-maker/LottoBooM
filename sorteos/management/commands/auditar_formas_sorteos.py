# -*- coding: utf-8 -*-
"""
Auditoría de solo lectura de las modalidades configuradas por sorteo.

No crea, modifica ni elimina registros. Compara Sorteo.formas_juego con las
claves consumidas por la configuración de Apostar y señala excepciones
históricas que pueden ampliar las modalidades efectivas.
"""
import json
from collections import Counter

from django.core.management.base import BaseCommand

from sorteos.models import Sorteo
from jugadas.views import obtener_configuracion_sorteo


# Claves explícitas conocidas en la configuración actual de Apostar.
# Se conservan variantes distintas porque el código las consume de forma
# diferente; esta auditoría no las convierte ni las corrige.
CLAVES_CONOCIDAS = {
    "pick2", "pick3", "pick4", "pick5",
    "pf", "fijo", "corridos", "corrido1", "corrido2",
    "parlet", "candado", "vs", "vs100",
    "vspf", "vspick2", "pick2vspf",
    "centenas corridas", "centena corrida1", "centena corrida2",
    "posicion", "tripleta", "superparlet", "par frontal",
}

# Claves consultadas directamente por la función de Apostar.
CLAVES_CONSUMIDAS_APOSTAR = {
    "pick2", "pick3", "pick4", "pick5", "pf", "fijo", "corridos",
    "parlet", "candado", "vs", "vs100", "vspf", "vspick2",
    "pick2vspf", "centenas corridas", "posicion", "tripleta",
}

class Command(BaseCommand):
    help = "Audita Sorteo.formas_juego sin modificar datos."

    def add_arguments(self, parser):
        parser.add_argument(
            "--incluir-inactivos",
            action="store_true",
            help="Incluye también sorteos inactivos.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Imprime el informe como JSON.",
        )

    def handle(self, *args, **options):
        sorteos = Sorteo.objects.all().order_by("nombre")
        if not options["incluir_inactivos"]:
            sorteos = sorteos.filter(activo=True)

        informe = []
        totales = Counter()

        for sorteo in sorteos:
            raw = sorteo.formas_juego
            problemas = []
            if raw is None:
                raw = []
            if not isinstance(raw, list):
                problemas.append("formas_juego_no_es_lista")
                claves = []
            else:
                claves = [
                    item.strip().lower()
                    for item in raw
                    if isinstance(item, str) and item.strip()
                ]
                if len(claves) != len(raw):
                    problemas.append("elementos_vacios_o_no_textuales")

            conteo = Counter(claves)
            duplicadas = sorted(clave for clave, n in conteo.items() if n > 1)
            desconocidas = sorted(set(claves) - CLAVES_CONOCIDAS)
            no_consumidas = sorted(set(claves) - CLAVES_CONSUMIDAS_APOSTAR)
            if duplicadas:
                problemas.append("claves_duplicadas")
            if desconocidas:
                problemas.append("claves_no_reconocidas")
            if no_consumidas:
                problemas.append("claves_no_consumidas_por_apostar")

            nombre = sorteo.nombre.strip().lower()
            excepciones = []
            derivadas = []
            if "florida" in nombre:
                excepciones.append("regla_por_nombre: florida_activa_todas_las_formas")
            if nombre in {"quemaito", "quinielón", "quinielon"}:
                excepciones.append("regla_por_nombre: solo_fijo")
            if "fijo" in claves:
                derivadas.extend(["parlet", "vs100"])
            if "parlet" in claves or "fijo" in claves:
                derivadas.extend(["candado", "vs"])

            if not claves:
                problemas.append("sin_modalidades_explicitas")

            # Usa la misma función que consume Apostar para calcular lo visible.
            if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
                configuracion = obtener_configuracion_sorteo(sorteo)
                efectivas = sorted(
                    clave for clave, habilitada in configuracion["config"].items()
                    if habilitada
                )
            else:
                efectivas = []

            registro = {
                "id": sorteo.id,
                "nombre": sorteo.nombre,
                "activo": sorteo.activo,
                "formas_explicitas": claves,
                "duplicadas": duplicadas,
                "desconocidas": desconocidas,
                "claves_no_consumidas_por_apostar": no_consumidas,
                "excepciones_por_nombre": excepciones,
                "modalidades_derivadas_por_reglas": sorted(set(derivadas)),
                "modalidades_efectivas_en_apostar": efectivas,
                "problemas": sorted(set(problemas)),
            }
            informe.append(registro)
            totales["sorteos"] += 1
            totales["con_problemas"] += bool(registro["problemas"])
            totales["sin_modalidades"] += "sin_modalidades_explicitas" in problemas
            totales["con_excepcion_nombre"] += bool(excepciones)
            totales["con_derivadas"] += bool(derivadas)
            totales["claves_desconocidas"] += len(desconocidas)
            totales["claves_no_consumidas"] += len(no_consumidas)
            totales["claves_duplicadas"] += len(duplicadas)

        if options["as_json"]:
            self.stdout.write(json.dumps({
                "solo_lectura": True,
                "totales": dict(totales),
                "sorteos": informe,
            }, ensure_ascii=False, indent=2))
            return

        self.stdout.write(self.style.SUCCESS(
            "AUDITORÍA SOLO LECTURA — no se modificó ningún registro"
        ))
        self.stdout.write(
            f"Sorteos: {totales['sorteos']} | Con alertas: {totales['con_problemas']} | "
            f"Sin modalidades: {totales['sin_modalidades']} | "
            f"Excepción por nombre: {totales['con_excepcion_nombre']} | "
            f"Con derivadas: {totales['con_derivadas']}"
        )
        for item in informe:
            self.stdout.write(
                f"\n[{item['id']}] {item['nombre']} "
                f"({'activo' if item['activo'] else 'inactivo'})"
            )
            self.stdout.write(
                "  Explícitas: " + (", ".join(item["formas_explicitas"]) or "NINGUNA")
            )
            if item["duplicadas"]:
                self.stdout.write(self.style.WARNING(
                    "  Duplicadas: " + ", ".join(item["duplicadas"])
                ))
            if item["desconocidas"]:
                self.stdout.write(self.style.ERROR(
                    "  No reconocidas: " + ", ".join(item["desconocidas"])
                ))
            if item["claves_no_consumidas_por_apostar"]:
                self.stdout.write(self.style.WARNING(
                    "  Guardadas pero no consumidas por Apostar: " +
                    ", ".join(item["claves_no_consumidas_por_apostar"])
                ))
            if item["excepciones_por_nombre"]:
                self.stdout.write(self.style.WARNING(
                    "  Excepciones: " + "; ".join(item["excepciones_por_nombre"])
                ))
            if item["modalidades_derivadas_por_reglas"]:
                self.stdout.write(
                    "  Derivadas: " + ", ".join(item["modalidades_derivadas_por_reglas"])
                )
            self.stdout.write(
                "  Efectivas en Apostar: " +
                (", ".join(item["modalidades_efectivas_en_apostar"]) or "NINGUNA")
            )
            if item["problemas"]:
                self.stdout.write(self.style.WARNING(
                    "  Alertas: " + ", ".join(item["problemas"])
                ))
