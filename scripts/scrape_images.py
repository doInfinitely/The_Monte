"""Scrape real product images from eBay, Mercari, and Poshmark.

Runs a VISIBLE browser so you can solve CAPTCHAs when they appear.
The script detects challenge pages and pauses until you solve them.

Usage::

    python -m scripts.scrape_images --out samples/ref_25 --target 1000
    python -m scripts.scrape_images --out samples/ref_25 --target 100 --sources ebay
    python -m scripts.scrape_images --out samples/ref_25 --target 500 --sources ebay mercari
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus

import httpx

log = logging.getLogger(__name__)

# Diverse product queries across categories
QUERIES = [
    # Apparel & shoes
    "nike air max 90", "adidas ultraboost", "new balance 990",
    "levi 501 jeans", "carhartt wip jacket", "patagonia better sweater",
    "north face nuptse jacket", "lululemon align leggings", "doc martens 1460",
    "birkenstock arizona sandals", "converse chuck taylor high top",
    "jordan 1 retro high", "vans old skool", "ugg classic mini boot",
    "ralph lauren polo shirt", "champion reverse weave hoodie",
    # Electronics
    "canon eos r6 camera", "sony wh1000xm5 headphones", "apple airpods pro",
    "nintendo switch oled", "bose quietcomfort earbuds", "kindle paperwhite",
    "gopro hero 12", "fujifilm instax mini", "mechanical keyboard switches",
    "ipad pro 11 inch", "samsung galaxy watch", "beats studio pro",
    "logitech mx master mouse", "jbl charge 5 speaker",
    # Home & kitchen
    "kitchenaid artisan mixer", "vitamix 5200 blender", "instant pot duo",
    "le creuset dutch oven", "yeti rambler 20oz", "stanley quencher h2",
    "dyson v15 detect vacuum", "roomba j7 robot vacuum", "lodge cast iron skillet",
    "ninja air fryer xl", "breville barista express", "cuisinart food processor",
    # Bags & accessories
    "coach tabby shoulder bag", "fjallraven kanken backpack", "ray ban wayfarer",
    "tumi alpha bravo backpack", "herschel little america", "fossil grant watch",
    "kate spade cameron", "michael kors jet set tote", "longchamp le pliage",
    "dooney bourke florentine",
    # Collectibles & misc
    "vintage vinyl record lot", "pokemon tcg booster box", "lego star wars set",
    "funko pop vinyl figure", "vintage pyrex mixing bowl", "herman miller aeron",
    "mid century modern table lamp", "vintage levis trucker jacket",
    "sterling silver pendant necklace", "antique brass desk lamp",
]


# -- CAPTCHA detection --------------------------------------------------------

CAPTCHA_INDICATORS = [
    "splashui/challenge",
    "captcha",
    "verify you are human",
    "robot",
    "unusual traffic",
    "security check",
    "blocked",
    "access denied",
]


async def _check_for_captcha(page) -> bool:
    """Check if the current page is a CAPTCHA/challenge page."""
    try:
        url = page.url.lower()
        for indicator in CAPTCHA_INDICATORS:
            if indicator in url:
                return True

        content = await page.content()
        content_lower = content.lower()
        captcha_phrases = [
            "verify you are human",
            "prove you're not a robot",
            "security challenge",
            "complete the captcha",
            "unusual traffic",
            "please verify",
            "robot check",
        ]
        for phrase in captcha_phrases:
            if phrase in content_lower:
                return True
    except Exception:
        pass
    return False


async def _wait_for_captcha_solve(page, source: str):
    """Pause and wait for the user to solve a CAPTCHA."""
    print(f"\n{'='*60}")
    print(f"  CAPTCHA DETECTED on {source}!")
    print(f"  Current URL: {page.url}")
    print(f"  Please solve the CAPTCHA in the browser window.")
    print(f"  The script will auto-resume when the page changes...")
    print(f"{'='*60}\n")

    # Wait for the URL to change (captcha solved → redirect to real page)
    captcha_url = page.url
    while True:
        await asyncio.sleep(1)
        try:
            current_url = page.url
            if current_url != captcha_url:
                # URL changed — check if we're past the captcha
                is_still_captcha = await _check_for_captcha(page)
                if not is_still_captcha:
                    print(f"  CAPTCHA solved! Continuing...\n")
                    await asyncio.sleep(1)  # small grace period
                    return
        except Exception:
            pass


# -- image extraction per source ----------------------------------------------

async def _extract_ebay_images(page) -> list[str]:
    """Extract image URLs from eBay search results page."""
    urls = []
    try:
        elements = await page.query_selector_all("li.s-item img")
        for el in elements[:60]:
            src = await el.get_attribute("src")
            if not src:
                src = await el.get_attribute("data-src")
            if src and "ebayimg.com" in src and "gif" not in src.lower():
                # Upgrade to larger size
                src = re.sub(r'/s-l\d+\.', '/s-l500.', src)
                src = re.sub(r'/thumbs/', '/images/', src)
                urls.append(src)
    except Exception as e:
        log.debug("eBay image extraction error: %s", e)
    return list(dict.fromkeys(urls))


async def _extract_mercari_images(page) -> list[str]:
    """Extract image URLs from Mercari search results page."""
    urls = []
    try:
        # Try various selectors for Mercari's React frontend
        for selector in [
            "[data-testid='ItemCell'] img",
            "a[href*='/item/'] img",
            "[class*='ItemCell'] img",
            "img[src*='mercdn.net']",
        ]:
            elements = await page.query_selector_all(selector)
            if elements:
                for el in elements[:60]:
                    src = await el.get_attribute("src")
                    if src and "mercdn.net" in src:
                        urls.append(src)
                break
    except Exception as e:
        log.debug("Mercari image extraction error: %s", e)
    return list(dict.fromkeys(urls))


async def _extract_poshmark_images(page) -> list[str]:
    """Extract image URLs from Poshmark search results page."""
    urls = []
    try:
        for selector in [
            "img.tile__photo",
            "[data-et-name='listing'] img",
            ".card--small img",
            "img[src*='cloudfront.net/posts']",
            "img[src*='poshmark']",
        ]:
            elements = await page.query_selector_all(selector)
            if elements:
                for el in elements[:60]:
                    src = await el.get_attribute("src")
                    if src and src.startswith("http"):
                        urls.append(src)
                break
    except Exception as e:
        log.debug("Poshmark image extraction error: %s", e)
    return list(dict.fromkeys(urls))


# -- search URL builders ------------------------------------------------------

def _ebay_url(query: str) -> str:
    return f"https://www.ebay.com/sch/i.html?_nkw={quote_plus(query)}&LH_Sold=1&LH_Complete=1&_sop=13"

def _mercari_url(query: str) -> str:
    return f"https://www.mercari.com/search/?keyword={quote_plus(query)}&status=sold_out"

def _poshmark_url(query: str) -> str:
    return f"https://poshmark.com/search?query={quote_plus(query)}&type=listings&availability=sold_out"


SOURCE_CONFIG = {
    "ebay": {"url_fn": _ebay_url, "extract_fn": _extract_ebay_images, "wait_sel": "li.s-item", "wait_ms": 3000},
    "mercari": {"url_fn": _mercari_url, "extract_fn": _extract_mercari_images, "wait_sel": None, "wait_ms": 5000},
    "poshmark": {"url_fn": _poshmark_url, "extract_fn": _extract_poshmark_images, "wait_sel": None, "wait_ms": 3000},
}


# -- image downloader ---------------------------------------------------------

async def _download_one(client: httpx.AsyncClient, url: str, out_dir: str, prefix: str) -> str | None:
    """Download one image. Returns filepath or None."""
    try:
        resp = await client.get(url, timeout=15.0, follow_redirects=True)
        if resp.status_code != 200:
            return None
        data = resp.content
        if len(data) < 2000:
            return None

        ct = resp.headers.get("content-type", "")
        if "image" not in ct and not any(url.lower().endswith(e) for e in (".jpg", ".jpeg", ".png", ".webp")):
            return None

        h = hashlib.md5(data).hexdigest()[:12]
        ext = ".jpg"
        if "png" in ct:
            ext = ".png"
        elif "webp" in ct:
            ext = ".webp"

        path = os.path.join(out_dir, f"{prefix}_{h}{ext}")
        if os.path.exists(path):
            return None
        with open(path, "wb") as f:
            f.write(data)
        return path
    except Exception:
        return None


async def _download_batch(urls: list[str], out_dir: str, prefix: str) -> int:
    """Download images with bounded concurrency."""
    sem = asyncio.Semaphore(8)
    count = 0

    async def _dl(url):
        nonlocal count
        async with sem:
            async with httpx.AsyncClient(
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
            ) as client:
                r = await _download_one(client, url, out_dir, prefix)
                if r:
                    count += 1

    await asyncio.gather(*[_dl(u) for u in urls], return_exceptions=True)
    return count


# -- main orchestrator --------------------------------------------------------

async def _main(args: argparse.Namespace) -> None:
    from playwright.async_api import async_playwright

    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    target = args.target
    sources = args.sources

    print(f"Target: {target} images from {sources}")
    print(f"Queries: {len(QUERIES)} product searches")
    print(f"Output: {out_dir}/")
    print(f"Browser: VISIBLE (headless=False) — solve CAPTCHAs when prompted")
    print()

    total = 0

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = await context.new_page()

        for qi, query in enumerate(QUERIES):
            if total >= target:
                break

            for source in sources:
                if total >= target:
                    break

                cfg = SOURCE_CONFIG[source]
                url = cfg["url_fn"](query)

                print(f"  [{qi+1}/{len(QUERIES)}] {source}: \"{query}\"", end="", flush=True)

                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(cfg["wait_ms"] / 1000)

                    # Check for CAPTCHA
                    if await _check_for_captcha(page):
                        await _wait_for_captcha_solve(page, source)
                        # After solving, the page may have redirected — re-navigate
                        if source not in page.url.lower():
                            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                            await asyncio.sleep(cfg["wait_ms"] / 1000)

                    # Wait for content selector if specified
                    if cfg["wait_sel"]:
                        try:
                            await page.wait_for_selector(cfg["wait_sel"], timeout=5000)
                        except Exception:
                            pass

                    # Scroll to load more results
                    for _ in range(3):
                        await page.evaluate("window.scrollBy(0, window.innerHeight)")
                        await asyncio.sleep(0.5)

                    # Extract image URLs
                    img_urls = await cfg["extract_fn"](page)

                    if img_urls:
                        print(f" -> {len(img_urls)} images", end="", flush=True)
                        prefix = f"{source}_{qi:03d}"
                        n = await _download_batch(img_urls, out_dir, prefix)
                        total += n
                        print(f" -> {n} saved ({total} total)")
                    else:
                        print(" -> 0 found")

                except Exception as e:
                    print(f" -> ERROR: {e}")

                # Rate limiting
                await asyncio.sleep(2)
            await asyncio.sleep(1)

        await browser.close()

    final = len([f for f in os.listdir(out_dir)
                 if f.endswith((".jpg", ".jpeg", ".png", ".webp"))])
    print(f"\nDone! {final} images in {out_dir}/")


def main():
    ap = argparse.ArgumentParser(description="Scrape product images for MCTS reference set")
    ap.add_argument("--out", default="samples/ref_25", help="Output directory")
    ap.add_argument("--target", type=int, default=1000, help="Target number of images")
    ap.add_argument("--sources", nargs="+", default=["ebay", "mercari", "poshmark"],
                    choices=["ebay", "mercari", "poshmark"], help="Sources to scrape")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
