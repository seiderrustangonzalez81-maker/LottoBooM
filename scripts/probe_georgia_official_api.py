#!/usr/bin/env python3
"""Read-only live probe of the Georgia Lottery's official Cash Three/Four pages."""

import json

from playwright.sync_api import sync_playwright

from scraper import scrape_georgia_oficial


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        rows = scrape_georgia_oficial(page)
        browser.close()

    safe_rows = [
        {
            "sorteo_nombre": row.get("sorteo_nombre"),
            "fecha": row.get("fecha"),
            "pick3": row.get("pick3"),
            "pick4": row.get("pick4"),
            "fuente": row.get("fuente"),
        }
        for row in rows
    ]
    print("GEORGIA_OFFICIAL_PAGE_ROWS=" + json.dumps(safe_rows, ensure_ascii=False))
    if not rows:
        print("No hay resultados vigentes en las páginas oficiales; no se importará nada.")
    else:
        print(f"Georgia official parser returned {len(rows)} current draw rows.")


if __name__ == "__main__":
    main()
