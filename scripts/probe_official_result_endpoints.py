import asyncio
import json
import re
from urllib.parse import parse_qsl, parse_qs, urlsplit

from playwright.async_api import async_playwright

SITES = [
    ("Georgia Lottery", "https://www.galottery.com/en-us/games/draw-games/cash-three.html"),
    ("Haiti Bolet", "https://haitibolet.net/ht"),
    ("King Lottery", "https://www.kinglotterysxm.com/"),
    ("Anguilla Lottery", "https://anguillalottery.ai/"),
    ("Loteka", "https://loteka.com.do/quiniela/"),
    ("Lotedom", "https://lotedom.com/"),
    ("LEIDSA", "https://www.leidsa.com/"),
]
KEYWORDS = ("api", "result", "draw", "lottery", "sorteo", "quiniela", "json", "graphql")


def safe_url(raw):
    parsed = urlsplit(raw)
    keys = sorted({key for key, _ in parse_qsl(parsed.query, keep_blank_values=True)})
    params = parse_qs(parsed.query)
    safe_parts = []
    for key in keys:
        if key in ("r_tipo", "keys") and params.get(key):
            value = params[key][0]
            safe_value = (
                len(value) <= 120
                and re.fullmatch(r"[A-Za-z0-9,_-]+", value)
                and not any(word in value.lower() for word in (
                    "token", "email", "phone", "password", "secret", "cookie",
                    "session", "authorization", "user",
                ))
            )
            safe_parts.append(f"{key}={value}" if safe_value else key)
        else:
            safe_parts.append(key)
    query = ("?keys=" + ",".join(safe_parts)) if safe_parts else ""
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}{query}"


async def inspect_site(browser, name, url):
    print(f"\n=== {name}: {url} ===")
    context = await browser.new_context(
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    )
    page = await context.new_page()
    seen = set()

    def record_request(request):
        candidate = request.url.lower()
        if request.resource_type in ("xhr", "fetch") or any(word in candidate for word in KEYWORDS):
            key = (request.method, safe_url(request.url), request.resource_type)
            if key not in seen:
                seen.add(key)
                print(f"REQUEST {request.method} {request.resource_type} {key[1]}")

    pending_responses = []

    def sanitize_payload(value):
        sensitive = ("token", "email", "phone", "password", "secret", "cookie", "session", "authorization", "user")
        if isinstance(value, dict):
            return {
                key: sanitize_payload(item)
                for key, item in value.items()
                if not any(word in str(key).lower() for word in sensitive)
            }
        if isinstance(value, list):
            return [sanitize_payload(item) for item in value[:3]]
        return value

    async def record_response(response):
        candidate = response.url.lower()
        content_type = response.headers.get("content-type", "").split(";")[0]
        if response.request.resource_type in ("xhr", "fetch") or any(word in candidate for word in KEYWORDS):
            print(f"RESPONSE {response.status} {content_type} {safe_url(response.url)}")
        host = urlsplit(response.url).netloc.lower()
        path = urlsplit(response.url).path
        official_api = (
            host == "api-prod.haitibolet.net"
            and path in ("/haiti-bolet/lastResult", "/haiti-bolet")
        ) or (
            host == "lotedom.com" and path == "/api/v1/presentacion"
        ) or (
            host == "www.leidsa.com" and "/api/" in path
        )
        if official_api and "json" in content_type:
            try:
                payload = await response.json()
                safe_payload = sanitize_payload(payload)
                print("OFFICIAL_JSON " + safe_url(response.url))
                print("JSON_SAMPLE " + json.dumps(safe_payload, ensure_ascii=False)[:2800])
            except Exception as error:
                print(f"JSON_READ_ERROR {safe_url(response.url)} {type(error).__name__}")

    def schedule_response(response):
        pending_responses.append(asyncio.create_task(record_response(response)))

    page.on("request", record_request)
    page.on("response", schedule_response)
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        print(f"PAGE_STATUS {response.status if response else 'none'}")
        try:
            await page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        title = (await page.title())[:160]
        body_length = len(await page.locator("body").inner_text(timeout=10000))
        print(f"PAGE_TITLE {title!r}")
        print(f"PAGE_BODY_CHARS {body_length}")
        if pending_responses:
            await asyncio.gather(*pending_responses, return_exceptions=True)
    except Exception as error:
        print(f"PAGE_ERROR {type(error).__name__}: {error}")
    finally:
        await context.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        for name, url in SITES:
            await inspect_site(browser, name, url)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
