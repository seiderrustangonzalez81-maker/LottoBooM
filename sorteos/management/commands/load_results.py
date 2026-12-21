import requests
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_date
from django.contrib.auth.models import User
from sorteos.models import Sorteo
from resultados.models import Resultado
from resultados.views import procesar_resultado

URL_JSON = "https://raw.githubusercontent.com/seiderrustangonzalez81-maker/LottoBooM/main/resultados.json"

MAPEO_NOMBRES = {
    # DOMINICANAS Y OTRAS
    "Anguilla 8AM": "Anguila 8 AM", "Anguilla 9AM": "Anguila 9 AM",
    "Anguilla 10AM": "Anguila 10 AM", "Anguilla 11AM": "Anguila 11 AM",
    "Anguilla 12PM": "Anguila 12 PM", "Anguilla 1PM": "Anguila 1 PM",
    "Anguilla 2PM": "Anguila 2 PM", "Anguilla 3PM": "Anguila 3 PM",
    "Anguilla 4PM": "Anguila 4 PM", "Anguilla 5PM": "Anguila 5 PM",
    "Anguilla 6PM": "Anguila 6 PM", "Anguilla 7PM": "Anguila 7 PM",
    "Anguilla 8PM": "Anguila 8 PM", "Anguilla 9PM": "Anguila 9 PM",
    "Haiti Bolet 9:30 AM": "Haití 1", "Haiti Bolet 10:30 AM": "Haití 2",
    "Haiti Bolet 11:30 AM": "Haití 3", "Haiti Bolet 5:30 PM": "Haití 4",
    "Haiti Bolet 6:30 PM": "Haití 5", "Haiti Bolet 7:30 PM": "Haití 6",
    "Nacional Gana Más": "Nacional Gana Más", "Nacional Noche": "Nacional Noche",
    "Leidsa": "Leidsa 8:55 PM", "Loteka Tarde": "Loteka 1:30 PM", "Loteka": "Loteka 7:55 PM", "Loteka 7:50 PM": "Loteka 7:55 PM",
    "La Primera": "Primera", "La Primera Noche": "La Primera Noche",
    "La Suerte": "Suerte 12:30 PM", "La Suerte 6PM": "Suerte 6 PM",
    "LoteDom": "Lotedom", "LoteDom Noche": "Lotedom Noche",
    "King Lottery Día": "King Lottery 12:30 PM", "King Lottery Noche": "King Lottery 7:30 PM",
    "El Quemaito Mayor": "Quemaito", "El Quemaito Mayor Noche": "El Quemaito Mayor Noche",
    "El Quinielón Día": "Quinielón", "El Quinielón Noche": "El Quinielón Noche",
    "Real": "Real 12:50 PM", "Real Noche": "Real Noche",

    # USA - aliases de origen y destinos canónicos; la fuente se valida por proveedor
    "Texas 1:20 PM": "Texas 1:20 PM", "Texas 10:12 PM": "Texas 11 PM", "Texas 11 AM": "Texas 11 AM",
    "Texas 7 PM": "Texas 7 PM", "Texas 11 PM": "Texas 11 PM",
    "Florida 1:30 PM": "Florida 1:30 PM", "Florida 1:35 PM": "Florida 1:30 PM",
    "Florida 9:45 PM": "Florida 9:45 PM", "Florida 9:50 PM": "Florida 9:45 PM",
    "New York 2:30 PM": "New York 2:30 PM", "New York 10:30 PM": "New York 10:30 PM",
    "New Jersey 12:50 PM": "New Jersey 12:50 PM", "New Jersey 10:57 PM": "New Jersey 10:50 PM",
    "New Jersey 10:50 PM": "New Jersey 10:50 PM",
    "Georgia 12:29 PM": "Georgia 12:30 PM",
    "Georgia 12:30 PM": "Georgia 12:30 PM",
    "Georgia 6:59 PM": "Georgia 7 PM",                    # ⬅️ BUG B CORREGIDO (Evening)
    "Georgia 11:34 PM": "Georgia 11:40 PM",               # ⬅️ BUG A CORREGIDO (Night)
    "Tennessee 10:20 AM": "Tennessee 10:20 AM", "Tennessee 1:20 PM": "Tennessee 1:20 PM", "Tennessee 6:30 PM": "Tennessee 7:20 PM",
    "Tennessee 10:20 AM": "Tennessee 10:20 AM", "Tennessee 1:20 PM": "Tennessee 1:20 PM",
    "Tennessee 7:20 PM": "Tennessee 7:20 PM",

    # USA - Enloteria (Fallback para Fijo y Corridos)
    "Florida Tarde": "Florida 9:45 PM",
    "New York Tarde": "New York 10:30 PM",
    "New Jersey Tarde": "New Jersey 10:50 PM",
    "Georgia Tarde": "Georgia 7 PM",
    "Texas Tarde": "Texas 7 PM",
    "Tennessee Día": "Tennessee 1:20 PM",
}


