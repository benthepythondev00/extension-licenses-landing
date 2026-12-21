#!/usr/bin/env python3
"""Verify the landing page facts against the live Gumroad products and Chrome Web Store pages."""
from __future__ import annotations

import json
import pathlib
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRODUCT = json.loads((ROOT / "data" / "product.json").read_text(encoding="utf-8"))
TOKEN_FILE = pathlib.Path("/home/paseo/.secrets/gumroad-token.txt")
PROBE = {"X-IE-Probe": "1", "User-Agent": "chrome-extension-licenses-landing-verify/1.0"}


def fetch(url: str, method: str = "GET", data: bytes | None = None, headers: dict[str, str] | None = None, timeout: int = 30) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method=method, data=data, headers={**PROBE, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def list_products(token: str) -> list[dict]:
    products: list[dict] = []
    page_key = ""
    for _ in range(25):
        params = {"access_token": token}
        if page_key:
            params["page_key"] = page_key
        status, body = fetch("https://api.gumroad.com/v2/products?" + urllib.parse.urlencode(params), headers={"User-Agent": PROBE["User-Agent"]})
        if status != 200:
            raise RuntimeError(f"Gumroad products answered HTTP {status}")
        payload = json.loads(body)
        products.extend(payload.get("products") or [])
        page_key = str(payload.get("next_page_key") or "")
        if not page_key:
            break
    return products


def main() -> int:
    problems: list[str] = []
    token = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.is_file() else ""
    live_by_name = {}
    if token:
        for row in list_products(token):
            live_by_name[row.get("name") or ""] = row
        print(f"Gumroad API read: {len(live_by_name)} products")
    else:
        print("Gumroad token not found; checking public product pages only")
    for ext in PRODUCT["extensions"]:
        status, body = fetch(ext["gumroad_url"])
        page = body.decode("utf-8", "replace")
        if status != 200:
            problems.append(f"{ext['slug']}: Gumroad page answered HTTP {status}")
        if ext["price_usd"] not in page:
            problems.append(f"{ext['slug']}: Gumroad page does not show {ext['price_usd']}")
        if live_by_name:
            match = next((row for name, row in live_by_name.items() if name.startswith(ext["product_name"] + " ")), None)
            if not match:
                problems.append(f"{ext['slug']}: live Gumroad product not found in /v2/products")
            else:
                if match.get("id") != ext["gumroad_product_id"]:
                    problems.append(f"{ext['slug']}: Gumroad product id changed: {match.get('id')}")
                if int(match.get("price") or 0) != ext["price_cents"]:
                    problems.append(f"{ext['slug']}: Gumroad price changed: {match.get('price')} != {ext['price_cents']}")
                if not match.get("published"):
                    problems.append(f"{ext['slug']}: Gumroad product is not published")
                if (match.get("short_url") or match.get("url")) != ext["gumroad_url"]:
                    problems.append(f"{ext['slug']}: Gumroad URL changed: {match.get('short_url')}")
        cws_status, cws_body = fetch(ext["cws_url"])
        if cws_status != 200:
            problems.append(f"{ext['slug']}: Chrome Web Store answered HTTP {cws_status}")
        if ext["name"].encode() not in cws_body:
            problems.append(f"{ext['slug']}: Chrome Web Store page does not mention {ext['name']}")
        print(f"{ext['slug']}: Gumroad HTTP {status} {ext['price_usd']}, Chrome Web Store HTTP {cws_status}")
    first = PRODUCT["extensions"][0]
    form = urllib.parse.urlencode(
        {
            "product_id": first["gumroad_product_id"],
            "license_key": "00000000-00000000-00000000-00000000",
            "increment_uses_count": "false",
        }
    ).encode()
    status, body = fetch("https://api.gumroad.com/v2/licenses/verify", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})
    if status != 404:
        problems.append(f"license verify contract changed: HTTP {status} {body[:120]!r}")
    else:
        print("license verify contract: HTTP 404 not_found for a dummy key")
    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: live Gumroad products, prices, pages, Chrome Web Store links and license verify contract match the landing data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
