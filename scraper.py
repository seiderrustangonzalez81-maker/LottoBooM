import json
import os
import time
import re
from io import BytesIO
import requests
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

TZ_CUBA = ZoneInfo("America/Havana")
TZ_ESTE = ZoneInfo("America/New_York")
TZ_RD = ZoneInfo("America/Santo_Domingo")

# Cuba decidió mantener UTC-4 durante el período indicado.
# El override evita depender de que la imagen de Ubuntu/GitHub tenga
# actualizada la base IANA para esta decisión temporal.
CUBA_UTC4_DESDE_UTC = datetime(2026, 11, 1, 5, 0, tzinfo=timezone.utc)
CUBA_UTC4_HASTA_UTC = datetime(2027, 11, 7, 5, 0, tzinfo=timezone.utc)  # límite exclusivo
CUBA_UTC4 = timezone(timedelta(hours=-4), name="Cuba-UTC-4")

# Hora local oficial usada para calcular la fecha de cada sorteo estadounidense.
# Tennessee se usa Central (zona de Nashville); Florida se usa Eastern,
# que es la zona con la que se publican los horarios de los sorteos.
ZONAS_ESTADOS = {
    "Florida": ZoneInfo("America/New_York"),
    "Texas": ZoneInfo("America/Chicago"),
    "New York": ZoneInfo("America/New_York"),
    "New Jersey": ZoneInfo("America/New_York"),
    "Georgia": ZoneInfo("America/New_York"),
    "Tennessee": ZoneInfo("America/Chicago"),
}

URL_MAIN = "https://enloteria.com/resultados-loterias-hoy"
URL_QUEMAITO = "https://enloteria.com/resultados-el-quemaito-mayor-hoy"
URL_QUINIELON = "https://enloteria.com/resultados-el-quinielon-dia-hoy"
ARCHIVO_JSON = "resultados.json"

# Presupuesto por página de LotteryUSA. Con las 6 URLs restantes,
# dos intentos y una pausa entre intentos, el peor caso de navegación
# queda por debajo de 15 minutos y deja margen para las otras fuentes.
LOTTERYUSA_MAX_ATTEMPTS = 2
LOTTERYUSA_NAVIGATION_TIMEOUT_MS = 12000
LOTTERYUSA_CARD_WAIT_MS = 1200
LOTTERYUSA_RETRY_DELAY_SECONDS = 1


# Matriz maestra de los sorteos que la aplicación espera (53 nombres).
# Se usa para auditar cobertura: no bloquea la publicación de resultados parciales.
SORTEOS_ESPERADOS = [
    "Anguila 8 AM", "Anguila 9 AM", "Haití 1", "Anguila 10 AM",
    "Tennessee 10:20 AM", "Haití 2", "Anguila 11 AM", "Texas 11 AM",
    "Haití 3", "Lotedom", "Quemaito", "Anguila 12 PM", "Primera",
    "Quinielón", "Suerte 12:30 PM", "King Lottery 12:30 PM",
    "Georgia 12:30 PM", "Real 12:50 PM", "New Yol Real 12:50 PM",
    "New Jersey 12:50 PM", "Anguila 1 PM", "Tennessee 1:20 PM",
    "Texas 1:20 PM", "Florida 1:30 PM", "Anguila 2 PM",
    "Gana Más 2:30 PM", "New York 2:30 PM", "Anguila 3 PM",
    "Anguila 4 PM", "Anguila 5 PM", "Haití 4", "Suerte 6 PM",
    "Anguila 6 PM", "Haití 5", "Anguila 7 PM", "Primera 7 PM",
    "Georgia 7 PM", "Texas 7 PM", "Tennessee 7:20 PM",
    "King Lottery 7:30 PM", "Haití 6", "Loteka 7:55 PM", "Tok 3",
    "Anguila 8 PM", "Nacional", "Leidsa 8:55 PM", "Pega 3+",
    "Anguila 9 PM", "Florida 9:45 PM", "New York 10:30 PM",
    "New Jersey 10:50 PM", "Texas 11 PM", "Georgia 11:40 PM",
]
# Alias inequívocos observados en los nombres publicados por EnLoteria.
# No se incluyen nombres genéricos que puedan corresponder a más de un horario.
ALIAS_SORTEOS = {
    "anguilla 8am": "Anguila 8 AM",
    "anguilla 9am": "Anguila 9 AM",
    "anguilla 10am": "Anguila 10 AM",
    "anguilla 11am": "Anguila 11 AM",
    "anguilla 12pm": "Anguila 12 PM",
    "anguilla 1pm": "Anguila 1 PM",
    "haiti bolet 9:30 am": "Haití 1",
    "haiti bolet 10:30 am": "Haití 2",
    "haiti bolet 11:30 am": "Haití 3",
    "el quemaito mayor": "Quemaito",
    "el quinielon dia": "Quinielón",
    "king lottery día": "King Lottery 12:30 PM",
    "la suerte": "Suerte 12:30 PM",
    "real": "Real 12:50 PM",
    "lotedom": "Lotedom",
    "la primera": "Primera",
    "florida 1:35 pm": "Florida 1:30 PM",
    "florida 9:50 pm": "Florida 9:45 PM",
    "texas 10:12 pm": "Texas 11 PM",
    "new jersey 10:57 pm": "New Jersey 10:50 PM",
    "tennessee 6:30 pm": "Tennessee 7:20 PM",
    "georgia 12:29 pm": "Georgia 12:30 PM",
    "georgia 6:59 pm": "Georgia 7 PM",
    "georgia 11:34 pm": "Georgia 11:40 PM",
}

URL_CONECTATE = "https://www.conectate.com.do/loterias/"

URLS_MULTI = {
    "Georgia 12:30 PM": {
        "pick3": ["https://www.lotteryusa.com/georgia/midday-3/"],
        "pick4": ["https://www.lotteryusa.com/georgia/midday-4/"],
    },
    "Georgia 6:59 PM": {
        "pick3": ["https://www.lotteryusa.com/georgia/cash-3-evening/"],
        "pick4": ["https://www.lotteryusa.com/georgia/cash-4-evening/"],
    },
    "Georgia 11:34 PM": {
        "pick3": ["https://www.lotteryusa.com/georgia/cash-3/"],
        "pick4": ["https://www.lotteryusa.com/georgia/cash-4/"],
    },
}

FLORIDA_PDF_URLS = {
    "pick2": "https://files.floridalottery.com/exptkt/pick2_winning-numbers-history.pdf",
    "pick3": "https://files.floridalottery.com/exptkt/pick3_winning-numbers-history.pdf",
    "pick4": "https://files.floridalottery.com/exptkt/pick4_winning-numbers-history.pdf",
    "pick5": "https://files.floridalottery.com/exptkt/pick5_winning-numbers-history.pdf",
}

TEXAS_OFFICIAL_URLS = {
    "pick3": "https://www.texaslottery.com/export/sites/lottery/Games/Pick_3/",
    "pick4": "https://www.texaslottery.com/export/sites/lottery/Games/Daily_4/",
}

NJ_OFFICIAL_URLS = {
    "pick3": "https://www.njlottery.com/en-us/drawgames/pick3.html",
    "pick4": "https://www.njlottery.com/en-us/drawgames/pick4.html",
}

NY_OFFICIAL_API_URL = "https://data.ny.gov/resource/hsys-3def.json"

TENNESSEE_OFFICIAL_URLS = {
    "pick3": "https://tnlottery.com/winning-numbers/cash3/",
    "pick4": "https://tnlottery.com/winning-numbers/cash4/",
}

NOMBRES_IGNORADOS = {
    "Georgia Día", "Georgia Tarde", "Florida Tarde", "Florida Noche",
    "New York Tarde", "New Jersey Tarde", "Texas Tarde", "Tennessee Día",
}