# Lista cerrada de fuentes oficiales autorizadas para escribir resultados y calcular premios.
FUENTES_OFICIALES_PICK = (
    "king_lottery_official",
    "georgia_lottery_official",
    "florida_lottery_official",
    "texas_lottery_official",
    "nj_lottery_official",
    "tennessee_lottery_official",
    "ny_state_gaming_commission",
)

FUENTES_OFICIALES_TRADICIONAL = (
    "haiti_bolet_official",
)

FUENTES_OFICIALES_MIXTAS = (
    "king_lottery_official",
)

FUENTES_OFICIALES = FUENTES_OFICIALES_PICK + FUENTES_OFICIALES_TRADICIONAL

TZ_CUBA = ZoneInfo('America/Havana')
TZ_ESTE = ZoneInfo('America/New_York')
DIAS_ES = {0: 'lunes', 1: 'martes', 2: 'miercoles', 3: 'jueves', 4: 'viernes', 5: 'sabado', 6: 'domingo'}

def normalizar_texto(texto):
    if not texto: return ""
    texto = unicodedata.normalize('NFD', str(texto))
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    return texto.lower().strip()

def temporada_actual():
    # FIX_CARIBE_UTC4_2027: Cuba y Rep. Dominicana mantienen UTC-4 hasta nov 2027.
    # No aplicar cambio de horario para sorteos del Caribe.
    return 'verano'

def fecha_operativa_cuba(ahora_cuba):
    """Día operativo compartido con scraper.py: 01:00 a 00:59 del día siguiente."""
    return (ahora_cuba - timedelta(hours=1)).date()

def sorteo_corre_hoy(sorteo, dia_actual, temporada):
    """Solo permite importar si existe un horario explícito para temporada y día."""
    horarios = sorteo.horarios
    if not isinstance(horarios, dict) or not horarios:
        return False
    bloque = horarios.get(temporada)
    if not isinstance(bloque, dict) or not bloque:
        return False
    valor = bloque.get(dia_actual)
    return bool(valor and str(valor).strip())


def validar_numeros_oficiales(pick2, pick3, pick4, pick5):
    """Rechaza resultados vacíos o con longitud/caracteres inválidos."""
    campos = (
        ("Pick2", pick2, 2),
        ("Pick3", pick3, 3),
        ("Pick4", pick4, 4),
        ("Pick5", pick5, 5),
    )
    presentes = 0
    for nombre, valor, longitud in campos:
        valor = str(valor or "").strip()
        if not valor:
            continue
        presentes += 1
        if not valor.isdigit() or len(valor) != longitud:
            return False, f"{nombre} inválido: se esperaba {longitud} dígitos."
    if not presentes:
        return False, "la fuente oficial todavía no publicó números ganadores."
    return True, ""


def validar_numeros_tradicionales(fijo, corrido1, corrido2):
    """Exige las tres posiciones de dos dígitos para fuentes tradicionales."""
    campos = (("Fijo", fijo), ("Corrido 1", corrido1), ("Corrido 2", corrido2))
    for nombre, valor in campos:
        valor = str(valor or "").strip()
        if not valor.isdigit() or len(valor) != 2:
            return False, f"{nombre} inválido: se esperaban dos dígitos."
    return True, ""


