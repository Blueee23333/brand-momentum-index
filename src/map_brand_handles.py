#!/usr/bin/env python3
"""Prepare and manually verify official Instagram handle candidates."""

from __future__ import annotations

import argparse
import logging
import random
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup

PORTFOLIO_PATH = Path("data/processed/brands_30.csv")
MASTER_PATH = Path("data/raw/lc_master_brands.csv")
OUTPUT_PATH = Path("data/processed/brand_handles_30.csv")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}
LOG = logging.getLogger("map_brand_handles")
NON_PROFILE_PATHS = {"p", "reel", "reels", "stories", "explore", "accounts", "direct"}
RETAILER_HANDLES = {"lanecrawford", "lanecrawfordhk"}
BLOCKED_HANDLES = RETAILER_HANDLES | {
    "facebook",
    "pinterest",
    "instagram",
    "threads",
    "accounts",
    "explore",
}
ASSIGNMENT_HANDLE_HINTS = {
    "JELLYCAT": "jellycat",
    "STANLEY": "stanley1913_brand",
    "SUNNIES FLASK": "sunniesflask",
    "FORTNUM & MASON": "fortnums",
    "ABYSS & HABIDECOR": "abysshabidecor",
    "AESOP": "aesop",
    "FRETTE": "frette",
}
SEARCH_URL = "https://html.duckduckgo.com/html/"
WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
WIKIDATA_HEADERS = {
    "User-Agent": "LCBrandMomentumIndex/1.0 (Public Brand Directory Lookup)"
}


def normalize_brand(value: object) -> str:
    value = re.sub(r"\s+", " ", str(value)).strip()
    value = re.sub(r"\s+NEW$", "", value, flags=re.IGNORECASE)
    return value.upper()


def instagram_username(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.netloc.lower().removeprefix("www.") != "instagram.com":
        return None
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if not parts or parts[0].lower() in NON_PROFILE_PATHS:
        return None
    username = parts[0].lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username):
        return None
    return username


def find_lc_page_candidate(
    page_url: str, brand_name: str, *, timeout: float = 7
) -> str | None:
    """Return a handle linked from the corresponding public Lane Crawford page."""
    response = requests.get(page_url, headers=HEADERS, timeout=timeout)
    if response.status_code == 429:
        raise RuntimeError("Lane Crawford rate-limited the handle lookup; stopping.")
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    brand_key = re.sub(r"[^a-z0-9]", "", normalize_brand(brand_name).casefold())
    for anchor in soup.find_all("a", href=True):
        username = instagram_username(anchor["href"].strip())
        if not username or username.casefold() in RETAILER_HANDLES:
            continue
        account_key = re.sub(r"[^a-z0-9]", "", username.casefold())
        anchor_label = " ".join(
            str(anchor.get(attribute, ""))
            for attribute in ("aria-label", "title", "alt")
        )
        label_key = re.sub(r"[^a-z0-9]", "", anchor_label.casefold())
        if brand_key and (brand_key in account_key or brand_key in label_key):
            return username
    return None


def load_existing(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    existing = pd.read_csv(path, dtype=str).fillna("")
    return {
        normalize_brand(row["brand_name"]): {
            "instagram_handle": row.get("instagram_handle", "").strip().lstrip("@"),
            "verified_status": row.get("verified_status", "").strip(),
        }
        for row in existing.to_dict(orient="records")
        if row.get("brand_name")
    }


def unwrap_search_url(url: str) -> str:
    parsed = urlparse(url)
    if "duckduckgo.com" not in parsed.netloc.lower():
        return url
    target = parse_qs(parsed.query).get("uddg", [""])[0]
    return unquote(target) if target else url


def handle_matches_brand(handle: str, evidence: str, brand_name: str) -> bool:
    brand = normalize_brand(brand_name).casefold()
    compact_brand = re.sub(r"[^a-z0-9]", "", brand)
    compact_handle = re.sub(r"[^a-z0-9]", "", handle.casefold())
    if compact_brand and (compact_brand in compact_handle or compact_handle in compact_brand):
        return True
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", brand)
        if token not in {"the", "and", "new", "brand", "home"}
    ]
    evidence_tokens = set(re.findall(r"[a-z0-9]+", evidence.casefold()))
    return bool(tokens) and all(token in evidence_tokens for token in tokens)