def obtener_hora_cuba(ahora_utc=None):
    """Hora cubana correcta, usando UTC-4 durante la decisión temporal vigente."""
    ahora_utc = ahora_utc or datetime.now(timezone.utc)
    if ahora_utc.tzinfo is None:
        ahora_utc = ahora_utc.replace(tzinfo=timezone.utc)
    instante_utc = ahora_utc.astimezone(timezone.utc)
    if CUBA_UTC4_DESDE_UTC <= instante_utc < CUBA_UTC4_HASTA_UTC:
        return ahora_utc.astimezone(CUBA_UTC4)
    return ahora_utc.astimezone(TZ_CUBA)

def convertir_a_cuba(fecha_hora_aware):
    """Convierte un instante con zona horaria a la hora vigente de Cuba."""
    return obtener_hora_cuba(fecha_hora_aware.astimezone(timezone.utc))

def fecha_cuba():
    return obtener_hora_cuba().strftime("%Y-%m-%d")

def fecha_este():
    return datetime.now(TZ_ESTE).strftime("%Y-%m-%d")

HORAS_POR_PALABRA = {
    'MADRUGADA': 3, 'DIA': 12, 'DÍA': 12, 'MEDIODIA': 12, 'MEDIODÍA': 12,
    'TARDE': 15, 'NOCHE': 21, 'MAYOR': 21,
}

def parsear_hora_sorteo(nombre):
    m = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(AM|PM)', nombre, re.IGNORECASE)
    if m:
        hora = int(m.group(1))
        minuto = int(m.group(2)) if m.group(2) else 0
        ampm = m.group(3).upper()
        if ampm == 'PM' and hora != 12:
            hora += 12
        elif ampm == 'AM' and hora == 12:
            hora = 0
        return (hora, minuto)
    nombre_upper = nombre.upper()
    for palabra, hora in HORAS_POR_PALABRA.items():
        if palabra in nombre_upper:
            return (hora, 0)
    return None

def fecha_operativa_cuba(instante):
    """Día operativo: 01:00 a 00:59 del día calendario siguiente, hora Cuba."""
    hora_cuba = convertir_a_cuba(instante) if instante.tzinfo else instante.replace(tzinfo=TZ_CUBA)
    return (hora_cuba - timedelta(hours=1)).date().isoformat()


def fecha_operativa_actual(ahora=None):
    ahora = ahora or obtener_hora_cuba()
    return fecha_operativa_cuba(ahora)


def calcular_fecha_sorteo_enloteria(nombre):
    ahora_cuba = obtener_hora_cuba()
    hora_sorteo = parsear_hora_sorteo(nombre)
    if hora_sorteo:
        hora, minuto = hora_sorteo
        candidato = ahora_cuba.replace(hour=hora, minute=minuto, second=0, microsecond=0)
        if candidato > ahora_cuba:
            candidato -= timedelta(days=1)
        return fecha_operativa_cuba(candidato)
    return fecha_operativa_cuba(ahora_cuba)


def zona_horaria_sorteo_usa(nombre_db):
    for estado, zona in ZONAS_ESTADOS.items():
        if nombre_db.startswith(estado):
            return zona
    return TZ_ESTE


def calcular_fechas_esperadas_usa(nombre_db):
    """Retorna fecha local de la tarjeta y día operativo Cuba del sorteo."""
    hora_sorteo = parsear_hora_sorteo(nombre_db)
    zona = zona_horaria_sorteo_usa(nombre_db)
    ahora_local = datetime.now(zona)
    if not hora_sorteo:
        instante_sorteo = datetime.combine(ahora_local.date(), datetime.min.time(), tzinfo=zona)
    else:
        hora, minuto = hora_sorteo
        hoy_sorteo = ahora_local.replace(hour=hora, minute=minuto, second=0, microsecond=0)
        ayer_sorteo = hoy_sorteo - timedelta(days=1)
        # Elegir la ocurrencia que pertenece al día operativo vigente en Cuba.
        dia_operativo = fecha_operativa_actual()
        candidatos = (hoy_sorteo, ayer_sorteo)
        validos = [x for x in candidatos if fecha_operativa_cuba(x) == dia_operativo]
        instante_sorteo = validos[0] if validos else (hoy_sorteo if ahora_local >= hoy_sorteo else ayer_sorteo)
    fecha_local = instante_sorteo.date()
    fecha_cuba_sorteo = fecha_operativa_cuba(instante_sorteo)
    return fecha_local.strftime("%Y-%m-%d"), fecha_cuba_sorteo


def calcular_fecha_esperada_usa(nombre_db):
    # Mantiene la fecha almacenada alineada con la fecha cubana del instante del sorteo.
    return calcular_fechas_esperadas_usa(nombre_db)[1]

def normalizar_nombre(nombre):
    return " ".join(nombre.split())


def canonicalizar_nombre_sorteo(nombre):
    nombre = normalizar_nombre(str(nombre or ""))
    return ALIAS_SORTEOS.get(nombre.casefold(), nombre)


MESES_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
    "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}


def extraer_fecha_resultado_enloteria(soup):
    """Lee la fecha del primer resultado publicado en la página de EnLoteria."""
    texto = soup.get_text(" ", strip=True)
    patron = (
        r"\b(?:(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)\s+)?"
        r"(\d{1,2})\s+de\s+"
        r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"
        r"\s*,?\s*(?:de\s+)?(\d{4})\b"
    )
    coincidencia = re.search(patron, texto, re.IGNORECASE)
    if not coincidencia:
        return None
    dia, mes, anio = coincidencia.groups()
    try:
        return datetime(int(anio), MESES_ES[mes.casefold()], int(dia)).date().isoformat()
    except (KeyError, ValueError):
        return None

def extraer_resultado_reciente_enloteria(soup):
    """Extrae solo el primer resultado publicado, no mezcla días del histórico."""
    fecha = extraer_fecha_resultado_enloteria(soup)
    numeros = extraer_numeros_validos(soup)
    if not fecha or not numeros:
        return None
    # Las páginas de Quemaito Mayor y Quinielón Día publican un número
    # por tarjeta; los elementos siguientes corresponden a días anteriores.
    return {"fecha": fecha, "numeros": numeros[:1]}


def extraer_numeros_validos(tarjeta_o_soup):
    bolas = tarjeta_o_soup.find_all(class_="result-number")
    if not bolas:
        for clase in ("result-number__ball", "draw-result-number", "result__number", "numero-resultado"):
            bolas = tarjeta_o_soup.find_all(class_=clase)
            if bolas:
                break
    numeros = []
    for b in bolas:
        texto = b.get_text(strip=True)
        if texto.isdigit() and len(texto) >= 2:
            numeros.append(texto)
    return numeros[:4]

def scroll_hasta_estabilizar(page, max_intentos=20, pausa_ms=3000):
    previas = -1
    comprobaciones_estables = 0
    actuales = 0
    for _ in range(max_intentos):
        actuales = page.locator('div[data-lottery-name]').count()
        if actuales == previas:
            comprobaciones_estables += 1
        else:
            comprobaciones_estables = 0
        if comprobaciones_estables >= 3:
            print(f"  ✅ Scroll completado. Tarjetas: {actuales}")
            return
        previas = actuales
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(pausa_ms)
    print(f"  ⚠️ Máximo de scrolls alcanzado. Tarjetas: {actuales}")