def calcular_derivados(pick2, pick3, pick4, fijo, c1, c2):
    """Replica la lógica del frontend crear_resultado.html"""
    pf = ""
    if pick3 and len(pick3) >= 2:
        pf = pick3[:2].zfill(2)
    elif pick2 and len(pick2) >= 2:
        pf = pick2.zfill(2)

    centena1 = ""
    centena2 = ""
    if pick3 and len(pick3) == 3 and c1 and len(c1) == 2:
        centena1 = pick3[2] + c1
    if pick3 and len(pick3) == 3 and c2 and len(c2) == 2:
        d1 = int(pick3[0])
        d3 = int(pick3[2])
        centena2 = str((d1 + d3) % 10) + c2

    fijos_list = [f for f in [fijo, c1, c2] if f and len(f) == 2]

    parlets = set()
    for i in range(len(fijos_list)):
        for j in range(i+1, len(fijos_list)):
            if fijos_list[i] != fijos_list[j]:
                parlets.add(fijos_list[i] + 'x' + fijos_list[j])
                parlets.add(fijos_list[j] + 'x' + fijos_list[i])
    parlet_str = "  ".join(sorted(parlets))

    posicion = ""
    tripleta = ""
    if fijo and c1 and c2:
        posicion = f"{fijo} {c1} {c2}"
        tripleta = posicion

    vspf_arr = []
    if pf:
        for n in fijos_list:
            if n != pf:
                vspf_arr.append(pf + 'x' + n)
    vspf_str = "  ".join(sorted(vspf_arr))

    vspick2_arr = []
    if pick2 and len(pick2) == 2:
        for n in fijos_list:
            if n != pick2:
                vspick2_arr.append(pick2 + 'x' + n)
    vspick2_str = "  ".join(sorted(vspick2_arr))

    pick2vspf_str = ""
    if pick2 and len(pick2) == 2 and pf and pick2 != pf:
        pick2vspf_str = pf + 'x' + pick2

    return {
        'pf': pf,
        'centena_corrida_1': centena1,
        'centena_corrida_2': centena2,
        'parlet': parlet_str,
        'posicion': posicion,
        'tripleta': tripleta,
        'vspf': vspf_str,
        'vspick2': vspick2_str,
        'pick2vspf': pick2vspf_str
    }

class FakeRequest:
    def __init__(self, user): self.user = user

