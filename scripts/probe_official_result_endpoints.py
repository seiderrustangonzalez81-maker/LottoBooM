import asyncio
from urllib.parse import parse_qsl, urlsplit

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
    query = ("?keys=" + ",".join(keys)) if keys else ""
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

    def record_response(response):
        candidate = response.url.lower()
        if response.request.resource_type in ("xhr", "fetch") or any(word in candidate for word in KEYWORDS):
            content_type = response.headers.get("content-type", "").split(";")[0]
            print(f"RESPONSE {response.status} {content_type} {safe_url(response.url)}")

    page.on("request", record_request)
    page.on("response", record_response)
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        print(f"PAGE_STATUS {response.status if response else 'none'}")
        try:
            await page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        body = (await page.locator("body").inner_text(timeout=10000)).strip()
        print("BODY " + " ".join(body.split())[:700])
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