def scrape_principal(page):
    print("Extrayendo enloteria (principal)...")
    resultados = []
    try:
        page.goto(URL_MAIN, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        scroll_hasta_estabilizar(page)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(1000)
    except Exception as e:
        print(f"  Error en scroll principal: {e}")

    soup = BeautifulSoup(page.content(), "html.parser")
    tarjetas = soup.find_all("div", attrs={"data-lottery-name": True})
    print(f"  Tarjetas encontradas: {len(tarjetas)}")

    for tarjeta in tarjetas:
        try:
            nombre = normalizar_nombre(tarjeta.get("data-lottery-name", "").strip())
            if not nombre or nombre in NOMBRES_IGNORADOS:
                continue
            numeros = extraer_numeros_validos(tarjeta)
            if numeros and len(numeros) >= 2:
                resultados.append({
                    "sorteo_nombre": nombre,
                    "numeros": numeros,
                    "fecha": calcular_fecha_sorteo_enloteria(nombre),
                    "fuente": "enloteria",
                })
        except Exception as e:
            print(f"  Error procesando tarjeta: {e}")
    return resultados

def scrape_especifica(page, url, nombre_forzado):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(4000)
        soup = BeautifulSoup(page.content(), "html.parser")
        resultado = extraer_resultado_reciente_enloteria(soup)
        if resultado:
            return [{
                "sorteo_nombre": nombre_forzado,
                "numeros": resultado["numeros"],
                "fecha": resultado["fecha"],
                "fuente": "enloteria",
            }]
        print(f"  ⚠️ {nombre_forzado}: no se pudo identificar un resultado con fecha; no se guarda.")
        return []
    except Exception as e:
        print(f"  Error en scrape_especifica {nombre_forzado}: {e}")
    return []

def _extraer_tarjeta_lotteryusa(soup):
    tarjeta = soup.find('tr', class_='c-draw-card')
    if tarjeta:
        return tarjeta
    for sel in [
        {'name': 'tr', 'attrs': {'class': lambda c: c and 'c-draw-card' in c}},
        {'name': 'div', 'attrs': {'class': lambda c: c and 'c-draw-card' in c}},
        {'name': 'tr', 'attrs': {'class': lambda c: c and 'draw-card' in c}},
        {'name': 'div', 'attrs': {'class': lambda c: c and 'draw-card' in c}},
    ]:
        tarjeta = soup.find(**sel)
        if tarjeta:
            return tarjeta
    return None

def _extraer_fecha_lotteryusa(tarjeta, nombre_db):
    fecha_nodo = tarjeta.find('time', class_='c-draw-card__draw-date')
    if not fecha_nodo:
        fecha_nodo = tarjeta.find('time')
    if not fecha_nodo:
        for tag in tarjeta.find_all(['span', 'div', 'p']):
            if re.search(r'[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}', tag.get_text(strip=True)):
                fecha_nodo = tag
                break
    if not fecha_nodo:
        return None
    fecha_texto = fecha_nodo.get_text(strip=True)
    for dia in ['Sunday,', 'Monday,', 'Tuesday,', 'Wednesday,', 'Thursday,', 'Friday,', 'Saturday,']:
        fecha_texto = fecha_texto.replace(dia, '').strip()
    try:
        return datetime.strptime(fecha_texto, '%b %d, %Y').strftime('%Y-%m-%d')
    except ValueError:
        print(f"  ⚠️ Fecha inválida '{fecha_texto}' en {nombre_db}")
        return None

def _extraer_numeros_lotteryusa(tarjeta):
    nodos = tarjeta.select('ul.c-result.c-draw-card__ball-list > li.c-ball')
    if nodos:
        return [n.get_text(strip=True) for n in nodos]
    for sel in ['li.c-ball', 'li.c-result__ball', '.c-ball', '.ball']:
        nodos = tarjeta.select(sel)
        if nodos:
            return [n.get_text(strip=True) for n in nodos]
    return []

# ⬅️ CORREGIDO: ahora recibe `page` de Playwright y navega con él (evita los 403)

def extraer_resultados_florida_pdf_texto(texto, cantidad):
    """Extrae filas recientes Midday/Evening del PDF oficial de Florida Lottery."""
    fechas = list(re.finditer(r"\b(\d{1,2}/\d{1,2}/\d{4})\b", texto))
    filas = []
    for indice, fecha_match in enumerate(fechas):
        fin = fechas[indice + 1].start() if indice + 1 < len(fechas) else len(texto)
        segmento = texto[fecha_match.end():fin]
        fila = re.match(r"\s*(.*?)\s+FB\s+(\d)(?:\s+(.*?)\s+FB\s+(\d))?", segmento, re.IGNORECASE | re.DOTALL)
        if not fila:
            continue
        midday = "".join(re.findall(r"\d", fila.group(1)))
        evening = "".join(re.findall(r"\d", fila.group(3) or ""))
        if len(midday) != cantidad:
            midday = ""
        if len(evening) != cantidad:
            evening = ""
        if not midday and not evening:
            continue
        try:
            fecha_iso = datetime.strptime(fecha_match.group(1), "%m/%d/%Y").date().isoformat()
        except ValueError:
            continue
        filas.append({"fecha_local": fecha_iso, "midday": midday, "evening": evening})
    return filas


def scrape_florida_oficial():
    """Lee los PDFs de resultados publicados por Florida Lottery; no usa el agregador."""
    from pypdf import PdfReader

    resultados = {}
    por_juego = {"pick2": 2, "pick3": 3, "pick4": 4, "pick5": 5}
    for juego, url in FLORIDA_PDF_URLS.items():
        try:
            respuesta = requests.get(
                url,
                timeout=(10, 30),
                headers={"User-Agent": "LottoBooM results checker/1.0"},
            )
            respuesta.raise_for_status()
            lector = PdfReader(BytesIO(respuesta.content))
            texto = lector.pages[0].extract_text() or ""
            filas = extraer_resultados_florida_pdf_texto(texto, por_juego[juego])
            if not filas:
                print(f"  ⚠️ Florida oficial {juego}: no se encontraron filas interpretables en el PDF.")
                continue
            filas_por_fecha = {fila["fecha_local"]: fila for fila in filas}

            for nombre, columna in (("Florida 1:30 PM", "midday"), ("Florida 9:45 PM", "evening")):
                fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre)
                fila_esperada = filas_por_fecha.get(fecha_local_esperada)
                numero = fila_esperada.get(columna, "") if fila_esperada else ""
                if not numero:
                    print(f"  ⏭️ Florida {juego}/{nombre}: no hay resultado oficial para {fecha_local_esperada}.")
                    continue
                registro = resultados.setdefault(nombre, {
                    "sorteo_nombre": nombre,
                    "fecha": fecha_cuba,
                    "fuente": "florida_lottery_official",
                    "pick2": "", "pick3": "", "pick4": "", "pick5": "",
                    "fijo": "", "corrido_1": "", "corrido_2": "",
                })
                registro[juego] = numero
                print(f"  ✅ Florida Lottery oficial {nombre} {juego}: {numero}")
        except Exception as error:
            print(f"  ❌ Florida Lottery oficial {juego}: {error}")

    return [registro for registro in resultados.values() if any(registro[j] for j in por_juego)]



def extraer_resultados_texas_html(html, cantidad):
    """Lee la tabla oficial de Texas Lottery: Morning, Day, Evening y Night."""
    soup = BeautifulSoup(html, "html.parser")
    filas = []
    for tabla in soup.find_all("table"):
        encabezado = tabla.get_text(" ", strip=True).casefold()
        if "morning winning numbers" not in encabezado or "night winning numbers" not in encabezado:
            continue
        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 9:
                continue
            fecha_match = re.search(r"\b(\d{1,2}/\d{1,2}/\d{4})\b", celdas[0].get_text(" ", strip=True))
            if not fecha_match:
                continue
            resultados = {}
            for nombre, indice in (("morning", 1), ("day", 3), ("evening", 5), ("night", 7)):
                numero = "".join(re.findall(r"\d", celdas[indice].get_text(" ", strip=True)))
                resultados[nombre] = numero if len(numero) == cantidad else ""
            if any(resultados.values()):
                fecha_iso = datetime.strptime(fecha_match.group(1), "%m/%d/%Y").date().isoformat()
                filas.append({"fecha_local": fecha_iso, **resultados})
        if filas:
            return filas
    return filas


