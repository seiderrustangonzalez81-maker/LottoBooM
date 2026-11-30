import json
import os
import time
import re
import requests
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

TZ_CUBA = ZoneInfo("Etc/GMT+4")  # Cuba UTC-4 fijo
TZ_ESTE = ZoneInfo("America/New_York")
TZ_CENTRAL = ZoneInfo("America/Chicago")

URL_MAIN = "https://enloteria.com/resultados-loterias-hoy"
URL_QUEMAITO = "https://enloteria.com/resultados-el-quemaito-mayor-hoy"
URL_QUINIELON = "https://enloteria.com/resultados-el-quinielon-dia-hoy"
ARCHIVO_JSON = "resultados.json"

URLS_MULTI = {
    "Florida 1:35 PM": {
        "pick2": ["https://www.lotteryusa.com/florida/pick-2-midday/"],
        "pick3": ["https://www.lotteryusa.com/florida/midday-pick-3/"],
        "pick4": ["https://www.lotteryusa.com/florida/midday-pick-4/"],
        "pick5": ["https://www.lotteryusa.com/florida/pick-5-midday/"],
    },
    "Florida 9:45 PM": {
        "pick2": ["https://www.lotteryusa.com/florida/pick-2/"],
        "pick3": ["https://www.lotteryusa.com/florida/pick-3/"],
        "pick4": ["https://www.lotteryusa.com/florida/pick-4/"],
        "pick5": ["https://www.lotteryusa.com/florida/pick-5/"],
    },
    "Texas 1:20 PM": {"pick3": ["https://www.lotteryusa.com/texas/midday-pick-3/"]},
    "Texas 10:12 PM": {"pick3": ["https://www.lotteryusa.com/texas/pick-3/"]},
    "New York 2:30 PM": {"pick3": ["https://www.lotteryusa.com/new-york/midday-numbers/"],
        "pick4": ["https://www.lotteryusa.com/new-york/midday-win-4/"]},
    "New York 10:30 PM": {"pick3": ["https://www.lotteryusa.com/new-york/numbers/"],
        "pick4": ["https://www.lotteryusa.com/new-york/win-4/"]},
    "New Jersey 12:50 PM": {
        "pick3": ["https://www.lotteryusa.com/new-jersey/midday-pick-3/"],
        "pick4": ["https://www.lotteryusa.com/new-jersey/midday-pick-4/"],
    },
    "New Jersey 10:57 PM": {
        "pick3": ["https://www.lotteryusa.com/new-jersey/pick-3/"],
        "pick4": ["https://www.lotteryusa.com/new-jersey/pick-4/"],
    },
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
    "Tennessee 1:20 PM": {
        "pick3": ["https://www.lotteryusa.com/tennessee/midday-cash-3/"],
        "pick4": ["https://www.lotteryusa.com/tennessee/midday-cash-4/"],
    },
    "Tennessee 6:30 PM": {
        "pick3": ["https://www.lotteryusa.com/tennessee/cash-3/"],
        "pick4": ["https://www.lotteryusa.com/tennessee/cash-4/"],
    },
}
NOMBRES_IGNORADOS = {
    "Georgia Día", "Georgia Tarde", "Florida Tarde", "Florida Noche",
    "New York Tarde", "New Jersey Tarde", "Texas Tarde", "Tennessee Día",
}

def fecha_cuba():
    return datetime.now(TZ_CUBA).strftime("%Y-%m-%d")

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

def calcular_fecha_sorteo_enloteria(nombre):
    ahora_cuba = datetime.now(TZ_CUBA)
    hora_sorteo = parsear_hora_sorteo(nombre)
    if hora_sorteo:
        hora, minuto = hora_sorteo
        hoy_sorteo = ahora_cuba.replace(hour=hora, minute=minuto, second=0, microsecond=0)
        if ahora_cuba >= hoy_sorteo:
            return ahora_cuba.strftime("%Y-%m-%d")
        else:
            return (ahora_cuba - timedelta(days=1)).strftime("%Y-%m-%d")
    if ahora_cuba.hour < 6:
        return (ahora_cuba - timedelta(days=1)).strftime("%Y-%m-%d")
    return ahora_cuba.strftime("%Y-%m-%d")

