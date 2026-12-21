import asyncio
import json
from urllib.parse import quote

from playwright.async_api import async_playwright

BASE = "https://www.galottery.com/api/v2/draw-games/draws/"
CANDIDATES = ("icash3", "icash4", "cash3", "cash4", "Cash 3", "Cash 4")
REFERER = "https://www.galottery.com/en-us/games/draw-games/cash-three.html"


async def main():
    found = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            extra_http_headers={
                "Referer": REFERER,
                "Origin": "https://www.galottery.com",
                "Accept": "application/json, text/plain, */*",
            },
        )
        page = await context.new_page()
        for game in CANDIDATES:
            url = f"{BASE}?previous-draws=10&game-names={quote(game)}"
            try:
                response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                status = response.status if response else None
                raw = (await page.locator("body").inner_text()).strip()
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    payload = None
                draws = payload.get("draws", []) if isinstance(payload, dict) else []
                print(f"candidate={game!r} status={status} draws={len(draws)}")
                if draws:
                    first = draws[0]
                    print("keys=" + ",".join(sorted(first.keys())))
                    print("sample=" + json.dumps(first, ensure_ascii=False)[:1200])
                    found.append(game)
            except Exception as error:
                print(f"candidate={game!r} error={type(error).__name__}: {error}")
        await browser.close()
    if found:
        print("GEORGIA_API_CANDIDATES=" + ",".join(found))
    else:
        print("No candidate slug returned draws; keep Georgia on hold until its official endpoint is confirmed.")


if __name__ == "__main__":
    asyncio.run(main())
