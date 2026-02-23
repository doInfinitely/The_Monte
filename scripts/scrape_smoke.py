import argparse
import asyncio
from src.scrapers.browser import PlaywrightBrowserSession
from src.scrapers import ebay, mercari, poshmark
from src.core.config import settings


async def main_async(query: str):
    caps = {
        "max_text_comps_fetched": settings.max_text_comps_fetched,
        "max_comps_kept": settings.max_comps_kept,
        "max_image_compares": settings.max_image_compares,
    }
    async with PlaywrightBrowserSession(headless=True) as browser:
        e = await ebay.search_sold(query, caps, cache=None, browser=browser)
        m = await mercari.search_sold(query, caps, cache=None, browser=browser)
        p = await poshmark.search_sold(query, caps, cache=None, browser=browser)

    print("eBay:", len(e))
    print("Mercari:", len(m))
    print("Poshmark:", len(p))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", required=True)
    args = ap.parse_args()
    asyncio.run(main_async(args.query))


if __name__ == "__main__":
    main()