def calcular_fechas_usa(nombre_db):
    # Texas y Tennessee usan horario Central; los demás, Eastern.
    nombre = nombre_db.lower()
    tz_estado = (
        TZ_CENTRAL
        if nombre.startswith(("texas", "tennessee"))
        else TZ_ESTE
    )

    ahora_estado = datetime.now(tz_estado)
    hora_sorteo = parsear_hora_sorteo(nombre_db)

    if hora_sorteo:
        hora, minuto = hora_sorteo
        hoy_sorteo = ahora_estado.replace(
            hour=hora, minute=minuto, second=0, microsecond=0
        )
        dt_sorteo = (
            hoy_sorteo
            if ahora_estado >= hoy_sorteo
            else hoy_sorteo - timedelta(days=1)
        )
    else:
        dt_sorteo = ahora_estado

    fecha_local = dt_sorteo.strftime("%Y-%m-%d")
    fecha_cuba = dt_sorteo.astimezone(TZ_CUBA).strftime("%Y-%m-%d")

    return fecha_local, fecha_cuba


def calcular_fecha_esperada_usa(nombre_db):
    # Se conserva como compatibilidad: devuelve la fecha Cuba.
    return calcular_fechas_usa(nombre_db)[1]

def normalizar_nombre(nombre):
    return " ".join(nombre.split())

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
    previas = 0
    for _ in range(max_intentos):
        actuales = page.locator('div[data-lottery-name]').count()
        if actuales == previas:
            print(f"  ✅ Scroll completado. Tarjetas: {actuales}")
            return
        previas = actuales
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(pausa_ms)
    print(f"  ⚠️ Máximo de scrolls alcanzado. Tarjetas: {previas}")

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
        numeros = extraer_numeros_validos(soup)[:3]
        if numeros and len(numeros) >= 2:
            return [{
                "sorteo_nombre": nombre_forzado,
                "numeros": numeros,
                "fecha": calcular_fecha_sorteo_enloteria(nombre_forzado),
                "fuente": "enloteria",
            }]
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
def scrape_lotteryusa(page):
    print("Extrayendo USA (lotteryusa.com) con Playwright...")
    resultados = []
    print(f"  Fecha actual Este (EE.UU.): {fecha_este()}")
    print(f"  Fecha actual Cuba: {fecha_cuba()}")

    for nombre_db, juegos in URLS_MULTI.items():
        fecha_local_esperada, fecha_esperada = calcular_fechas_usa(nombre_db)
        resultado_sorteo = {
            "sorteo_nombre": nombre_db, "fecha": fecha_esperada, "fuente": "lotteryusa",
            "pick2": "", "pick3": "", "pick4": "", "pick5": "",
            "fijo": "", "corrido_1": "", "corrido_2": "",
        }

        exito_total = False
        for juego, urls in juegos.items():
            exito_juego = False
            for url in urls:
                if exito_juego:
                    break
                for intento in range(3):
                    try:
                        # ⬅️ CORREGIDO: Playwright en vez de requests
                        page.goto(url, wait_until="domcontentloaded", timeout=30000)
                        page.wait_for_timeout(3000)  # pausa para JS
                        soup = BeautifulSoup(page.content(), 'html.parser')
                        tarjeta = _extraer_tarjeta_lotteryusa(soup)
                        if not tarjeta:
                            continue

                        fecha_tarjeta = _extraer_fecha_lotteryusa(tarjeta, nombre_db)

                        if fecha_tarjeta is None:
                            print(f"  ⏳ [{nombre_db} - {juego}] Fecha aún no publicada; se reintentará.")
                            continue

                        # Comparar con la fecha local del sorteo.
                        # NO contra "hoy en ET". Permite capturar el sorteo nocturno
                        # de Georgia (11:34 PM) aunque el run caiga después de medianoche.
                        if fecha_tarjeta != fecha_local_esperada:
                            print(f"  ⏭️ [{nombre_db} - {juego}] Omitido: tarjeta muestra {fecha_tarjeta}, se esperaba {fecha_local_esperada}.")
                            exito_juego = True
                            break

                        numeros = _extraer_numeros_lotteryusa(tarjeta)
                        cantidad_requerida = int(juego.replace("pick", ""))

                        if (
                            len(numeros) < cantidad_requerida
                            or any(
                                not str(n).strip().isdigit()
                                for n in numeros[:cantidad_requerida]
                            )
                        ):
                            print(
                                f"  ⏳ [{nombre_db} - {juego}] "
                                f"Resultado incompleto: {numeros}. "
                                f"Se necesitan {cantidad_requerida} números."
                            )
                            continue

                        numeros = numeros[:cantidad_requerida]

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
                        print(f"  ❌ [{nombre_db} - {juego}] Error intento {intento+1} ({url}): {e}")
                        time.sleep(2)

        if exito_total:
            resultados.append(resultado_sorteo)
        else:
            print(f"  ⚠️ No se pudo extraer ningún dato nuevo para {nombre_db}.")

    return resultados