def scrape_texas_oficial():
    """Obtiene Pick 3 y Daily 4 directamente de Texas Lottery."""
    resultados = {}
    por_juego = {"pick3": 3, "pick4": 4}
    sorteos = {
        "morning": "Texas 11 AM",
        "day": "Texas 1:20 PM",
        "evening": "Texas 7 PM",
        "night": "Texas 11 PM",
    }
    for juego, url in TEXAS_OFFICIAL_URLS.items():
        try:
            respuesta = requests.get(url, timeout=(10, 30), headers={"User-Agent": "LottoBooM results checker/1.0"})
            respuesta.raise_for_status()
            filas = extraer_resultados_texas_html(respuesta.text, por_juego[juego])
            filas_por_fecha = {fila["fecha_local"]: fila for fila in filas}
            if not filas_por_fecha:
                print(f"  ⚠️ Texas Lottery oficial {juego}: no se encontraron filas válidas.")
                continue
            for tipo, nombre in sorteos.items():
                fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre)
                fila = filas_por_fecha.get(fecha_local_esperada)
                numero = fila.get(tipo, "") if fila else ""
                if not numero:
                    print(f"  ⏭️ Texas {juego}/{nombre}: sin resultado oficial para {fecha_local_esperada}.")
                    continue
                registro = resultados.setdefault(nombre, {
                    "sorteo_nombre": nombre, "fecha": fecha_cuba,
                    "fuente": "texas_lottery_official",
                    "pick2": "", "pick3": "", "pick4": "", "pick5": "",
                    "fijo": "", "corrido_1": "", "corrido_2": "",
                })
                registro[juego] = numero
                print(f"  ✅ Texas Lottery oficial {nombre} {juego}: {numero}")
        except Exception as error:
            print(f"  ❌ Texas Lottery oficial {juego}: {error}")
    return [registro for registro in resultados.values() if registro["pick3"] or registro["pick4"]]



def extraer_resultados_nj_html(html, cantidad):
    """Lee filas oficiales MIDDAY/EVENING de NJ Lottery."""
    soup = BeautifulSoup(html, "html.parser")
    filas = []
    for tabla in soup.find_all("table"):
        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 3:
                continue
            texto_fecha = celdas[0].get_text(" ", strip=True)
            fecha_match = re.search(r"\b(\d{1,2}/\d{1,2}/\d{4})\s+(MIDDAY|EVENING)\b", texto_fecha, re.IGNORECASE)
            if not fecha_match:
                continue
            tipo = fecha_match.group(2).casefold()
            numero = "".join(re.findall(r"\d", celdas[2].get_text(" ", strip=True)))
            if len(numero) < cantidad:
                continue
            fecha_iso = datetime.strptime(fecha_match.group(1), "%m/%d/%Y").date().isoformat()
            filas.append({"fecha_local": fecha_iso, "draw": tipo, "numero": numero[:cantidad]})
    return filas


def scrape_nj_oficial():
    """Obtiene Pick-3 y Pick-4 desde las tablas de resultados de NJ Lottery."""
    resultados = {}
    por_juego = {"pick3": 3, "pick4": 4}
    nombres = {"midday": "New Jersey 12:50 PM", "evening": "New Jersey 10:50 PM"}
    for juego, url in NJ_OFFICIAL_URLS.items():
        try:
            respuesta = requests.get(url, timeout=(10, 30), headers={"User-Agent": "LottoBooM results checker/1.0"})
            respuesta.raise_for_status()
            filas = extraer_resultados_nj_html(respuesta.text, por_juego[juego])
            for fila in filas:
                nombre = nombres[fila["draw"]]
                fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre)
                if fila["fecha_local"] != fecha_local_esperada:
                    continue
                registro = resultados.setdefault(nombre, {
                    "sorteo_nombre": nombre, "fecha": fecha_cuba,
                    "fuente": "nj_lottery_official",
                    "pick2": "", "pick3": "", "pick4": "", "pick5": "",
                    "fijo": "", "corrido_1": "", "corrido_2": "",
                })
                registro[juego] = fila["numero"]
                print(f"  ✅ NJ Lottery oficial {nombre} {juego}: {fila['numero']}")
        except Exception as error:
            print(f"  ❌ NJ Lottery oficial {juego}: {error}")
    return [registro for registro in resultados.values() if registro["pick3"] or registro["pick4"]]



def extraer_resultados_tennessee_html(html, cantidad):
    """Lee las tarjetas oficiales de Cash 3/Cash 4 y sus tres turnos diarios."""
    soup = BeautifulSoup(html, "html.parser")
    lineas = [line.strip() for line in soup.get_text("\n", strip=True).splitlines() if line.strip()]
    inicio = next((i for i, line in enumerate(lineas) if "SEARCH FOR WINNING NUMBERS BY DATE" in line.upper()), 0)
    filas = []
    fecha_actual = None
    patron_fecha = re.compile(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})$", re.IGNORECASE)
    turnos = {"morning", "midday", "evening"}
    for indice in range(inicio, len(lineas)):
        linea = lineas[indice]
        fecha_match = patron_fecha.match(linea)
        if fecha_match:
            try:
                fecha_actual = datetime.strptime(fecha_match.group(1), "%B %d, %Y").date().isoformat()
            except ValueError:
                fecha_actual = None
            continue
        if fecha_actual and linea.casefold() in turnos:
            digitos = []
            for siguiente in lineas[indice + 1:]:
                if siguiente.casefold() in turnos or patron_fecha.match(siguiente) or "TOTAL PAYOUT" in siguiente.upper():
                    break
                if re.fullmatch(r"\d", siguiente):
                    digitos.append(siguiente)
                elif digitos:
                    break
            if len(digitos) >= cantidad:
                filas.append({"fecha_local": fecha_actual, "draw": linea.casefold(), "numero": "".join(digitos[:cantidad])})
    return filas


def scrape_tennessee_oficial():
    """Obtiene Cash 3 y Cash 4 directamente de Tennessee Lottery."""
    resultados = {}
    por_juego = {"pick3": 3, "pick4": 4}
    nombres = {
        "morning": "Tennessee 10:20 AM",
        "midday": "Tennessee 1:20 PM",
        "evening": "Tennessee 7:20 PM",
    }
    for juego, url in TENNESSEE_OFFICIAL_URLS.items():
        try:
            respuesta = requests.get(url, timeout=(10, 30), headers={"User-Agent": "LottoBooM results checker/1.0"})
            respuesta.raise_for_status()
            filas = extraer_resultados_tennessee_html(respuesta.text, por_juego[juego])
            for fila in filas:
                nombre = nombres[fila["draw"]]
                fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre)
                if fila["fecha_local"] != fecha_local_esperada:
                    continue
                registro = resultados.setdefault(nombre, {
                    "sorteo_nombre": nombre, "fecha": fecha_cuba,
                    "fuente": "tennessee_lottery_official",
                    "pick2": "", "pick3": "", "pick4": "", "pick5": "",
                    "fijo": "", "corrido_1": "", "corrido_2": "",
                })
                registro[juego] = fila["numero"]
                print(f"  ✅ Tennessee Lottery oficial {nombre} {juego}: {fila['numero']}")
        except Exception as error:
            print(f"  ❌ Tennessee Lottery oficial {juego}: {error}")
    return [registro for registro in resultados.values() if registro["pick3"] or registro["pick4"]]



