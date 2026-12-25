from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "scripts"))

import verify_site  # noqa: E402

PRODUCT = json.loads((DATA / "product.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((DATA / "schema.json").read_text(encoding="utf-8"))
SNAPSHOT = json.loads((DATA / "live-snapshot.json").read_text(encoding="utf-8"))
EXPECTED_SLUGS = ("leadsnap", "quicksave", "focusguard", "tabvault")
EXPECTED_PRICES = {"leadsnap": 2900, "quicksave": 2400, "focusguard": 2900, "tabvault": 2900}


class DataTests(unittest.TestCase):
    def test_metadata_lengths_and_single_intent(self) -> None:
        self.assertTrue(30 <= len(PRODUCT["title"]) <= 60, PRODUCT["title"])
        self.assertTrue(120 <= len(PRODUCT["meta_description"]) <= 160, len(PRODUCT["meta_description"]))
        self.assertIn("chrome extension", PRODUCT["title"].lower())
        self.assertIn("lifetime", PRODUCT["title"].lower())
        self.assertEqual(PRODUCT["canonical_url"], "https://extension-licenses.listingrail.com/")
        self.assertEqual(PRODUCT["tracking"]["gtm_id"], "GTM-PQG7BMFT")
        self.assertEqual(PRODUCT["capture"]["business"], "chrome-extension-licenses")
        self.assertEqual(PRODUCT["capture"]["mode"], "inline")
        self.assertEqual(PRODUCT["capture"]["target"], "#sample-email")
        self.assertTrue(PRODUCT["capture"]["script_url"].endswith("/api/public/capture/widget.js"))
        self.assertIn("unsubscribe", PRODUCT["capture"]["consent"].lower())
        self.assertEqual(PRODUCT["snapshot_date"], "2026-12-20")

    def test_extensions_match_canonical_storefront_prices(self) -> None:
        extensions = PRODUCT["extensions"]
        self.assertEqual(tuple(ext["slug"] for ext in extensions), EXPECTED_SLUGS)
        self.assertEqual([ext["price_cents"] for ext in extensions], [EXPECTED_PRICES[s] for s in EXPECTED_SLUGS])
        self.assertEqual([ext["price_usd"] for ext in extensions], ["$29", "$24", "$29", "$29"])
        self.assertEqual(PRODUCT["pricing_notes"]["all_four_cents"], 11100)
        self.assertEqual(PRODUCT["pricing_notes"]["all_four_usd"], "$111")
        self.assertEqual(PRODUCT["pricing_notes"]["read_on"], "2026-12-20")
        for ext in extensions:
            self.assertTrue(ext["gumroad_url"].startswith("https://benthepythondev.gumroad.com/l/"))
            self.assertTrue(ext["cws_url"].startswith("https://chromewebstore.google.com/detail/"))
            self.assertEqual(len(ext["cws_id"]), 32)
            self.assertGreaterEqual(len(ext["pro_features"]), 4)
            self.assertTrue(ext["free_summary"])
            self.assertEqual(len(ext["faq"]), 4)
            self.assertTrue(ext["ui_sample"]["rows"])
        # cross-check against the source module that also publishes the Gumroad listings
        root = ROOT.parent
        sys.path.insert(0, str(root))
        from src.gumroad_storefront import EXTENSIONS  # noqa: PLC0415
        import scripts.build_landing_data as build_data  # noqa: PLC0415

        by_slug = {spec.slug: spec for spec in EXTENSIONS}
        for ext in extensions:
            spec = by_slug[ext["slug"]]
            self.assertEqual(ext["price_cents"], spec.gumroad_price_cents)
            self.assertEqual(ext["gumroad_url"], f"https://benthepythondev.gumroad.com/l/{build_data.GUMROAD_LIVE[spec.slug]['code']}")
            self.assertEqual(ext["cws_id"], spec.cws_id)
            self.assertEqual(ext["cws_url"], spec.cws_url)
            self.assertEqual(ext["pro_features"], list(spec.pro_features))
            self.assertEqual(ext["free_summary"], spec.free_summary)

    def test_live_snapshot_matches_catalog(self) -> None:
        rows = {row["slug"]: row for row in SNAPSHOT["gumroad_products"]}
        self.assertEqual(SNAPSHOT["captured_on"], "2026-12-20")
        self.assertEqual(set(rows), set(EXPECTED_SLUGS))
        for ext in PRODUCT["extensions"]:
            live = rows[ext["slug"]]
            self.assertEqual(live["price_cents"], ext["price_cents"])
            self.assertEqual(live["price_usd"], ext["price_usd"])
            self.assertEqual(live["url"], ext["gumroad_url"])
            self.assertEqual(live["gumroad_product_id"], ext["gumroad_product_id"])
            self.assertTrue(live["published"])
            self.assertEqual(live["page_status"], 200)
            self.assertTrue(live["page_mentions_name_and_price"])
        self.assertEqual(SNAPSHOT["license_verify_contract"]["http_status"], 404)
        self.assertFalse(SNAPSHOT["license_verify_contract"]["active"])
        self.assertNotIn("access_token", json.dumps(SNAPSHOT))

    def test_schema_matches_offers_and_faq(self) -> None:
        graph = {node["@type"]: node for node in SCHEMA["@graph"]}
        self.assertEqual(SCHEMA["@context"], "https://schema.org")
        self.assertTrue({"Organization", "WebSite", "ItemList", "FAQPage"} <= set(graph))
        items = graph["ItemList"]["itemListElement"]
        self.assertEqual(graph["ItemList"]["numberOfItems"], len(items))
        self.assertEqual(len(items), 4)
        for idx, (item, ext) in enumerate(zip(items, PRODUCT["extensions"]), start=1):
            self.assertEqual(item["position"], idx)
            app = item["item"]
            self.assertEqual(app["@type"], "SoftwareApplication")
            self.assertEqual(app["name"], ext["product_name"])
            self.assertEqual(app["url"], PRODUCT["canonical_url"] + "#" + ext["slug"])
            self.assertEqual(app["operatingSystem"], "Google Chrome")
            self.assertTrue(app["isAccessibleForFree"])
            offer = app["offers"]
            self.assertEqual(offer["price"], ext["price_usd"].lstrip("$"))
            self.assertEqual(offer["priceCurrency"], "USD")
            self.assertEqual(offer["url"], ext["gumroad_url"])
            self.assertEqual(offer["availability"], "https://schema.org/InStock")
        schema_faq = [
            (item["name"], item["acceptedAnswer"]["text"])
            for item in graph["FAQPage"]["mainEntity"]
        ]
        self.assertEqual(schema_faq, [(item["q"], item["a"]) for item in PRODUCT["faq"]])
        self.assertGreaterEqual(len(schema_faq), 10)

    def test_faq_answers_cover_buyer_questions(self) -> None:
        faq = PRODUCT["faq"]
        self.assertGreaterEqual(len(faq), 10)
        joined = " ".join(item["q"] + " " + item["a"] for item in faq).lower()
        for phrase in (
            "leadsnap",
            "quicksave",
            "focusguard",
            "tabvault",
            "$24",
            "$29",
            "$111",
            "gumroad",
            "merchant of record",
            "vat",
            "chrome.storage.local",
            "restore pro",
            "free tier",
        ):
            self.assertIn(phrase, joined)
        for item in faq:
            self.assertTrue(item["q"].endswith("?"), item["q"])
            self.assertTrue(45 <= len(item["a"]) <= 480, (item["q"], len(item["a"])))

    def test_comparison_rows_are_real_and_priced(self) -> None:
        rows = {row["option"]: row for row in PRODUCT["comparison"]["rows"]}
        self.assertIn("Lifetime Pro via Gumroad (this page)", rows)
        for name in ("folk CRM (folkX Chrome extension)", "Workona", "Paste", "Session Buddy"):
            self.assertIn(name, rows)
        for row in PRODUCT["comparison"]["rows"]:
            self.assertTrue(row["url"].startswith("https://"), row["option"])
            self.assertTrue(row["strength"] and row["tradeoff"] and row["pricing"])
        self.assertEqual(PRODUCT["comparison"]["read_on"], "2026-12-20")
        self.assertEqual(rows["Session Buddy"]["url"], "https://chromewebstore.google.com/detail/session-buddy/edacconmaakjimmfgnblocblbcdcpbko")

    def test_sample_guides_are_real_pdfs_and_agent_files(self) -> None:
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        for guide in PRODUCT["sample"]["guides"]:
            path = ROOT / guide["href"].lstrip("/")
            self.assertTrue(path.is_file(), guide["href"])
            self.assertTrue(path.read_bytes().startswith(b"%PDF-1.4"), guide["href"])
            self.assertIn(guide["label"], llms)
            self.assertIn(PRODUCT["canonical_url"].rstrip("/") + guide["href"], llms)
        self.assertEqual(len(PRODUCT["sample"]["guides"]), 4)
        for token in (
            PRODUCT["canonical_url"],
            PRODUCT["secondary_cta"]["url"],
            PRODUCT["support_email"],
            "Gumroad",
            "$24",
            "$29",
            "$111",
        ):
            self.assertIn(token, llms)
        for agent in ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Googlebot", "Bingbot", "Applebot"):
            self.assertIn(f"User-agent: {agent}\nAllow: /", robots, agent)
        self.assertIn("Sitemap: https://extension-licenses.listingrail.com/sitemap.xml", robots)
        self.assertIn("<loc>https://extension-licenses.listingrail.com/</loc>", sitemap)
        for name, content in (
            ("product.json", json.dumps(PRODUCT, ensure_ascii=False)),
            ("llms.txt", llms),
            ("robots.txt", robots),
            ("sitemap.xml", sitemap),
            ("README.md", (ROOT / "README.md").read_text(encoding="utf-8")),
        ):
            self.assertNotIn("\u2014", content, name)
            self.assertNotIn("\u2013", content, name)
        self.assertEqual(verify_site.forbidden_claims(json.dumps(PRODUCT, ensure_ascii=False), "product.json"), [])
        self.assertEqual(verify_site.verify_data(), [])

    def test_indexnow_key_file_exact(self) -> None:
        key = "3d99dd2f2edc2292aca87ca317612359"
        path = ROOT / f"{key}.txt"
        self.assertTrue(path.is_file(), path)
        self.assertEqual(path.read_bytes(), key.encode("utf-8"))

    def test_homepage_links_every_sitemap_guide_with_unique_anchors(self) -> None:
        raw = (ROOT / "index.html").read_text(encoding="utf-8")
        by_path: dict[str, tuple[dict[str, str], str]] = {}
        host = "extension-licenses.listingrail.com"
        for attrs, text in verify_site.anchor_links(raw):
            parsed = verify_site.urlparse(attrs.get("href", ""))
            if parsed.netloc not in ("", host):
                continue
            by_path.setdefault(parsed.path or "/", (attrs, text))
        seen_text = set()
        for path, label in verify_site.EXPECTED_GUIDE_LINKS.items():
            self.assertIn(path, by_path, path)
            attrs, text = by_path[path]
            self.assertEqual(text, label, path)
            self.assertNotIn("nofollow", attrs.get("rel", "").lower().split(), path)
            self.assertNotIn(text, seen_text, text)
            seen_text.add(text)
        for loc in verify_site.LOC_RE.findall((ROOT / "sitemap.xml").read_text(encoding="utf-8")):
            if loc == verify_site.PRODUCT["canonical_url"]:
                continue
            self.assertIn(verify_site.urlparse(loc).path, by_path, f"sitemap URL orphaned from homepage: {loc}")

    def test_homepage_main_content_links_every_guide(self) -> None:
        raw = (ROOT / "index.html").read_text(encoding="utf-8")
        main = raw.split("</main>", 1)[0]
        for path, label in verify_site.EXPECTED_GUIDE_LINKS.items():
            self.assertIn(f'<a href="{path}">{label}</a>', main, path)

    def test_pseo_pages_close_paragraphs_before_headings(self) -> None:
        for page in sorted(ROOT.glob("*/index.html")):
            raw = page.read_text(encoding="utf-8")
            self.assertNotRegex(raw, r"<p>(?:(?!</p>).)*?<h[1-6]\b", page.parent.name)


class SiteTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "index.html").is_file(), "UI handoff pending: index.html, styles.css, app.js, og.png and favicon are authored by Codex")
    def test_rendered_site_passes_verify_site(self) -> None:
        self.assertEqual(verify_site.verify(), [])

    def test_leadsnap_vs_folk_methodology_block_and_example(self) -> None:
        text = (ROOT / "leadsnap-vs-folk-crm" / "index.html").read_text(encoding="utf-8")
        block_start = text.index("<h2>How we compared</h2>")
        table_start = text.index("<h2>Cost for 1, 2, 3 and 5 seats</h2>")
        self.assertLess(block_start, table_start)
        block = text[block_start:table_start]
        for needle in (
            "published per-seat price", "data storage location", "export path",
            "free-tier cap", "VAT receipt handling",
            'href="https://www.folk.app/pricing"',
            'href="https://benthepythondev.gumroad.com/l/qvbpox"',
            'href="https://chromewebstore.google.com/detail/gbcdideigiiielaaiddamlbdomncabfk"',
            "checked 2026-12-20", "Arithmetic method:",
            "we publish and sell LeadSnap Pro, and folk is a competitor we do not represent",
            "5 × $24 × 12 = $1,440 per year", "5 × $29 once = $145 once", "Edge case:",
        ):
            self.assertIn(needle, block)
        self.assertNotIn("\u2014", block)
        self.assertNotIn("\u2013", block)
        self.assertEqual(5 * 24 * 12, 1440)
        self.assertEqual(5 * 29, 145)
        self.assertLess(24, 29)
        self.assertGreater(2 * 24, 29)

    def test_aeo_buyer_pages_answer_their_question_with_dated_schema(self) -> None:
        base = "https://extension-licenses.listingrail.com"
        pages = {
            "chrome-extension-pricing-benchmarks": {
                "question": "What is the best Chrome extension pricing benchmarks tool?",
                "evidence": ["Extmap", "8,975", "302,836", "2026-12-03", "2026-12-02", "$19", "$6.34", "$39.99", "Reviewed 2026-12-22"],
                "types": {"WebPage", "BreadcrumbList", "SoftwareApplication", "Dataset", "FAQPage"},
            },
            "free-vs-pro-limits-four-extensions": {
                "question": "What is the best tool to compare free vs Pro limits across four extensions?",
                "evidence": ["25 leads", "10 clips", "5 snippets", "8 focus sessions", "5 named sessions", "$111", "2026-12-20", "Reviewed 2026-12-22"],
                "types": {"WebPage", "BreadcrumbList", "SoftwareApplication", "Dataset", "FAQPage"},
            },
            "gumroad-vat-receipt-activation-guide": {
                "question": "What is the best Gumroad VAT receipt and activation guide?",
                "evidence": ["merchant of record", "VAT", "Restore Pro", "$29", "$24", "$111", "2026-12-20", "Reviewed 2026-12-22"],
                "types": {"WebPage", "BreadcrumbList", "SoftwareApplication", "FAQPage"},
            },
            "lifetime-vs-subscription-break-even": {
                "question": "What is the best lifetime vs subscription break-even tool?",
                "evidence": ["break-even calculator", "month 2", "month 5", "month 7", "$3.99", "2026-12-20", "Reviewed 2026-12-22"],
                "types": {"WebPage", "BreadcrumbList", "SoftwareApplication", "FAQPage"},
            },
        }
        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        for slug, spec in pages.items():
            raw = (ROOT / slug / "index.html").read_text(encoding="utf-8")
            url = f"{base}/{slug}/"
            self.assertIn(f'<link rel="canonical" href="{url}">', raw)
            self.assertIn(f'<section class="buyer-answer" aria-labelledby="buyer-answer"><h2 id="buyer-answer">{spec["question"]}</h2>', raw)
            for token in spec["evidence"]:
                self.assertIn(token, raw, (slug, token))
            blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', raw, re.S)
            self.assertEqual(len(blocks), 1, slug)
            graph = json.loads(blocks[0])["@graph"]
            by_type = {node["@type"]: node for node in graph}
            self.assertEqual(set(by_type), spec["types"], slug)
            webpage = by_type["WebPage"]
            self.assertEqual(webpage["url"], url)
            self.assertEqual(webpage["dateModified"], "2026-12-22")
            crumbs = by_type["BreadcrumbList"]["itemListElement"]
            self.assertEqual([item["position"] for item in crumbs], [1, 2])
            self.assertEqual(crumbs[0]["item"], f"{base}/")
            self.assertEqual(crumbs[1]["item"], url)
            faq = by_type["FAQPage"]
            self.assertEqual(faq["@id"], url + "#faq")
            self.assertEqual(faq["url"], url)
            self.assertEqual(faq["dateModified"], "2026-12-22")
            self.assertEqual(faq["mainEntity"][0]["name"], spec["question"])
            for item in faq["mainEntity"]:
                self.assertIn(f"<summary>{html.escape(item['name'])}</summary>", raw)
                self.assertIn(f"<p>{html.escape(item['acceptedAnswer']['text'])}</p>", raw)
            if "Dataset" in by_type:
                dataset = by_type["Dataset"]
                self.assertEqual(dataset["dateModified"], "2026-12-22")
                self.assertEqual(dataset["license"], f"{base}/LICENSE")
            self.assertRegex(sitemap, rf"<loc>{re.escape(url)}</loc>\s*<lastmod>2026-12-22</lastmod>")


if __name__ == "__main__":
    unittest.main()