def main():
    todos_nuevos = []

    # ⬅️ CORREGIDO: fechas base calculadas UNA sola vez
    now_cuba = datetime.now(TZ_CUBA)
    hoy_cuba = now_cuba.strftime("%Y-%m-%d")
    ayer_cuba = (now_cuba - timedelta(days=1)).strftime("%Y-%m-%d")
    now_et = datetime.now(TZ_ESTE)
    hoy_et = now_et.strftime("%Y-%m-%d")
    ayer_et = (now_et - timedelta(days=1)).strftime("%Y-%m-%d")

    print("=== INICIO SCRAPER ===")
    print(f"Fecha Cuba: {hoy_cuba}")
    print(f"Fecha Este: {hoy_et}")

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

        # ⬅️ CORREGIDO: lotteryusa DENTRO del with para reutilizar el page
        try:
            res = scrape_lotteryusa(page)
            print(f"  → {len(res)} sorteos de lotteryusa")
            todos_nuevos.extend(res)
        except Exception as e:
            print(f"Error en lotteryusa: {e}")

        browser.close()

    # ── Cargar resultados previos válidos (hoy y ayer) ──
    guardados = []
    if os.path.exists(ARCHIVO_JSON):
        try:
            with open(ARCHIVO_JSON, "r", encoding="utf-8") as f:
                guardados = json.load(f)
        except Exception:
            guardados = []

    dic = {}
    for r in guardados:
        # Las fechas almacenadas en el JSON corresponden a Cuba UTC-4.
        if r.get("fecha") in (hoy_cuba, ayer_cuba):
            dic[f"{r['sorteo_nombre']}|{r['fecha']}"] = r
    for n in todos_nuevos:
        clave = f"{n['sorteo_nombre']}|{n['fecha']}"
        anterior = dic.get(clave, {})
        combinado = dict(anterior)

        combinado.update({
            k: v for k, v in n.items()
            if v not in (None, "")
        })

        # Recalcular derivados cuando llega el Pick correspondiente.
        if combinado.get("pick3"):
            pick3 = str(combinado["pick3"])
            if len(pick3) >= 3:
                combinado["fijo"] = pick3[-2:]

        if combinado.get("pick4"):
            pick4 = str(combinado["pick4"])
            if len(pick4) >= 4:
                combinado["corrido_1"] = pick4[:2]
                combinado["corrido_2"] = pick4[2:4]

        dic[clave] = combinado

    # Filtro 2 dias (sin ventana de gracia)
    finales_filtrados = []
    descartados = []

    for r in dic.values():
        fecha = r.get('fecha')
        fuente = r.get('fuente', '')
        # Ambas fuentes guardan la fecha convertida a Cuba UTC-4.
        fechas_validas = (hoy_cuba, ayer_cuba)
        if fecha in fechas_validas:
            finales_filtrados.append(r)
        else:
            descartados.append(r)

    with open(ARCHIVO_JSON, "w", encoding="utf-8") as f:
        json.dump(finales_filtrados, f, ensure_ascii=False, indent=2)

    print(f"✅ Guardados {len(finales_filtrados)} resultados vigentes "
          f"(fechas Cuba UTC-4: {hoy_cuba} y {ayer_cuba}).")
    if descartados:
        print(f"⏭️  Descartados {len(descartados)} resultados de fechas no vigentes:")
        for d in descartados:
            print(f"     - {d['sorteo_nombre']} | {d['fecha']} | {d.get('fuente')}")

    print("\n=== RESUMEN ===")
    print(f"Total sorteos en JSON: {len(finales_filtrados)}")
    print(f"Fecha Cuba: {hoy_cuba}")
    print(f"Fecha ET:   {hoy_et}")

if __name__ == "__main__":
    main()