def extraer_resultados_ny_json(datos):
    """Normaliza filas del conjunto público de NY State Gaming Commission."""
    filas = []
    for item in datos:
        fecha = str(item.get("draw_date", ""))[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            continue
        filas.append({
            "fecha_local": fecha,
            "midday_pick3": str(item.get("midday_daily", "") or "").strip(),
            "midday_pick4": str(item.get("midday_win_4", "") or "").strip(),
            "evening_pick3": str(item.get("evening_daily", "") or "").strip(),
            "evening_pick4": str(item.get("evening_win_4", "") or "").strip(),
        })
    return filas


def scrape_new_york_oficial():
    """Obtiene Numbers/Win-4 desde el dataset publicado por NY State Gaming Commission."""
    resultados = {}
    try:
        respuesta = requests.get(
            NY_OFFICIAL_API_URL,
            params={"$limit": 10, "$order": "draw_date DESC"},
            timeout=(10, 30),
            headers={"User-Agent": "LottoBooM results checker/1.0"},
        )
        respuesta.raise_for_status()
        filas = extraer_resultados_ny_json(respuesta.json())
        for nombre, columna3, columna4 in (
            ("New York 2:30 PM", "midday_pick3", "midday_pick4"),
            ("New York 10:30 PM", "evening_pick3", "evening_pick4"),
        ):
            fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre)
            fila = next((x for x in filas if x["fecha_local"] == fecha_local_esperada), None)
            if not fila:
                print(f"  ⏭️ New York oficial {nombre}: sin fila para {fecha_local_esperada}.")
                continue
            pick3 = fila[columna3] if re.fullmatch(r"\d{3}", fila[columna3]) else ""
            pick4 = fila[columna4] if re.fullmatch(r"\d{4}", fila[columna4]) else ""
            if not pick3 and not pick4:
                continue
            resultados[nombre] = {
                "sorteo_nombre": nombre, "fecha": fecha_cuba,
                "fuente": "ny_state_gaming_commission",
                "pick2": "", "pick3": pick3, "pick4": pick4, "pick5": "",
                "fijo": "", "corrido_1": "", "corrido_2": "",
            }
            print(f"  ✅ NY State Gaming Commission {nombre}: Pick3={pick3 or '-'} Pick4={pick4 or '-'}")
    except Exception as error:
        print(f"  ❌ New York oficial: {error}")
    return list(resultados.values())



def extraer_resultados_georgia_html(html, cantidad):
    """Extrae Midday/Evening/Night desde la página oficial Cash 3 o Cash 4."""
    soup = BeautifulSoup(html, "html.parser")
    texto = soup.get_text(" ", strip=True)
    patron = re.compile(
        rf"\b(Midday|Evening|Night)\s*"
        rf"\((\d{{1,2}}/\d{{1,2}}/\d{{4}})\)\s*"
        rf"((?:\d\s+){{{cantidad - 1}}}\d)\b"
    )
    resultados = {}
    for etiqueta, fecha_raw, numeros_raw in patron.findall(texto):
        try:
            fecha_local = datetime.strptime(fecha_raw, "%m/%d/%Y").strftime("%Y-%m-%d")
        except ValueError:
            continue
        numeros = "".join(re.findall(r"\d", numeros_raw))
        if len(numeros) == cantidad:
            resultados[etiqueta] = {"fecha_local": fecha_local, "numeros": numeros}
    return resultados


def extraer_resultado_haiti_api(payload, fecha_esperada):
    """Valida el último resultado tradicional publicado por el API de Haiti Bolet."""
    if not isinstance(payload, dict) or payload.get("statusCode") != 200:
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []

    fecha_raw = str(data.get("date") or "").strip()
    fecha = fecha_raw[:10]
    if fecha != fecha_esperada:
        return []

    nombre = str(data.get("name_sorteo") or "").upper()
    hora_match = re.search(r"(\d{1,2}:\d{2})", nombre)
    if not hora_match:
        return []
    hora = hora_match.group(1)
    try:
        hh, mm = hora.split(":")
        hora = f"{int(hh):02d}:{mm}"
    except (TypeError, ValueError):
        return []

    sorteos = {
        "09:30": "Haití 1",
        "10:30": "Haití 2",
        "11:30": "Haití 3",
        "16:30": "Haití 4",
        "17:30": "Haití 5",
        "18:30": "Haití 6",
    }
    nombre_sorteo = sorteos.get(hora)
    if not nombre_sorteo:
        return []

    ganadores = data.get("numeros_ganadores")
    tradicional = ganadores.get("tradicional") if isinstance(ganadores, dict) else None
    if not isinstance(tradicional, list) or len(tradicional) != 3:
        return []
    numeros = [str(value).strip() for value in tradicional]
    if any(not value.isdigit() or len(value) != 2 for value in numeros):
        return []

    return [{
        "sorteo_nombre": nombre_sorteo,
        "fecha": fecha,
        "fuente": "haiti_bolet_official",
        "pick2": "",
        "pick3": "",
        "pick4": "",
        "pick5": "",
        "fijo": numeros[0],
        "corrido_1": numeros[1],
        "corrido_2": numeros[2],
    }]


def scrape_haiti_bolet_oficial(page, fecha_esperada):
    """Consulta el endpoint JSON que utiliza el sitio oficial de Haiti Bolet."""
    url = "https://api-prod.haitibolet.net/haiti-bolet/lastResult"
    try:
        response = page.context.request.get(
            url,
            headers={"Referer": "https://www.haitibolet.net/ht"},
            timeout=20000,
        )
        if response.status != 200:
            print(f"  ⏭️ Haiti Bolet API respondió HTTP {response.status}.")
            return []
        filas = extraer_resultado_haiti_api(response.json(), fecha_esperada)
        print(f"  → {len(filas)} resultado(s) tradicional(es) de Haiti Bolet vigente(s)")
        return filas
    except Exception as error:
        print(f"  ❌ Haiti Bolet oficial: {error}")
        return []


def extraer_resultados_lotedom_api(payload, fecha_esperada):
    """Lee únicamente la Quiniela Lotedom de mediodía del día operativo."""
    if not isinstance(payload, dict):
        return []
    registros = payload.get("presentacion_lotedom")
    if not isinstance(registros, list):
        return []

    candidatos = []
    for registro in registros:
        if not isinstance(registro, dict):
            continue
        if str(registro.get("fecha") or "") != fecha_esperada:
            continue
        if str(registro.get("loteria_nombre") or "").strip().upper() != "LOTEDOM":
            continue
        if str(registro.get("juego_nombre") or "").strip().upper() != "QUINIELA":
            continue
        if str(registro.get("hora_sorteo") or "").strip() != "12:00:00":
            continue
        candidatos.append(registro)

    # Si la respuesta no permite identificar una sola Quiniela de mediodía,
    # no asignar un resultado ambiguo al único sorteo Lotedom del catálogo.
    if len(candidatos) != 1:
        return []
    registro = candidatos[0]
    numeros = re.findall(r"\d{2}", str(registro.get("resultado") or ""))
    if len(numeros) != 3:
        return []

    return [{
        "sorteo_nombre": "Lotedom",
        "fecha": fecha_esperada,
        "fuente": "lotedom_provisional",
        "pick2": "",
        "pick3": "",
        "pick4": "",
        "pick5": "",
        "fijo": numeros[0],
        "corrido_1": numeros[1],
        "corrido_2": numeros[2],
    }]


def scrape_lotedom_oficial(page, fecha_esperada):
    """Sondea el JSON de Lotedom; es provisional y no se activa para importación financiera."""
    url = "https://lotedom.com/api/v1/presentacion?keys=r_tipo=lotedom"
    try:
        response = page.context.request.get(
            url,
            headers={"Referer": "https://lotedom.com/"},
            timeout=20000,
        )
        if response.status != 200:
            print(f"  ⏭️ Lotedom API respondió HTTP {response.status}.")
            return []
        filas = extraer_resultados_lotedom_api(response.json(), fecha_esperada)
        print(f"  → {len(filas)} resultado(s) de Quiniela Lotedom de mediodía vigente(s)")
        return filas
    except Exception as error:
        print(f"  ❌ Lotedom oficial: {error}")
        return []


