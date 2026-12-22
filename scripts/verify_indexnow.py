#!/usr/bin/env python3
"""Verify the IndexNow key file, robots.txt sitemap reference and sitemap URL canonicals.

Defaults to --dry-run: checks the local static files offline and reads the live site without
changing anything, so a missing deployed key is reported as pending deploy. Use --verify-live
after deploy to fail on any local or live gap.
"""
from __future__ import annotations

import argparse
import html
import pathlib
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT if (ROOT / "robots.txt").is_file() else ROOT / "site"
SITE_URL = "https://extension-licenses.listingrail.com/"
KEY = "3d99dd2f2edc2292aca87ca317612359"
KEY_FILE = f"{KEY}.txt"
ROBOTS_SITEMAP = f"Sitemap: {SITE_URL}sitemap.xml"
PROBE = {"X-IE-Probe": "1", "User-Agent": "extension-licenses-landing-indexnow/1.0"}
SITEMAP_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
LINK_TAG = re.compile(r"<link\b[^>]*>", re.I)
ATTR = re.compile(r"""([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def canonical_of(markup: str) -> str | None:
    for tag in LINK_TAG.findall(markup):
        attrs = {name.lower(): (double or single) for name, double, single in ATTR.findall(tag)}
        if "canonical" in attrs.get("rel", "").lower().split():
            return html.unescape(attrs.get("href", "")).strip()
    return None


def fetch(url: str, timeout: int = 25) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers=PROBE)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), {k.lower(): v for k, v in exc.headers.items()}
    except urllib.error.URLError as exc:
        return 0, str(exc.reason).encode("utf-8", "replace"), {}


def parse_sitemap(body: bytes) -> list[str]:
    root = ET.fromstring(body.decode("utf-8"))
    return [element.text.strip() for element in root.findall(".//s:loc", SITEMAP_NS) if element.text]


def local_file_for(url: str) -> pathlib.Path:
    path = url.removeprefix(SITE_URL).strip("/")
    return SITE / path / "index.html" if path else SITE / "index.html"


def local_problems() -> list[str]:
    problems: list[str] = []
    key_path = SITE / KEY_FILE
    if not key_path.is_file():
        problems.append(f"missing local key file: site/{KEY_FILE}")
    elif key_path.read_bytes() != KEY.encode("utf-8"):
        problems.append(f"site/{KEY_FILE} must be exactly {KEY} (no newline or HTML)")
    robots_path = SITE / "robots.txt"
    if not robots_path.is_file():
        problems.append("missing site/robots.txt")
    elif ROBOTS_SITEMAP not in robots_path.read_text(encoding="utf-8"):
        problems.append(f"robots.txt missing line: {ROBOTS_SITEMAP}")
    sitemap_path = SITE / "sitemap.xml"
    if not sitemap_path.is_file():
        problems.append("missing site/sitemap.xml")
        return problems
    try:
        urls = parse_sitemap(sitemap_path.read_bytes())
    except (ET.ParseError, UnicodeDecodeError) as exc:
        problems.append(f"site/sitemap.xml is not valid XML: {exc}")
        return problems
    if SITE_URL.rstrip("/") not in [u.rstrip("/") for u in urls]:
        problems.append(f"sitemap.xml missing {SITE_URL}")
    for url in urls:
        if not url.startswith(SITE_URL):
            problems.append(f"sitemap URL is not on {SITE_URL}: {url}")
            continue
        page = local_file_for(url)
        if not page.is_file():
            problems.append(f"sitemap URL has no local page: {url} ({page.relative_to(ROOT)})")
            continue
        canonical = canonical_of(page.read_text(encoding="utf-8", errors="replace"))
        if canonical != url:
            problems.append(f"local canonical mismatch for {url}: {canonical!r}")
    return problems


def live_problems() -> list[str]:
    problems: list[str] = []
    status, body, headers = fetch(SITE_URL + KEY_FILE)
    content_type = headers.get("content-type", "")
    if status != 200:
        problems.append(f"GET {SITE_URL}{KEY_FILE} answered HTTP {status}")
    elif body != KEY.encode("utf-8"):
        problems.append(f"GET {SITE_URL}{KEY_FILE} body is {body[:80]!r}, expected {KEY!r}")
    if status == 200 and not content_type.lower().startswith("text/plain"):
        problems.append(f"GET {SITE_URL}{KEY_FILE} content-type is {content_type!r}, expected text/plain")
    status, body, _ = fetch(SITE_URL + "robots.txt")
    robots = body.decode("utf-8", "replace")
    if status != 200:
        problems.append(f"GET {SITE_URL}robots.txt answered HTTP {status}")
    elif ROBOTS_SITEMAP not in robots:
        problems.append(f"live robots.txt missing line: {ROBOTS_SITEMAP}")
    status, body, _ = fetch(SITE_URL + "sitemap.xml")
    if status != 200:
        problems.append(f"GET {SITE_URL}sitemap.xml answered HTTP {status}")
        return problems
    try:
        urls = parse_sitemap(body)
    except (ET.ParseError, UnicodeDecodeError) as exc:
        problems.append(f"live sitemap.xml is not valid XML: {exc}")
        return problems
    if not urls:
        problems.append("live sitemap.xml has no URLs")
    for url in urls:
        page_status, page_body, _ = fetch(url)
        if page_status != 200:
            problems.append(f"GET {url} answered HTTP {page_status}")
            continue
        canonical = canonical_of(page_body.decode("utf-8", "replace"))
        if canonical != url:
            problems.append(f"live canonical mismatch for {url}: {canonical!r}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--verify-live", action="store_true")
    args = parser.parse_args()
    local = local_problems()
    live = live_problems()
    if args.verify_live:
        problems = [f"local: {p}" for p in local] + [f"live: {p}" for p in live]
        if problems:
            for problem in problems:
                print("FAIL:", problem)
            return 1
        print(f"OK: live {SITE_URL}{KEY_FILE} returns HTTP 200 text/plain with the exact key, robots.txt references the sitemap and all sitemap URLs return HTTP 200 with self-referencing canonicals")
        return 0
    for problem in local:
        print("LOCAL FAIL:", problem)
    for problem in live:
        print("LIVE PENDING:", problem)
    if local:
        return 1
    if live:
        print("Dry run complete: local key, robots and sitemap canonicals are ready; live site needs the key file deployed.")
    else:
        print("Dry run complete: local and live key file, robots sitemap line and sitemap canonicals all pass.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