class Command(BaseCommand):
    help = "Carga resultados y calcula premios."

    def handle(self, *args, **kwargs):
        try:
            resp = requests.get(URL_JSON, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Error descargando JSON: {e}"))
            return

        admin = User.objects.filter(is_superuser=True).first()
        if not admin:
            self.stdout.write(self.style.ERROR("No hay superusuario. Abortando."))
            return
        req = FakeRequest(admin)

        mapeo_normalizado = {normalizar_texto(k): v for k, v in MAPEO_NOMBRES.items()}
        ahora_cuba = datetime.now(TZ_CUBA)
        hoy_cuba = fecha_operativa_cuba(ahora_cuba)
        dia_actual = DIAS_ES[ahora_cuba.weekday()]
        temporada = temporada_actual()

        self.stdout.write(f"Día actual: {dia_actual} | Temporada: {temporada}")
        self.stdout.write(f"Fecha operativa Cuba: {hoy_cuba}")

        creados = actualizados = errores = premios_ok = 0
        sin_mapeo = sorteo_no_encontrado = sin_numeros = 0

        for item in data:
            nombre_web = item.get("sorteo_nombre", "").strip()
            if not nombre_web:
                continue

            nombre_db = (MAPEO_NOMBRES.get(nombre_web) or mapeo_normalizado.get(normalizar_texto(nombre_web)))
            if not nombre_db:
                sin_mapeo += 1
                self.stdout.write(self.style.WARNING(
                    f"⚠️ Resultado omitido: no existe alias para '{nombre_web}'."
                ))
                continue

            sorteo = Sorteo.objects.filter(nombre__iexact=nombre_db).first()
            if not sorteo:
                sorteo_no_encontrado += 1
                self.stdout.write(self.style.WARNING(
                    f"⚠️ Resultado omitido: el alias '{nombre_web}' apunta a "
                    f"'{nombre_db}', pero ese sorteo no existe en la base de datos."
                ))
                continue
            if not sorteo_corre_hoy(sorteo, dia_actual, temporada):
                continue

            fecha = parse_date(item.get("fecha", ""))
            if not fecha or fecha > hoy_cuba:
                continue

            fuente = item.get("fuente", "")
            if fuente not in FUENTES_OFICIALES:
                self.stdout.write(self.style.WARNING(
                    f"⏭️ Resultado omitido: fuente no autorizada '{fuente}' para '{nombre_web}'."
                ))
                continue

            # Todas las fuentes aceptadas son oficiales y deben pertenecer al día operativo.
            if fecha != hoy_cuba:
                self.stdout.write(self.style.WARNING(
                    f"⏭️ Descartado {nombre_web} [{fecha}] (no pertenece al día operativo {hoy_cuba})"
                ))
                continue

            resultado_existente = Resultado.objects.filter(sorteo=sorteo, fecha=fecha).first()

            pick2_val = pick3_val = pick4_val = pick5_val = ''
            fijo_val = corrido1_val = corrido2_val = ''

            if fuente in FUENTES_OFICIALES_PICK:
                pick2_val = str(item.get("pick2") or "").strip()
                pick3_val = str(item.get("pick3") or "").strip()
                pick4_val = str(item.get("pick4") or "").strip()
                pick5_val = str(item.get("pick5") or "").strip()

                if not pick3_val and item.get("numeros"):
                    raw_nums = [str(x).strip() for x in item.get("numeros")]
                    if len(raw_nums) >= 2: pick2_val = "".join(raw_nums[:2])
                    if len(raw_nums) >= 3: pick3_val = "".join(raw_nums[:3])
                    if len(raw_nums) >= 4: pick4_val = "".join(raw_nums[:4])
                    if len(raw_nums) >= 5: pick5_val = "".join(raw_nums[:5])

                if pick3_val and len(pick3_val) >= 3:
                    fijo_val = pick3_val[-2:].zfill(2)
                    corrido1_val = pick3_val[:2].zfill(2)
                    corrido2_val = (pick3_val[0] + pick3_val[2]).zfill(2)

                numeros_validos, motivo_numeros = validar_numeros_oficiales(
                    pick2_val, pick3_val, pick4_val, pick5_val
                )
                if fuente in FUENTES_OFICIALES_MIXTAS:
                    fijo_val = str(item.get("fijo") or "").strip()
                    corrido1_val = str(item.get("corrido_1") or "").strip()
                    corrido2_val = str(item.get("corrido_2") or "").strip()
                    tradicionales_validos, motivo_tradicional = (
                        validar_numeros_tradicionales(
                            fijo_val, corrido1_val, corrido2_val
                        )
                    )
                    if not pick3_val or len(pick3_val) != 3:
                        numeros_validos = False
                        motivo_numeros = "Pick 3 oficial inválido para fuente mixta."
                    elif not tradicionales_validos:
                        numeros_validos = False
                        motivo_numeros = motivo_tradicional
            else:
                fijo_val = str(item.get("fijo") or "").strip()
                corrido1_val = str(item.get("corrido_1") or "").strip()
                corrido2_val = str(item.get("corrido_2") or "").strip()
                numeros_validos, motivo_numeros = validar_numeros_tradicionales(
                    fijo_val, corrido1_val, corrido2_val
                )
            if not numeros_validos:
                sin_numeros += 1
                self.stdout.write(self.style.WARNING(
                    f"⏭️ Resultado omitido para '{nombre_web}': {motivo_numeros}"
                ))
                continue

            derivados = calcular_derivados(pick2_val, pick3_val, pick4_val, fijo_val, corrido1_val, corrido2_val)

            datos = {
                'sorteo': sorteo, 'fecha': fecha, 'hora': sorteo.hora_salida,
                'pick2': pick2_val, 'pick3': pick3_val, 'pick4': pick4_val, 'pick5': pick5_val,
                'fijo': fijo_val, 'corrido_1': corrido1_val, 'corrido_2': corrido2_val,
                'pf': derivados['pf'],
                'centena_corrida_1': derivados['centena_corrida_1'],
                'centena_corrida_2': derivados['centena_corrida_2'],
                'parlet': derivados['parlet'],
                'posicion': derivados['posicion'],
                'tripleta': derivados['tripleta'],
                'vspf': derivados['vspf'],
                'vspick2': derivados['vspick2'],
                'pick2vspf': derivados['pick2vspf'],
            }

            try:
                resultado_obj, premios_count = procesar_resultado(req, datos, resultado_existente=resultado_existente)
                resultado_obj.metadata = resultado_obj.metadata or {}
                resultado_obj.metadata['fuente'] = fuente
                resultado_obj.procesamiento_estado = 'completado'
                resultado_obj.save(update_fields=['metadata', 'procesamiento_estado'])

                if resultado_existente:
                    actualizados += 1
                else:
                    creados += 1
                premios_ok += 1

                self.stdout.write(self.style.SUCCESS(
                    f"✅ {nombre_db} [{fecha}] ({fuente}) -> P3={pick3_val or '-'} P2={pick2_val or '-'} P4={pick4_val or '-'} P5={pick5_val or '-'} F={fijo_val or '-'} C1={corrido1_val or '-'} C2={corrido2_val or '-'} (premios: {premios_count})"
                ))

            except Exception as e:
                errores += 1
                self.stdout.write(self.style.ERROR(f"❌ Error procesando '{nombre_web}': {str(e)}"))

        self.stdout.write(self.style.SUCCESS(
            f"\nResumen Final -> Creados={creados}, Actualizados={actualizados}, "
            f"Premios OK={premios_ok}, Errores={errores}, "
            f"Sin mapeo={sin_mapeo}, Sorteo no encontrado={sorteo_no_encontrado}, "
            f"Sin números válidos={sin_numeros}"
        ))

if __name__ == "__main__":
    pass