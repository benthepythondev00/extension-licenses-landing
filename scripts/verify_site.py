#!/usr/bin/env python3
"""Offline validator for the Chrome Extension Lifetime Licenses landing source, data and agent files."""
from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PRODUCT = json.loads((DATA / "product.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((DATA / "schema.json").read_text(encoding="utf-8"))
SNAPSHOT = json.loads((DATA / "live-snapshot.json").read_text(encoding="utf-8"))
ALLOWED_SCRIPT_HOSTS = {
    "www.googletagmanager.com",
    "income.146-59-68-85.nip.io",
}
NEGATION = re.compile(r"\b(?:not|no|never|without|none|does\s+not|do\s+not|is\s+not|isn't|aren't|cannot|can't|won't)\b", re.I)
FORBIDDEN_CLAIMS = [
    ("all extensions covered", re.compile(r"\b(?:all|every)\s+extensions?\s+(?:are\s+)?(?:covered|supported)\b", re.I)),
    ("official chrome endorsement", re.compile(r"\b(?:official\s+partnership|endorsed\s+by\s+google|partnered\s+with\s+google|affiliated\s+with\s+chrome)\b", re.I)),
    ("unlimited calls", re.compile(r"\b(?:unlimited\s+(?:requests|calls)|no\s+limits?)\b", re.I)),
    ("guaranteed results", re.compile(r"\b(?:guaranteed\s+(?:results?|accuracy|income|sales)|100%\s+accurate)\b", re.I)),
]
REQUIRED_UI_FILES = [
    "index.html",
    "styles.css",
    "app.js",
    "og.png",
    "favicon.ico",
    "favicon.svg",
]
REQUIRED_DATA_FILES = [
    "data/product.json",
    "data/schema.json",
    "data/live-snapshot.json",
    "robots.txt",
    "sitemap.xml",
    "llms.txt",
    "3d99dd2f2edc2292aca87ca317612359.txt",
    "README.md",
    "LICENSE",
    "CNAME",
    ".nojekyll",
    "samples/leadsnap-activation-guide.pdf",
    "samples/quicksave-activation-guide.pdf",
    "samples/focusguard-activation-guide.pdf",
    "samples/tabvault-activation-guide.pdf",
]
EXPECTED_SLUGS = ("leadsnap", "quicksave", "focusguard", "tabvault")
EXPECTED_PRICES = {"leadsnap": 2900, "quicksave": 2400, "focusguard": 2900, "tabvault": 2900}
EXPECTED_GUIDE_LINKS = {
    "/leadsnap-vs-folk-crm/": "LeadSnap Pro vs folk CRM pricing",
    "/tabvault-vs-workona/": "TabVault Pro vs Workona",
    "/tabvault-vs-session-buddy/": "TabVault Pro vs Session Buddy",
    "/quicksave-vs-paste-clipboard/": "QuickSave Pro vs Paste clipboard",
    "/leadsnap-csv-export-and-webhook-reference/": "LeadSnap CSV export and webhook reference",
    "/tabvault-json-backup-reference/": "TabVault JSON backup reference",
    "/focusguard-pomodoro-schedule-guide/": "FocusGuard Pomodoro schedule guide",
    "/quicksave-snippets-shortcuts-reference/": "QuickSave snippets and shortcuts reference",
    "/lifetime-vs-subscription-break-even/": "Lifetime vs subscription break-even calculator",
    "/chrome-extension-pricing-benchmarks/": "Chrome extension pricing benchmarks dataset",
    "/free-vs-pro-limits-four-extensions/": "Free vs Pro limits for all four extensions",
    "/gumroad-vat-receipt-activation-guide/": "Gumroad VAT receipt and activation guide",
}
ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.I | re.S)
ATTR_RE = re.compile(r"""([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
TAG_RE = re.compile(r"<[^>]+>")
LOC_RE = re.compile(r"<loc>\s*([^<]+?)\s*</loc>")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def anchor_links(raw: str) -> list[tuple[dict[str, str], str]]:
    links: list[tuple[dict[str, str], str]] = []
    for tag, body in ANCHOR_RE.findall(raw):
        attrs = {name.lower(): (double or single) for name, double, single in ATTR_RE.findall(tag)}
        links.append((attrs, norm(TAG_RE.sub(" ", body))))
    return links


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.ids: set[str] = set()
        self.title = ""
        self.h1: list[str] = []
        self.jsonld: list[str] = []
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.stylesheets: list[str] = []
        self.images: list[dict[str, str]] = []
        self.links: list[str] = []
        self.metas: dict[str, str] = {}
        self.anchors: list[dict[str, str]] = []
        self.buttons: list[dict[str, str]] = []
        self._text: list[str] = []
        self._capture: str | None = None
        self._capture_tag: dict[str, str] = {}
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: (value or "") for key, value in attrs}
        self.tags.append((tag, values))
        if values.get("id"):
            self.ids.add(values["id"])
        if tag == "meta":
            name = (values.get("name") or values.get("property") or "").lower()
            if name:
                self.metas[name] = values.get("content", "")
        if tag == "link":
            rel = values.get("rel", "").lower()
            if rel == "stylesheet":
                self.stylesheets.append(values.get("href", ""))
            if values.get("href"):
                self.links.append(values["href"])
        if tag == "img":
            self.images.append(values)
        if tag == "a" and values.get("href"):
            self.anchors.append(values)
        if tag == "button":
            self.buttons.append(values)
        if tag == "script":
            self._capture = "script"
            self._capture_tag = values
            self._buffer = []
        elif tag == "style":
            self._capture = "style"
            self._buffer = []
        elif tag == "title":
            self._capture = "title"
            self._buffer = []
        elif tag == "h1":
            self._capture = "h1"
            self._buffer = []
        elif tag in (
            "p", "div", "section", "li", "td", "th", "tr", "h2", "h3", "h4", "br", "article",
            "header", "footer", "summary", "details", "span", "a", "button", "pre", "code",
        ):
            self._text.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in ("script", "style", "title", "h1"):
            self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self._capture == "script":
            self._buffer.append(data)
            return
        if self._capture in ("title", "h1", "style"):
            self._buffer.append(data)
            if self._capture == "style":
                self._text.append(" ")
            return
        if self._capture is not None:
            self._buffer.append(data)
        self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._capture == "script" and tag == "script":
            body = "".join(self._buffer).strip()
            self.scripts.append((self._capture_tag, body))
            if self._capture_tag.get("type", "").lower() == "application/ld+json":
                self.jsonld.append(body)
            self._capture = None
            self._capture_tag = {}
            self._buffer = []
        elif self._capture == "style" and tag == "style":
            self._capture = None
            self._buffer = []
        elif self._capture == "title" and tag == "title":
            self.title = norm("".join(self._buffer))
            self._capture = None
            self._buffer = []
        elif self._capture == "h1" and tag == "h1":
            self.h1.append(norm("".join(self._buffer)))
            self._capture = None
            self._buffer = []

    @property
    def text(self) -> str:
        return norm(" ".join(self._text))

    def text_of_id(self, start_id: str) -> str:
        """Rough visible text slice from an element id until the next section id or footer."""
        start = self._text.index(" ") if False else None
        # Re-scan raw markup from the id to keep this parser small and deterministic.
        return ""


def forbidden_claims(text: str, label: str = "") -> list[str]:
    out: list[str] = []
    for name, pattern in FORBIDDEN_CLAIMS:
        for match in pattern.finditer(text):
            left = text[max(0, match.start() - 80):match.start()]
            if NEGATION.search(left):
                continue
            out.append(f"{label}: forbidden claim ({name}): {text[max(0, match.start() - 30):match.end() + 30]!r}")
    return out


def verify_data() -> list[str]:
    problems: list[str] = []
    if [ext["slug"] for ext in PRODUCT["extensions"]] != list(EXPECTED_SLUGS):
        problems.append("extensions must be leadsnap, quicksave, focusguard, tabvault in order")
    for ext in PRODUCT["extensions"]:
        if ext["price_cents"] != EXPECTED_PRICES[ext["slug"]]:
            problems.append(f"{ext['slug']}: price cents changed to {ext['price_cents']}")
        if not ext["gumroad_url"].startswith("https://benthepythondev.gumroad.com/l/"):
            problems.append(f"{ext['slug']}: gumroad url must be an https Gumroad product URL")
        if not ext["cws_url"].startswith("https://chromewebstore.google.com/detail/"):
            problems.append(f"{ext['slug']}: cws url must be the Chrome Web Store detail URL")
        if len(ext["pro_features"]) < 4:
            problems.append(f"{ext['slug']}: expected at least 4 Pro features")
        if not ext["free_summary"]:
            problems.append(f"{ext['slug']}: missing free tier summary")
        if not ext["ui_sample"]["rows"]:
            problems.append(f"{ext['slug']}: missing sample rows")
    if PRODUCT["canonical_url"] != "https://extension-licenses.listingrail.com/":
        problems.append("canonical_url changed")
    if PRODUCT["tracking"]["gtm_id"] != "GTM-PQG7BMFT":
        problems.append("GTM id must be GTM-PQG7BMFT")
    if PRODUCT["capture"]["business"] != "chrome-extension-licenses":
        problems.append("capture business must be chrome-extension-licenses")
    if not PRODUCT["capture"]["script_url"].endswith("/api/public/capture/widget.js"):
        problems.append("capture script URL must be the universal capture widget")
    if PRODUCT["pricing_notes"]["all_four_cents"] != sum(EXPECTED_PRICES.values()):
        problems.append("all-four total does not match the four prices")
    if len(PRODUCT["faq"]) < 10:
        problems.append("FAQ needs at least 10 buyer questions")
    for item in PRODUCT["faq"]:
        if not item["q"].endswith("?"):
            problems.append(f"FAQ question must end with ?: {item['q']}")
        if not 45 <= len(item["a"]) <= 480:
            problems.append(f"FAQ answer length out of range: {item['q']} ({len(item['a'])})")
    # live snapshot must match the catalog
    snap_by_slug = {row["slug"]: row for row in SNAPSHOT["gumroad_products"]}
    if set(snap_by_slug) != set(EXPECTED_SLUGS):
        problems.append("live snapshot does not cover the four extensions")
    for ext in PRODUCT["extensions"]:
        live = snap_by_slug.get(ext["slug"])
        if not live:
            continue
        if live["price_cents"] != ext["price_cents"] or live["price_usd"] != ext["price_usd"]:
            problems.append(f"{ext['slug']}: live price differs from catalog")
        if live["url"] != ext["gumroad_url"]:
            problems.append(f"{ext['slug']}: live Gumroad URL differs from catalog")
        if not live["published"] or live["page_status"] != 200:
            problems.append(f"{ext['slug']}: live product is not published HTTP 200")
        if live["gumroad_product_id"] != ext["gumroad_product_id"]:
            problems.append(f"{ext['slug']}: live product id differs from catalog")
    # schema
    graph = {node["@type"]: node for node in SCHEMA["@graph"]}
    if SCHEMA["@context"] != "https://schema.org":
        problems.append("schema context must be schema.org")
    for required in ("Organization", "WebSite", "ItemList", "FAQPage"):
        if required not in graph:
            problems.append(f"schema missing {required}")
    items = graph.get("ItemList", {}).get("itemListElement", [])
    if len(items) != 4:
        problems.append("schema ItemList must list 4 extensions")
    for item, ext in zip(items, PRODUCT["extensions"]):
        app = item.get("item", {})
        if app.get("name") != ext["product_name"]:
            problems.append(f"schema name mismatch for {ext['slug']}")
        offer = app.get("offers", {})
        if offer.get("price") != ext["price_usd"].lstrip("$") or offer.get("url") != ext["gumroad_url"]:
            problems.append(f"schema offer mismatch for {ext['slug']}")
    schema_faq = [
        (item["name"], item["acceptedAnswer"]["text"])
        for item in graph.get("FAQPage", {}).get("mainEntity", [])
    ]
    if schema_faq != [(item["q"], item["a"]) for item in PRODUCT["faq"]]:
        problems.append("schema FAQ does not match product FAQ")
    # crawler files
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
    key_path = ROOT / "3d99dd2f2edc2292aca87ca317612359.txt"
    if key_path.is_file() and key_path.read_bytes() != b"3d99dd2f2edc2292aca87ca317612359":
        problems.append("IndexNow key file must contain exactly 3d99dd2f2edc2292aca87ca317612359 without a newline")
    for agent in ("Googlebot", "Bingbot", "OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Applebot"):
        if f"User-agent: {agent}\nAllow: /" not in robots:
            problems.append(f"robots missing {agent} allow rule")
    if f"Sitemap: {PRODUCT['canonical_url']}sitemap.xml" not in robots:
        problems.append("robots missing sitemap line")
    if f"<loc>{PRODUCT['canonical_url']}</loc>" not in sitemap:
        problems.append("sitemap missing canonical URL")
    for ext in PRODUCT["extensions"]:
        for token in (ext["product_name"], ext["price_usd"], ext["cws_url"], ext["gumroad_url"]):
            if token not in llms:
                problems.append(f"llms.txt missing {token}")
    if PRODUCT["support_email"] not in llms:
        problems.append("llms.txt missing support email")
    for name, body in (("product.json", json.dumps(PRODUCT, ensure_ascii=False)), ("llms.txt", llms), ("robots.txt", robots), ("sitemap.xml", sitemap)):
        if "\u2014" in body or "\u2013" in body:
            problems.append(f"{name}: contains an em or en dash")
        problems += forbidden_claims(body, name)
    for rel in REQUIRED_DATA_FILES:
        if not (ROOT / rel).is_file():
            problems.append(f"missing required file: {rel}")
    return problems


def verify() -> list[str]:
    problems = verify_data()
    index = ROOT / "index.html"
    if not index.is_file():
        return problems + ["index.html is missing (visual UI handoff pending)"]
    raw = index.read_text(encoding="utf-8")
    page = Page()
    page.feed(raw)
    if page.title != PRODUCT["title"]:
        problems.append(f"title mismatch: {page.title!r}")
    if page.metas.get("description") != PRODUCT["meta_description"]:
        problems.append("meta description mismatch")
    if page.metas.get("og:image") != PRODUCT["canonical_url"] + "og.png":
        problems.append("og:image mismatch")
    if page.metas.get("twitter:card") != "summary_large_image":
        problems.append("twitter:card must be summary_large_image")
    if not page.metas.get("theme-color"):
        problems.append("missing theme-color meta")
    if [h for h in page.h1] != [PRODUCT["h1"]]:
        problems.append(f"h1 must be exactly the product h1: {page.h1!r}")
    canonical = [l for l in page.links if l == PRODUCT["canonical_url"]]
    if not canonical:
        problems.append("missing canonical link")
    if raw.count("application/ld+json") != 1 or len(page.jsonld) != 1:
        problems.append("index.html must contain exactly one JSON-LD block")
    else:
        try:
            if json.loads(page.jsonld[0]) != SCHEMA:
                problems.append("inline JSON-LD does not equal data/schema.json")
        except ValueError as exc:
            problems.append(f"inline JSON-LD is invalid JSON: {exc}")
    if "window.dataLayer = window.dataLayer || []" not in raw:
        problems.append("missing dataLayer init")
    if "https://www.googletagmanager.com/gtm.js?id=GTM-PQG7BMFT" not in raw:
        problems.append("missing GTM-PQG7BMFT loader")
    if PRODUCT["capture"]["script_url"] not in raw:
        problems.append("missing capture widget script URL")
    if 'data-business="chrome-extension-licenses"' not in raw:
        problems.append("missing capture business attribute")
    if 'data-target="#sample-email"' not in raw:
        problems.append("missing capture target host")
    if 'id="sample-email"' not in raw:
        problems.append("missing #sample-email host")
    for section_id in ("intro", "licenses", "pricing", "compare", "guides", "faq", "sample"):
        if section_id not in page.ids:
            problems.append(f"missing section #{section_id}")
    if not page.stylesheets or not any("styles.css" in s for s in page.stylesheets):
        problems.append("missing styles.css link")
    if not any("app.js" in s.get("src", "") for s, _ in page.scripts):
        problems.append("missing app.js script")
    for asset in ("og.png", "favicon.ico", "favicon.svg"):
        if not (ROOT / asset).is_file():
            problems.append(f"missing visual asset: {asset}")
    text = page.text
    for ext in PRODUCT["extensions"]:
        for token in (ext["product_name"], ext["price_usd"], ext["cws_url"], ext["gumroad_url"]):
            if token not in text and token not in raw:
                problems.append(f"rendered page missing {token}")
        for feat in ext["pro_features"]:
            if feat not in text:
                problems.append(f"rendered page missing Pro feature for {ext['slug']}: {feat}")
    for item in PRODUCT["faq"]:
        if item["q"] not in text or item["a"] not in text:
            problems.append(f"rendered FAQ missing: {item['q']}")
    if "2026-12-20" not in text:
        problems.append("rendered page must show the prices read date 2026-12-20")
    for row in PRODUCT["comparison"]["rows"]:
        if row["option"] not in text:
            problems.append(f"comparison row missing: {row['option']}")
    for required_text in (
        "LeadSnap Pro",
        "QuickSave Pro",
        "FocusGuard Pro",
        "TabVault Pro",
        "$29",
        "$24",
        "$111",
        "one-time",
        "Chrome Web Store",
        "Gumroad",
        "VAT",
        "Restore Pro",
        "chrome.storage.local",
        "Prices read 2026-12-20",
        "Sample view",
    ):
        if required_text not in text:
            problems.append(f"rendered page missing buyer text: {required_text}")
    for script, body in page.scripts:
        src = script.get("src", "")
        if src.startswith("https://") or src.startswith("http://"):
            host = urlparse(src).hostname or ""
            if host not in ALLOWED_SCRIPT_HOSTS:
                problems.append(f"unsupported external script host: {host}")
    for anchor in page.anchors:
        href = anchor.get("href", "")
        if href.startswith("http://"):
            problems.append(f"external link must use https: {href}")
        if "market" in anchor.get("class", "").split():
            if not href.startswith("https://benthepythondev.gumroad.com/"):
                problems.append(f"a.market must only point to a live Gumroad product: {href}")
    # Every sitemap page must be reachable from the homepage with unique descriptive anchor text and no nofollow.
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    sitemap_paths = []
    for loc in LOC_RE.findall(sitemap):
        parsed = urlparse(html.unescape(loc))
        if parsed.netloc and parsed.netloc != urlparse(PRODUCT["canonical_url"]).netloc:
            problems.append(f"sitemap URL uses an unexpected host: {loc}")
            continue
        path = parsed.path or "/"
        if path != "/":
            sitemap_paths.append(path)
    home_path = urlparse(PRODUCT["canonical_url"]).path or "/"
    links_by_path: dict[str, list[str]] = {}
    main_links_by_path: dict[str, list[str]] = {}
    main_raw = raw.split("</main>", 1)[0]
    for attrs, text in anchor_links(raw):
        href = html.unescape(attrs.get("href", ""))
        parsed = urlparse(href)
        if parsed.scheme and parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc and parsed.netloc != urlparse(PRODUCT["canonical_url"]).netloc:
            continue
        path = parsed.path or home_path
        if any(token in ("nofollow", "sponsored", "ugc") for token in attrs.get("rel", "").lower().replace(",", " ").split()):
            if path != home_path and (path in sitemap_paths or path in EXPECTED_GUIDE_LINKS):
                problems.append(f"homepage link to sitemap URL must not carry rel nofollow/sponsored/ugc: {path}")
            continue
        links_by_path.setdefault(path, []).append(text)
    for attrs, text in anchor_links(main_raw):
        href = html.unescape(attrs.get("href", ""))
        parsed = urlparse(href)
        if parsed.scheme and parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc and parsed.netloc != urlparse(PRODUCT["canonical_url"]).netloc:
            continue
        if any(token in ("nofollow", "sponsored", "ugc") for token in attrs.get("rel", "").lower().replace(",", " ").split()):
            continue
        main_links_by_path.setdefault(parsed.path or home_path, []).append(text)
    for path, label in EXPECTED_GUIDE_LINKS.items():
        if label not in links_by_path.get(path, []):
            problems.append(f"homepage missing guide link {label!r} -> {path}")
    for path in sitemap_paths:
        if path not in links_by_path:
            problems.append(f"sitemap URL is orphaned from the homepage: {path}")
        elif path not in main_links_by_path:
            problems.append(f"sitemap URL is linked only outside homepage main content: {path}")
    text_to_paths: dict[str, set[str]] = {}
    for path in sitemap_paths:
        for text in set(links_by_path.get(path, [])):
            if text:
                text_to_paths.setdefault(text, set()).add(path)
    for text, paths in text_to_paths.items():
        if len(paths) > 1:
            problems.append(f"anchor text {text!r} is reused across sitemap URLs: {sorted(paths)}")
    for img in page.images:
        if not img.get("alt"):
            problems.append(f"image missing alt: {img.get('src', '')}")
    for name in ("index.html", "styles.css", "app.js"):
        path = ROOT / name
        if path.is_file():
            body = path.read_text(encoding="utf-8")
            if "\u2014" in body or "\u2013" in body:
                problems.append(f"{name}: contains an em or en dash")
            problems += visual_craft_problems(body, name)
            problems += forbidden_claims(body, name)
    return problems


BANNED_VISUAL_PATTERNS = [
    ("gradient fill", re.compile(r"(?:linear|radial|conic)-gradient\s*\(", re.I)),
    ("purple or violet hue", re.compile(r"#(?:6d28d9|7c3aed|8b5cf6|a855f7|c084fc|9333ea|6366f1)\b", re.I)),
    ("warm cream ground", re.compile(r"#(?:f4f1ea|f5f0e8|fbf7ef|f8f3e8)\b", re.I)),
    ("forest green accent", re.compile(r"#(?:1f4d3a|2f5d50|1e4632|2d6a4f)\b", re.I)),
]


def visual_craft_problems(body: str, name: str) -> list[str]:
    problems: list[str] = []
    for label, pattern in BANNED_VISUAL_PATTERNS:
        if pattern.search(body):
            problems.append(f"{name}: anti-slop violation ({label})")
    if name in ("index.html", "styles.css") and re.search(r"https?://fonts\.(?:googleapis|gstatic)\.com", body, re.I):
        problems.append(f"{name}: external Google Fonts request is not allowed")
    if name == "index.html":
        # Canonical URLs must be absolute. Only local resources may load as CSS/fonts.
        page = Page()
        page.feed(body)
        for tag, attrs in page.tags:
            if tag != "link" or not urlparse(attrs.get("href", "")).netloc:
                continue
            if ("stylesheet" in attrs.get("rel", "").lower().split()
                    or attrs.get("as", "").lower() in ("font", "style")):
                problems.append("index.html: external stylesheet or font link is not allowed")
        if re.search(r"<(?:input|select|textarea)[^>]+(?:placeholder-only|aria-label=\"\"|\balt=\"\")", body, re.I):
            problems.append("index.html: empty accessible label")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-only", action="store_true")
    args = parser.parse_args()
    problems = verify_data() if args.data_only else verify()
    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: landing data, structured data and crawler files pass verification" if args.data_only else "OK: landing data, structured data, crawler files and rendered page pass verification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