def extraer_resultados_anguilla_html(html, fecha_esperada):
    """Lee la Quiniela horaria de Madroka Anguilla desde su web oficial."""
    soup = BeautifulSoup(html, "html.parser")
    texto = soup.get_text(" ", strip=True)
    patron_draw = re.compile(
        r"Draw\s+(\d{1,2}:\d{2}\s*(?:AM|PM))\.?\s*(\d{2}/\d{2}/\d{4})",
        re.IGNORECASE,
    )
    cabeceras = list(patron_draw.finditer(texto))
    if not cabeceras:
        return []

    # La portada muestra primero Quiniela y después Anguilla Pale.
    # Aislar el primer bloque evita leer por error sus cuatro posiciones.
    inicio = cabeceras[0].start()
    fin = cabeceras[1].start() if len(cabeceras) > 1 else len(texto)
    bloque = texto[inicio:fin]
    filas = []

    def agregar(hora_raw, fecha_raw, numeros):
        try:
            fecha = datetime.strptime(fecha_raw, "%d/%m/%Y").date().isoformat()
            hora = datetime.strptime(
                hora_raw.upper().replace(" ", ""), "%I:%M%p"
            )
        except ValueError:
            return
        if fecha != fecha_esperada:
            return
        hora_num = int(hora.strftime("%I"))
        periodo = hora.strftime("%p")
        nombre = f"Anguila {hora_num} {periodo}"
        filas.append({
            "sorteo_nombre": nombre,
            "fecha": fecha,
            "fuente": "anguilla_lottery_official",
            "pick2": "",
            "pick3": "",
            "pick4": "",
            "pick5": "",
            "fijo": numeros[0],
            "corrido_1": numeros[1],
            "corrido_2": numeros[2],
        })

    principal = re.search(
        r"Draw\s+(\d{1,2}:\d{2}\s*(?:AM|PM))\.?\s*"
        r"(\d{2}/\d{2}/\d{4})\s+FIRST\s+(\d{2})\s+"
        r"SECOND\s+(\d{2})\s+THIRD\s+(\d{2})",
        bloque,
        re.IGNORECASE,
    )
    if principal:
        agregar(principal.group(1), principal.group(2), principal.group(3, 4, 5))

    patron_fila = re.compile(
        r"\b(\d{1,2}:\d{2}\s*(?:AM|PM))\s+"
        r"(\d{2}/\d{2}/\d{4})\s+"
        r"(\d{2})\s+(\d{2})\s+(\d{2})\b",
        re.IGNORECASE,
    )
    for fila in patron_fila.finditer(bloque):
        agregar(fila.group(1), fila.group(2), fila.group(3, 4, 5))

    unicos = {}
    for fila in filas:
        unicos[fila["sorteo_nombre"]] = fila
    return list(unicos.values())


def scrape_anguilla_oficial(page, fecha_esperada):
    """Consulta la Quiniela horaria de Madroka Anguilla, sin intermediarios."""
    print("Extrayendo Anguilla Lottery desde su sitio oficial...")
    try:
        page.goto(
            "https://anguillalottery.ai/",
            wait_until="domcontentloaded",
            timeout=45000,
        )
        filas = extraer_resultados_anguilla_html(page.content(), fecha_esperada)
        print(f"  → {len(filas)} sorteos de Anguilla con fecha vigente")
        return filas
    except Exception as error:
        print(f"  ❌ Anguilla Lottery oficial: {error}")
        return []


def extraer_resultados_king_html(html, fecha_esperada):
    """Combina Quiniela SXM y Pick 3 del sitio oficial en un sorteo por turno."""
    soup = BeautifulSoup(html, "html.parser")
    texto = soup.get_text(" ", strip=True)
    meses = {
        "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
        "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
        "septiembre": 9, "setiembre": 9, "octubre": 10,
        "noviembre": 11, "diciembre": 12,
    }

    quiniela_heading = re.search(
        r"Quiniela\s+SXM\s+Medio\s+d[ií]a", texto, re.IGNORECASE
    )
    pick_heading = re.search(
        r"SXM\s+Pick\s+3\s*&\s*Pick\s+4\s+Medio\s+d[ií]a",
        texto,
        re.IGNORECASE,
    )
    if not quiniela_heading or not pick_heading or pick_heading.start() <= quiniela_heading.start():
        return []

    quiniela_section = texto[quiniela_heading.start():pick_heading.start()]
    pick_tail = texto[pick_heading.start():]
    next_section = re.search(r"\bLoto\s+Pool\s+SXM\b", pick_tail, re.IGNORECASE)
    pick_section = pick_tail[:next_section.start()] if next_section else pick_tail[:1800]

    def turno_block(section, etiqueta):
        match = re.search(r"\b" + re.escape(etiqueta) + r"\b", section, re.IGNORECASE)
        if not match:
            return ""
        tail = section[match.start():]
        if etiqueta.casefold() == "medio día":
            siguiente = re.search(r"\bNoche\b", tail[match.end() - match.start():], re.IGNORECASE)
            if siguiente:
                tail = tail[:match.end() - match.start() + siguiente.start()]
        return tail[:650]

    def fecha_bloque(bloque):
        match = re.search(
            r"\b(\d{1,2})\s+"
            r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            r"septiembre|setiembre|octubre|noviembre|diciembre)\s+"
            r"(\d{4})\b",
            bloque,
            re.IGNORECASE,
        )
        if not match:
            return None
        dia, mes, anio = match.groups()
        return f"{int(anio):04d}-{meses[mes.casefold()]:02d}-{int(dia):02d}"

    resultados = []
    for etiqueta, nombre_sorteo in (
        ("Medio día", "King Lottery Día"),
        ("Noche", "King Lottery Noche"),
    ):
        quiniela = turno_block(quiniela_section, etiqueta)
        pick = turno_block(pick_section, etiqueta)
        fecha_quiniela = fecha_bloque(quiniela)
        fecha_pick = fecha_bloque(pick)
        if fecha_quiniela != fecha_esperada or fecha_pick != fecha_esperada:
            continue

        primero = re.search(r"\b(\d{2})\s+1\.ER\s+PREMIO\b", quiniela, re.IGNORECASE)
        segundo = re.search(r"\b(\d{2})\s+2\.º\s+PREMIO\b", quiniela, re.IGNORECASE)
        tercero = re.search(r"\b(\d{2})\s+3\.ER\s+PREMIO\b", quiniela, re.IGNORECASE)
        pick3_match = re.search(r"\b(\d{3})\s+PICK\s+3\b", pick, re.IGNORECASE)
        if not all((primero, segundo, tercero, pick3_match)):
            continue

        resultados.append({
            "sorteo_nombre": nombre_sorteo,
            "fecha": fecha_esperada,
            "fuente": "king_lottery_official",
            "pick2": "",
            "pick3": pick3_match.group(1),
            "pick4": "",
            "pick5": "",
            "fijo": primero.group(1),
            "corrido_1": segundo.group(1),
            "corrido_2": tercero.group(1),
        })
    return resultados


def scrape_king_lottery_oficial(page, fecha_esperada):
    """Consulta solo la web del operador King Lottery y exige fecha vigente."""
    print("Extrayendo King Lottery desde su sitio oficial...")
    try:
        page.goto(
            "https://www.kinglotterysxm.com/",
            wait_until="domcontentloaded",
            timeout=45000,
        )
        return extraer_resultados_king_html(page.content(), fecha_esperada)
    except Exception as error:
        print(f"  ❌ King Lottery oficial: {error}")
        return []


