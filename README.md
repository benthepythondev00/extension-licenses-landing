# Chrome Extension Lifetime Licenses landing page

Static landing page for the four Chrome extensions made by benthepythondev:
LeadSnap Pro ($29), QuickSave Pro ($24), FocusGuard Pro ($29) and TabVault Pro ($29).
Each lifetime license is sold through Gumroad as merchant of record, while direct
Stripe checkout remains the primary checkout inside each extension.

## Files

- `data/product.json`: single source for the landing copy, extension catalog, prices, FAQ, comparison rows, capture config and tracking config.
- `data/schema.json`: JSON-LD graph (Organization, WebSite, ItemList of four SoftwareApplication offers, FAQPage).
- `data/live-snapshot.json`: live Gumroad product fields, Chrome Web Store links and the license verify contract read on 2026-12-20.
- `samples/*.pdf`: the four Activation and Quick-Start Guide PDFs offered as free samples and included with each license.
- `robots.txt`, `sitemap.xml`, `llms.txt`: crawler and answer-engine files.
- `3d99dd2f2edc2292aca87ca317612359.txt`: IndexNow key file served at the site root with the exact key as its body.
- `scripts/verify_site.py`: offline data, schema and rendered page validator.
- `scripts/verify_live.py`: live Gumroad and Chrome Web Store verifier.
- `scripts/verify_indexnow.py`: local and live IndexNow key file, robots.txt sitemap line and sitemap canonical verifier.
- `scripts/build_landing_data.py` in the repo root regenerates the data and crawler files from `src/gumroad_storefront.py`.

## Checks

```bash
python3 scripts/verify_site.py --data-only
python3 scripts/verify_indexnow.py --dry-run
python3 -m unittest discover -s tests -v
python3 scripts/verify_live.py
```

The rendered check (`python3 scripts/verify_site.py`) runs once `index.html`,
`styles.css`, `app.js`, `og.png`, `favicon.ico` and `favicon.svg` are present.
