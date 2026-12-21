import asyncio
import json

from playwright.async_api import async_playwright

BASE = "https://gas-v2.p1.awc.lotteryservices.net/api/v2/draw-games/draws/"
QUERY = "keys=game-names,next-draws,previous-draws"
REFERER = "https://www.galottery.com/en-us/games/draw-games/cash-three.html"


async def main():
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
        url = f"{BASE}?{QUERY}"
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            status = response.status if response else None
            raw = (await page.locator("body").inner_text()).strip()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = None
            print(f"endpoint_status={status} json={isinstance(payload, (dict, list))}")
            if isinstance(payload, dict):
                print("top_level_keys=" + ",".join(sorted(payload.keys())))
                draws = payload.get("draws", [])
                print(f"draws={len(draws) if isinstance(draws, list) else 'not-a-list'}")
                if isinstance(draws, list) and draws:
                    print("draw_keys=" + ",".join(sorted(draws[0].keys())))
                    print("sample=" + json.dumps(draws[0], ensure_ascii=False)[:1200])
            elif isinstance(payload, list):
                print(f"items={len(payload)}")
                if payload:
                    print("sample=" + json.dumps(payload[0], ensure_ascii=False)[:1200])
            else:
                print("Endpoint returned non-JSON content; keep HTML extraction as the only validated path.")
        except Exception as error:
            print(f"endpoint_error={type(error).__name__}: {error}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