def scrape_georgia_oficial(page):
    """Combina Cash 3 y Cash 4 desde galottery.com; no usa LotteryUSA."""
    print("Extrayendo Georgia Lottery oficial (Cash 3 y Cash 4)...")
    resultados = {}
    juegos = (
        ("pick3", "https://www.galottery.com/en-us/games/draw-games/cash-three.html", 3),
        ("pick4", "https://www.galottery.com/en-us/games/draw-games/cash-four.html", 4),
    )
    nombres = {
        "Midday": ("Georgia 12:29 PM", "Georgia 12:30 PM"),
        "Evening": ("Georgia 6:59 PM", "Georgia 7 PM"),
        "Night": ("Georgia 11:34 PM", "Georgia 11:40 PM"),
    }
    for campo, url, cantidad in juegos:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            datos = extraer_resultados_georgia_html(page.content(), cantidad)
            for etiqueta, (nombre_fuente, nombre_catalogo) in nombres.items():
                fila = datos.get(etiqueta)
                if not fila:
                    continue
                fecha_local_esperada, fecha_cuba = calcular_fechas_esperadas_usa(nombre_catalogo)
                if fila["fecha_local"] != fecha_local_esperada:
                    print(
                        f"  ⏭️ Georgia {etiqueta} ({campo}): página {fila['fecha_local']}, "
                        f"se esperaba {fecha_local_esperada}."
                    )
                    continue
                resultado = resultados.setdefault(
                    nombre_fuente,
                    {
                        "sorteo_nombre": nombre_fuente,
                        "fecha": fecha_cuba,
                        "fuente": "georgia_lottery_official",
                        "pick2": "",
                        "pick3": "",
                        "pick4": "",
                        "pick5": "",
                        "fijo": "",
                        "corrido_1": "",
                        "corrido_2": "",
                    },
                )
                resultado[campo] = fila["numeros"]
                print(f"  ✅ Georgia oficial {nombre_fuente} {campo.upper()}={fila['numeros']}")
        except Exception as error:
            print(f"  ❌ Georgia oficial {campo}: {error}")
    return list(resultados.values())


def scrape_lotteryusa(page):
    print("Extrayendo USA (lotteryusa.com) con Playwright...")
    resultados = []
    print(f"  Fecha actual Este (EE.UU.): {fecha_este()}")
    print(f"  Fecha actual Cuba: {fecha_cuba()}")

    for nombre_db, juegos in URLS_MULTI.items():
        fecha_esperada_local, fecha_esperada_cuba = calcular_fechas_esperadas_usa(nombre_db)
        resultado_sorteo = {
            "sorteo_nombre": nombre_db, "fecha": fecha_esperada_cuba, "fuente": "lotteryusa",
            "pick2": "", "pick3": "", "pick4": "", "pick5": "",
            "fijo": "", "corrido_1": "", "corrido_2": "",
        }

        exito_total = False
        for juego, urls in juegos.items():
            exito_juego = False
            for url in urls:
                if exito_juego:
                    break
                # Dos intentos por URL con presupuesto acotado. La matriz actual tiene
                # 22 URLs; los límites se prueban en tests para dejar margen
                # al resto de fuentes dentro del timeout de Actions.
                for intento in range(LOTTERYUSA_MAX_ATTEMPTS):
                    try:
                        # Playwright espera DOM listo; pausa breve para hidratar la tarjeta.
                        page.goto(url, wait_until="domcontentloaded", timeout=LOTTERYUSA_NAVIGATION_TIMEOUT_MS)
                        page.wait_for_timeout(LOTTERYUSA_CARD_WAIT_MS)
                        soup = BeautifulSoup(page.content(), 'html.parser')
                        tarjeta = _extraer_tarjeta_lotteryusa(soup)
                        if not tarjeta:
                            continue

                        fecha_tarjeta = _extraer_fecha_lotteryusa(tarjeta, nombre_db)

                        # ⬅️ CORREGIDO: comparar contra `fecha_esperada` (hora del sorteo),
                        # NO contra "hoy en ET". Permite capturar el sorteo nocturno
                        # de Georgia (11:34 PM) aunque el run caiga después de medianoche.
                        if fecha_tarjeta != fecha_esperada_local:
                            print(f"  ⏳ [{nombre_db} - {juego}] Tarjeta muestra {fecha_tarjeta}; se esperaba {fecha_esperada_local}. Reintento {intento + 1}/{LOTTERYUSA_MAX_ATTEMPTS}.")
                            time.sleep(LOTTERYUSA_RETRY_DELAY_SECONDS)
                            continue

                        numeros = _extraer_numeros_lotteryusa(tarjeta)
                        cantidad_requerida = {"pick2": 2, "pick3": 3, "pick4": 4, "pick5": 5}[juego]
                        if len(numeros) < cantidad_requerida:
                            print(f"  ⚠️ [{nombre_db} - {juego}] Resultado incompleto ({len(numeros)}/{cantidad_requerida}); no se guarda este campo.")
                            continue

                        if juego == "pick2":
                            resultado_sorteo["pick2"] = "".join(numeros[:2])
                        elif juego == "pick3":
                            resultado_sorteo["pick3"] = "".join(numeros[:3])
                            if len(numeros) >= 3:
                                # FIX: Fijo = últimos 2 dígitos del pick3
                                resultado_sorteo["fijo"] = str(numeros[1]) + str(numeros[2])
                        elif juego == "pick4":
                            resultado_sorteo["pick4"] = "".join(numeros[:4])
                            if len(numeros) >= 4:
                                # FIX: Corridos = primeros 2 y últimos 2 del pick4
                                resultado_sorteo["corrido_1"] = str(numeros[0]) + str(numeros[1])
                                resultado_sorteo["corrido_2"] = str(numeros[2]) + str(numeros[3])
                        elif juego == "pick5":
                            resultado_sorteo["pick5"] = "".join(numeros[:5])

                        print(f"  ✅ OK {nombre_db} - {juego} -> {', '.join(numeros)}")
                        exito_juego = True
                        exito_total = True
                        break
                    except Exception as e:
                        print(f"  ❌ [{nombre_db} - {juego}] Error intento {intento+1}/{LOTTERYUSA_MAX_ATTEMPTS} ({url}): {e}")
                        time.sleep(LOTTERYUSA_RETRY_DELAY_SECONDS)

        if exito_total:
            juegos_faltantes = [j for j in juegos if not resultado_sorteo.get(j)]
            if juegos_faltantes:
                print(f"  ⚠️ {nombre_db}: resultados parciales; faltan {', '.join(juegos_faltantes)}. Se preservarán los valores anteriores si existen.")
            else:
                print(f"  ✅ {nombre_db}: todos los juegos extraídos.")
            resultados.append(resultado_sorteo)
        else:
            print(f"  ⚠️ No se pudo extraer ningún dato nuevo para {nombre_db}.")

    return resultados

def combinar_resultados(anterior, nuevo):
    """Combina resultados parciales sin borrar campos que ya estaban válidos."""
    combinado = dict(anterior)
    for clave, valor in nuevo.items():
        if valor not in (None, "", [], {}):
            combinado[clave] = valor
    return combinado


def informar_cobertura(resultados):
    """Resumen de cobertura contra la matriz de sorteos, normalizando nombres."""
    obtenidos = {canonicalizar_nombre_sorteo(r.get("sorteo_nombre", "")).casefold() for r in resultados}
    esperados = {normalizar_nombre(n).casefold() for n in SORTEOS_ESPERADOS}
    faltan = [n for n in SORTEOS_ESPERADOS if normalizar_nombre(n).casefold() not in obtenidos]
    print(f"\n=== AUDITORÍA MATRIZ ({len(SORTEOS_ESPERADOS)} sorteos configurados) ===")
    print(f"Nombres distintos obtenidos: {len(obtenidos & esperados)}/{len(SORTEOS_ESPERADOS)}")
    if faltan:
        print("Pendientes/no detectados (no significa que no haya resultado; puede faltar fuente/configuración):")
        for nombre in faltan:
            print(f"  - {nombre}")
    else:
        print("✅ Se detectaron todos los nombres de la matriz.")

    # Auditoría separada: identifica los sorteos estadounidenses que sí están
    # configurados explícitamente en LotteryUSA. La lista de matriz no sustituye
    # esta configuración y así se evita asumir que un nombre ya se está scrapeando.
    configurados = {normalizar_nombre(n).casefold() for n in URLS_MULTI}
    usa_esperados = [n for n in SORTEOS_ESPERADOS if any(n.startswith(e) for e in ZONAS_ESTADOS)]
    sin_config = [n for n in usa_esperados if normalizar_nombre(n).casefold() not in configurados]
    print(f"Sorteos USA esperados con configuración directa: {len(usa_esperados)-len(sin_config)}/{len(usa_esperados)}")
    if sin_config:
        print("USA sin configuración directa:")
        for nombre in sin_config:
            print(f"  - {nombre}")



