#!/usr/bin/env python3
"""Capture the public Lane Crawford Home & Lifestyle brand directory."""

from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

SOURCE_URL = "https://www.lanecrawford.com.hk/brand/home-lifestyle/"
OUTPUT_PATH = Path("data/raw/lc_master_brands.csv")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-HK,en;q=0.9",
}
LOG = logging.getLogger("scrape_lc_brands")


def clean_text(value: str) -> str:
    """Normalize whitespace and remove the directory's trailing NEW badge."""
    normalized = re.sub(r"\s+", " ", value).strip()
    return re.sub(r"\s+NEW$", "", normalized, flags=re.IGNORECASE).strip()


def parse_brands(html: str, base_url: str = SOURCE_URL) -> list[dict[str, str]]:
    """Extract unique brand links from the directory HTML."""
    soup = BeautifulSoup(html, "html.parser")
    brands: dict[str, dict[str, str]] = {}
    source_host = urlparse(SOURCE_URL).netloc

    for anchor in soup.find_all("a", href=True):
        name = clean_text(anchor.get_text(" ", strip=True))
        href = urljoin(base_url, anchor["href"].strip())
        parsed = urlparse(href)
        path_parts = [part for part in parsed.path.strip("/").split("/") if part]
        if (
            not name
            or parsed.netloc != source_host
            or len(path_parts) < 2
            or path_parts[0].lower() != "brand"
            or path_parts[1].lower() == "home-lifestyle"
            or path_parts[-1].lower() not in {"lifestyle", "home-lifestyle"}
        ):
            continue

        key = name.casefold()
        brands.setdefault(
            key,
            {"brand_name": name, "brand_url": href.split("?")[0].rstrip("/") + "/"},
        )

    return sorted(brands.values(), key=lambda item: item["brand_name"].casefold())


def fetch_html(local_html: Path | None) -> str:
    if local_html is not None:
        LOG.info("Reading local HTML: %s", local_html)
        return local_html.read_text(encoding="utf-8", errors="replace")

    response = requests.get(SOURCE_URL, headers=HEADERS, timeout=30)
    if response.status_code in (401, 403, 429):
        LOG.warning("HTTP %s; trying the browser renderer", response.status_code)
        return fetch_with_playwright()
    response.raise_for_status()
    html = response.text
    if parse_brands(html):
        return html
    LOG.info("No directory links found in the HTTP response; trying Playwright")
    return fetch_with_playwright()


def fetch_with_playwright() -> str:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "The page needs browser rendering, but Playwright is unavailable. "
            "Install requirements and run `playwright install chromium`, or use "
            "--local-html with a saved public directory page."
        ) from exc

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(user_agent=HEADERS["User-Agent"])
            page.goto(SOURCE_URL, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except PlaywrightTimeoutError:
                LOG.info("Page did not become network-idle; using rendered DOM")
            html = page.content()
            browser.close()
            return html
    except Exception:
        LOG.exception("Playwright could not load the public directory")
        raise


def write_immutable_snapshot(
    brands: list[dict[str, str]], output_path: Path, *, replace: bool = False
) -> None:
    """Create the requested snapshot exactly once; never silently replace it."""
    if not brands:
        raise RuntimeError("No brand links were found; refusing to write an empty snapshot.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    fd, temporary_name = tempfile.mkstemp(
        dir=output_path.parent, prefix=f".{output_path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(
                output, fieldnames=["brand_name", "brand_url", "scraped_at"]
            )
            writer.writeheader()
            for brand in brands:
                writer.writerow({**brand, "scraped_at": timestamp})
        if replace:
            os.replace(temporary_name, output_path)
        else:
            # A hard link provides exclusive creation and leaves an existing snapshot intact.
            os.link(temporary_name, output_path)
    except FileExistsError as exc:
        raise FileExistsError(
            f"{output_path} already exists and is immutable; move it aside explicitly "
            "or pass --replace-snapshot to create a replacement."
        ) from exc
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local-html",
        type=Path,
        help="Parse a browser-saved copy of the public directory instead of fetching it.",
    )
    parser.add_argument(
        "--replace-snapshot",
        action="store_true",
        help="Explicitly replace the existing immutable brand snapshot.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    html = fetch_html(args.local_html)
    # Relative links in saved HTML still belong to the public source site.
    brands = parse_brands(html, SOURCE_URL)
    write_immutable_snapshot(brands, OUTPUT_PATH, replace=args.replace_snapshot)
    print(f"Saved {len(brands)} brands to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