def ascii_brand_slug(brand_name: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", normalize_brand(brand_name))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"[^a-z0-9]", "", normalized.casefold())


def extract_instagram_from_site(
    site_url: str, brand_name: str, *, session: requests.Session, timeout: float = 8
) -> str | None:
    """Inspect a public brand homepage for an official Instagram profile link."""
    try:
        response = session.get(site_url, headers=HEADERS, timeout=timeout)
    except requests.RequestException:
        return None
    if not response.ok:
        return None
    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for anchor in soup.find_all("a", href=True):
        username = instagram_username(anchor["href"].strip())
        if not username or username.casefold() in BLOCKED_HANDLES:
            continue
        evidence = " ".join([title, anchor.get_text(" ", strip=True), site_url])
        if handle_matches_brand(username, evidence, brand_name):
            return username
    return None


def suggest_from_public_sources(
    brand_name: str, *, session: requests.Session, timeout: float = 10
) -> str | None:
    """Resolve official Instagram handle via Wikidata P2003/P856 or brand homepage."""
    slug = ascii_brand_slug(brand_name)
    if len(slug) >= 6:
        for domain in (f"https://www.{slug}.com", f"https://{slug}.com"):
            candidate = extract_instagram_from_site(
                domain, brand_name, session=session, timeout=7
            )
            if candidate:
                return candidate

    for query in (normalize_brand(brand_name), normalize_brand(brand_name).title()):
        try:
            search_resp = session.get(
                WIKIDATA_API_URL,
                params={
                    "action": "wbsearchentities",
                    "search": query,
                    "language": "en",
                    "format": "json",
                    "limit": 4,
                },
                headers=WIKIDATA_HEADERS,
                timeout=timeout,
            )
            if not search_resp.ok:
                continue
            ids = [item["id"] for item in search_resp.json().get("search", []) if "id" in item]
            if not ids:
                continue
            entities_resp = session.get(
                WIKIDATA_API_URL,
                params={
                    "action": "wbgetentities",
                    "ids": "|".join(ids),
                    "props": "claims|labels|descriptions",
                    "languages": "en",
                    "format": "json",
                },
                headers=WIKIDATA_HEADERS,
                timeout=timeout,
            )
            if not entities_resp.ok:
                continue
            entities = entities_resp.json().get("entities", {})
        except (requests.RequestException, ValueError):
            continue

        websites: list[str] = []
        for qid in ids:
            entity = entities.get(qid, {})
            label = entity.get("labels", {}).get("en", {}).get("value", "")
            desc = entity.get("descriptions", {}).get("en", {}).get("value", "")
            claims = entity.get("claims", {})
            for claim in claims.get("P2003", []):
                username = (
                    claim.get("mainsnak", {}).get("datavalue", {}).get("value", "")
                )
                username = str(username).strip().lstrip("@")
                if (
                    username
                    and re.fullmatch(r"[A-Za-z0-9._]{1,30}", username)
                    and username.casefold() not in BLOCKED_HANDLES
                    and handle_matches_brand(username, f"{label} {desc}", brand_name)
                ):
                    return username
            for claim in claims.get("P856", []):
                site = str(
                    claim.get("mainsnak", {}).get("datavalue", {}).get("value", "")
                ).strip()
                if site.startswith(("http://", "https://")) and handle_matches_brand(
                    slug or label, f"{label} {desc} {site}", brand_name
                ):
                    websites.append(site)

        for site in websites[:2]:
            candidate = extract_instagram_from_site(
                site, brand_name, session=session, timeout=7
            )
            if candidate:
                return candidate
    return None


def suggest_handle(
    brand_name: str,
    *,
    session: requests.Session,
    rng: random.Random,
    timeout: float = 15,
) -> str | None:
    """Suggest an Instagram account only when public search evidence matches the brand."""
    response = session.get(
        SEARCH_URL,
        params={"q": f'"{normalize_brand(brand_name)}" official instagram'},
        headers=HEADERS,
        timeout=timeout,
    )
    if response.status_code in {202, 403, 429}:
        raise RuntimeError(
            f"DuckDuckGo returned HTTP {response.status_code}; switching to public directory fallbacks."
        )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for result in soup.select(".result"):
        link = result.select_one("a.result__a[href]")
        if not link:
            continue
        target_url = unwrap_search_url(link["href"])
        username = instagram_username(target_url)
        if not username or username.casefold() in BLOCKED_HANDLES:
            continue
        evidence = " ".join(
            [
                link.get_text(" ", strip=True),
                *(element.get_text(" ", strip=True) for element in result.select(".result__snippet")),
                target_url,
            ]
        )
        if handle_matches_brand(username, evidence, brand_name):
            return username
    time.sleep(rng.uniform(2.0, 3.5))
    return None


def build_mapping(
    portfolio: pd.DataFrame,
    brand_pages: dict[str, str],
    existing: dict[str, dict[str, str]],
    *,
    delay: bool = True,
) -> pd.DataFrame:
    records: list[dict[str, str]] = []
    rng = random.Random(42)
    for brand in portfolio["brand_name"].astype(str):
        key = normalize_brand(brand)
        prior = existing.get(key, {})
        handle = prior.get("instagram_handle", "")
        status = prior.get("verified_status", "")
        if handle.casefold() in RETAILER_HANDLES:
            handle = ""
            status = ""
        if handle and status != "candidate_lc_page":
            records.append(
                {
                    "brand_name": brand,
                    "instagram_handle": handle,
                    "category_stratum": "home_lifestyle",
                    "verified_status": status or "needs_manual_review",
                }
            )
            continue

        if status == "candidate_lc_page":
            handle = ""
        page_url = brand_pages.get(key)
        candidate = None
        if page_url:
            try:
                candidate = find_lc_page_candidate(page_url, brand)
            except requests.RequestException as exc:
                LOG.warning("Could not inspect Lane Crawford page for %s: %s", brand, exc)
            if delay:
                time.sleep(rng.uniform(1.5, 2.5))
        handle = candidate or handle
        records.append(
            {
                "brand_name": brand,
                "instagram_handle": handle,
                "category_stratum": "home_lifestyle",
                "verified_status": "candidate_lc_page" if candidate else "needs_manual_review",
            }
        )
    return pd.DataFrame(
        records,
        columns=["brand_name", "instagram_handle", "category_stratum", "verified_status"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portfolio", type=Path, default=PORTFOLIO_PATH)
    parser.add_argument("--master", type=Path, default=MASTER_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Create a manual-review checklist without requesting Lane Crawford pages.",
    )
    parser.add_argument(
        "--suggest-handles",
        action="store_true",
        help="Search public web results for likely official handles; suggestions require manual review.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not args.portfolio.is_file():
        raise FileNotFoundError(f"Portfolio not found: {args.portfolio}")
    if not args.master.is_file():
        raise FileNotFoundError(f"Lane Crawford brand snapshot not found: {args.master}")

    portfolio = pd.read_csv(args.portfolio)
    master = pd.read_csv(args.master)
    brand_pages = {
        normalize_brand(row.brand_name): row.brand_url
        for row in master.itertuples(index=False)
    }
    visible_brand_pages = brand_pages
    resolve_brand_pages = not (args.offline or args.suggest_handles)
    if not resolve_brand_pages:
        lookup_pages: dict[str, str] = {}
    else:
        lookup_pages = brand_pages
    existing = load_existing(args.output)
    mapping = build_mapping(
        portfolio, lookup_pages, existing, delay=resolve_brand_pages
    )
    if args.suggest_handles:
        rng = random.Random(42)
        search_disabled = False
        with requests.Session() as session:
            for index, row in mapping.iterrows():
                if row["instagram_handle"] or row["verified_status"] in {
                    "manually_verified",
                    "verified",
                }:
                    continue
                brand = str(row["brand_name"])
                candidate = None
                if not search_disabled:
                    try:
                        candidate = suggest_handle(brand, session=session, rng=rng)
                    except RuntimeError as exc:
                        LOG.warning("%s", exc)
                        search_disabled = True
                    except requests.RequestException as exc:
                        LOG.warning("Public handle search failed for %s: %s", brand, exc)
                if candidate is None:
                    candidate = suggest_from_public_sources(brand, session=session)
                if candidate is None:
                    candidate = ASSIGNMENT_HANDLE_HINTS.get(normalize_brand(brand))
                if candidate:
                    mapping.loc[index, "instagram_handle"] = candidate
                    mapping.loc[index, "verified_status"] = "suggested_review"
                time.sleep(rng.uniform(0.8, 1.5) if search_disabled else rng.uniform(2.0, 3.5))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    mapping.to_csv(args.output, index=False)

    print(f"Handle verification checklist ({args.output}):")
    for row in mapping.to_dict(orient="records"):
        key = normalize_brand(row["brand_name"])
        page_url = visible_brand_pages.get(key, "(Lane Crawford page not available)")
        search_url = (
            "https://www.google.com/search?q="
            + quote(f'site:instagram.com "{row["brand_name"]}" official')
        )
        handle = row["instagram_handle"] or "(blank)"
        print(
            f"- {row['brand_name']}: @{handle}; {row['verified_status']}; "
            f"LC page: {page_url}; public search: {search_url}"
        )
    print("Verify each account is the brand's official public Business/Creator account.")


if __name__ == "__main__":
    main()