def fusionar_historico(guardados, nuevos, dia_operativo):
    """Preserva histórico y combina resultados del día sin borrar campos válidos."""
    dic = {}
    for registro in guardados:
        if not isinstance(registro, dict):
            continue
        registro = dict(registro)
        nombre = canonicalizar_nombre_sorteo(registro.get("sorteo_nombre"))
        fecha = registro.get("fecha")
        if not nombre or not fecha:
            continue
        registro["sorteo_nombre"] = nombre
        clave = f"{nombre}|{fecha}"
        if clave in dic:
            dic[clave] = combinar_resultados(dic[clave], registro)
        else:
            dic[clave] = registro

    for nuevo in nuevos:
        if not isinstance(nuevo, dict):
            continue
        fecha = nuevo.get("fecha")
        nombre = canonicalizar_nombre_sorteo(nuevo.get("sorteo_nombre"))
        if fecha != dia_operativo:
            print(f"⏭️ Fecha fuera del día operativo: {nombre} | {fecha}")
            continue
        if not nombre:
            print("⏭️ Resultado nuevo sin nombre de sorteo; se omite.")
            continue
        nuevo = dict(nuevo)
        nuevo["sorteo_nombre"] = nombre
        clave = f"{nombre}|{fecha}"
        if clave in dic:
            dic[clave] = combinar_resultados(dic[clave], nuevo)
        else:
            dic[clave] = nuevo
    return list(dic.values())


def main():
    todos_nuevos = []

    now_cuba = obtener_hora_cuba()
    hoy_cuba = now_cuba.strftime("%Y-%m-%d")
    # Calcular antes del diagnóstico: la fecha operativa se imprime al inicio.
    dia_operativo = fecha_operativa_actual(now_cuba)
    ahora_utc = datetime.now(timezone.utc)
    now_et = ahora_utc.astimezone(TZ_ESTE)
    hoy_et = now_et.strftime("%Y-%m-%d")

    print("=== INICIO SCRAPER ===")
    print("===== DIAGNÓSTICO HORARIO =====")
    print(f"UTC: {ahora_utc.isoformat()}")
    print(f"Cuba: {now_cuba.isoformat()}")
    print(f"Nueva York: {now_et.isoformat()}")
    print(f"República Dominicana: {ahora_utc.astimezone(TZ_RD).isoformat()}")
    print(f"Fecha operativa Cuba: {dia_operativo} (01:00–00:59)")
    print(f"Fecha Este: {hoy_et}")
    print("===============================")

    try:
        florida = scrape_florida_oficial()
        print(f"  → {len(florida)} sorteos de Florida Lottery oficial")
        todos_nuevos.extend(florida)
    except Exception as error:
        print(f"Error en Florida Lottery oficial: {error}")

    try:
        texas = scrape_texas_oficial()
        print(f"  → {len(texas)} sorteos de Texas Lottery oficial")
        todos_nuevos.extend(texas)
    except Exception as error:
        print(f"Error en Texas Lottery oficial: {error}")

    try:
        new_jersey = scrape_nj_oficial()
        print(f"  → {len(new_jersey)} sorteos de New Jersey Lottery oficial")
        todos_nuevos.extend(new_jersey)
    except Exception as error:
        print(f"Error en New Jersey Lottery oficial: {error}")

    try:
        tennessee = scrape_tennessee_oficial()
        print(f"  → {len(tennessee)} sorteos de Tennessee Lottery oficial")
        todos_nuevos.extend(tennessee)
    except Exception as error:
        print(f"Error en Tennessee Lottery oficial: {error}")

    try:
        new_york = scrape_new_york_oficial()
        print(f"  → {len(new_york)} sorteos de New York State Gaming Commission")
        todos_nuevos.extend(new_york)
    except Exception as error:
        print(f"Error en New York oficial: {error}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        page.set_default_timeout(60000)

        try:
            haiti = scrape_haiti_bolet_oficial(page, dia_operativo)
            todos_nuevos.extend(haiti)
        except Exception as e:
            print(f"Error Haiti Bolet oficial: {e}")

        try:
            king = scrape_king_lottery_oficial(page, dia_operativo)
            print(f"  → {len(king)} sorteos de King Lottery oficial")
            todos_nuevos.extend(king)
        except Exception as e:
            print(f"Error King Lottery oficial: {e}")

        try:
            georgia = scrape_georgia_oficial(page)
            print(f"  → {len(georgia)} sorteos de Georgia Lottery oficial")
            todos_nuevos.extend(georgia)
        except Exception as e:
            print(f"Error Georgia oficial: {e}")

        try:
            res = scrape_principal(page)
            print(f"  → {len(res)} sorteos de principal")
            todos_nuevos.extend(res)
        except Exception as e:
            print(f"Error principal: {e}")

        try:
            res = scrape_especifica(page, URL_QUEMAITO, "El Quemaito Mayor")
            if res:
                print("  → El Quemaito Mayor OK")
            todos_nuevos.extend(res)
        except Exception as e:
            print(f"Error Quemaito: {e}")

        try:
            res = scrape_especifica(page, URL_QUINIELON, "El Quinielon Dia")
            if res:
                print("  → El Quinielon Dia OK")
            todos_nuevos.extend(res)
        except Exception as e:
            print(f"Error Quinielon: {e}")

        try:
            res = scrape_lotteryusa(page)
            print(f"  → {len(res)} sorteos de lotteryusa")
            todos_nuevos.extend(res)
        except Exception as e:
            print(f"Error en lotteryusa: {e}")

        browser.close()

    # Convertir únicamente alias explícitos; los nombres ambiguos permanecen intactos.
    for resultado in todos_nuevos:
        if isinstance(resultado, dict) and resultado.get("sorteo_nombre"):
            resultado["sorteo_nombre"] = canonicalizar_nombre_sorteo(resultado["sorteo_nombre"])

    informar_cobertura(todos_nuevos)

    # Si el scraper no obtuvo absolutamente nada, no reemplazar el JSON por vacío.
    if not todos_nuevos:
        print("⚠️ No se obtuvo ningún resultado nuevo. Se conserva resultados.json sin cambios.")
        raise SystemExit(1)

    guardados = []
    if os.path.exists(ARCHIVO_JSON):
        try:
            with open(ARCHIVO_JSON, "r", encoding="utf-8") as f:
                guardados = json.load(f)
            if not isinstance(guardados, list):
                guardados = []
        except Exception as e:
            print(f"⚠️ No se pudo leer JSON previo: {e}")
            guardados = []

    # Conservar todo el histórico y aplicar fecha solo a resultados nuevos.
    resultados_finales = fusionar_historico(guardados, todos_nuevos, dia_operativo)

    if not resultados_finales:
        print("⚠️ No hay resultados válidos para guardar. Se conserva JSON previo.")
        raise SystemExit(1)

    # Escritura atómica: evita dejar un JSON truncado si la ejecución falla.
    archivo_temporal = ARCHIVO_JSON + ".tmp"
    with open(archivo_temporal, "w", encoding="utf-8") as f:
        json.dump(resultados_finales, f, ensure_ascii=False, indent=2)
    os.replace(archivo_temporal, ARCHIVO_JSON)

    actuales = sum(1 for r in resultados_finales if r.get("fecha") == dia_operativo)
    historicos = len(resultados_finales) - actuales
    print(f"✅ Guardados {actuales} resultados del día operativo Cuba ({dia_operativo}; ventana 01:00–00:59).")
    print(f"📚 Histórico conservado: {historicos} registros de días anteriores.")
    print("\n=== RESUMEN ===")
    print(f"Total registros en JSON: {len(resultados_finales)}")
    print(f"Fecha Cuba: {hoy_cuba}")
    print(f"Fecha ET: {hoy_et}")
    informar_cobertura([r for r in resultados_finales if r.get("fecha") == dia_operativo])

if __name__ == "__main__":
    main()
