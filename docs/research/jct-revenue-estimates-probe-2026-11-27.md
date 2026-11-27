# JCT (`jct.gov`) `JCX-*` revenue-estimate and public-index probe

**2026-11-27.** Read-only, non-bypassing live HTTP probe and external-discovery audit for ticket `ss-902d`. All `jct.gov` requests were sent sequentially with `>=1.8s` spacing, redirect-following disabled (`NoRedirect`), explicit `User-Agent: SpicyDocs-Probe/1.0 (+https://github.com/civictechdc/spicy-docs)`, zero WAF/CAPTCHA evasion, and zero paid proxies.

**Disposition: NO-GO for automated live `jct.gov` ingestion.** Every `jct.gov` discovery and landing route (`/`, `/sitemap.xml/`, `/publications-xml/`, `/publications/`, `/publications/{year}/`, and `/publications/{year}/jcx-*/`) returns HTTP `403` with a Cloudflare Managed Challenge (`Server: cloudflare`, `cf-mitigated: challenge`, `X-DataDome` absent). While direct `/getattachment/<uuid>/<filename>.pdf` paths—including `JCX-35-25` (`x-35-25.pdf`), other recent `JCX-*` score tables, and the annual *Estimates of Federal Tax Expenditures* PDF (`JCX-48-24`, `x-48-24.pdf`)—return HTTP `200` `application/pdf` without challenge, every attachment URL embeds an unguessable Kentico CMS GUID that cannot be derived from a `JCX-*` identifier or obtained from GovInfo, Congress.gov, CBO feeds, or current Common Crawl crawls.

---

## 1. Live `jct.gov` HTTP probe results (2026-11-27)

All 29 live requests ran between `13:10:47Z` and `13:16:38Z` on `2026-11-27` (`-IAD` Cloudflare PoP). `X-DataDome` was `None` (absent) on every response; the blocking layer on `www.jct.gov` is **Cloudflare**, not DataDome (correcting the impression in `laurencehw/fiscal-policy-calculator#74`, which conflated `cbo.gov`'s DataDome `403` with `jct.gov`'s Cloudflare `403`).

| Category | URL | Status | `Content-Type` | Bytes | Magic / Body prefix | `Server` | `X-DataDome` | `cf-mitigated` / Note |
|---|---|---|---|---:|---|---|---|---|
| Robots | `https://www.jct.gov/robots.txt` | `200` | `text/plain; charset=utf-8` | 2,745 | `Content-Signal: search=yes,ai-train=no,use=reference` | `cloudflare` | absent | `Cf-Cache-Status: HIT`; declares `Sitemap: https://www.jct.gov/sitemap.xml/` and disallows `CCBot` / AI crawlers |
| Bare apex | `https://jct.gov/` | `301` | `text/html; charset=utf-8` | 54 | `<a href="https://www.jct.gov` | absent | absent | `Location: https://www.jct.gov` |
| Sitemap (declared) | `https://www.jct.gov/sitemap.xml/` | `403` | `text/html; charset=UTF-8` | 5,491 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Sitemap (no slash) | `https://www.jct.gov/sitemap.xml` | `403` | `text/html; charset=UTF-8` | 5,488 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Homepage | `https://www.jct.gov/` | `403` | `text/html; charset=UTF-8` | 5,455 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Index (all) | `https://www.jct.gov/publications/` | `403` | `text/html; charset=UTF-8` | 5,515 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Index (2025) | `https://www.jct.gov/publications/2025/` | `403` | `text/html; charset=UTF-8` | 5,530 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Index (2026) | `https://www.jct.gov/publications/2026/` | `403` | `text/html; charset=UTF-8` | 5,530 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Index (Tax Exp.) | `https://www.jct.gov/publications/tax-expenditures/` | `403` | `text/html; charset=UTF-8` | 5,566 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| XML feed (HTML link) | `https://www.jct.gov/publications-xml/` | `403` | `text/html; charset=UTF-8` | 5,527 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` (path linked in archived JCT HTML) |
| XML feed (no slash) | `https://www.jct.gov/publications-xml` | `403` | `text/html; charset=UTF-8` | 5,524 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| RSS candidate | `https://www.jct.gov/rss/` | `403` | `text/html; charset=UTF-8` | 5,467 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| RSS candidate | `https://www.jct.gov/rss.xml` | `403` | `text/html; charset=UTF-8` | 5,476 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| RSS candidate | `https://www.jct.gov/publications/rss/` | `403` | `text/html; charset=UTF-8` | 5,527 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Landing (`JCX-35-25`) | `https://www.jct.gov/publications/2025/jcx-35-25/` | `403` | `text/html; charset=UTF-8` | 5,560 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Landing (`JCX-34-25`) | `https://www.jct.gov/publications/2025/jcx-34-25/` | `403` | `text/html; charset=UTF-8` | 5,560 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Landing (`JCX-22-25R`) | `https://www.jct.gov/publications/2025/jcx-22-25r/` | `403` | `text/html; charset=UTF-8` | 5,563 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Landing (`JCX-3-26`) | `https://www.jct.gov/publications/2026/jcx-3-26/` | `403` | `text/html; charset=UTF-8` | 5,557 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Landing (`JCX-48-24`, Tax Exp.) | `https://www.jct.gov/publications/2024/jcx-48-24/` | `403` | `text/html; charset=UTF-8` | 5,560 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Kentico GetFile | `https://www.jct.gov/CMSPages/GetFile.aspx?guid=91d1c71d-866b-4423-84a7-0f1ec352edf8` | `403` | `text/html; charset=UTF-8` | 5,744 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| Legacy startdown | `https://www.jct.gov/publications.html?func=startdown&id=4563` | `403` | `text/html; charset=UTF-8` | 5,647 | `<!DOCTYPE ht` (`Just a moment...`) | `cloudflare` | absent | `cf-mitigated: challenge` |
| PDF (`JCX-35-25`) | `https://www.jct.gov/getattachment/eb21dc77-6439-4fc3-8f5d-fc23a8c377e0/x-35-25.pdf` | `200` | `application/pdf` | 188,471 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged; Senate Title VII revenue estimate |
| PDF (`JCX-22-25R`) | `https://www.jct.gov/getattachment/1bd9dac5-2717-4422-8369-e8d342d57be8/x-22-25R.pdf` | `200` | `application/pdf` | 169,381 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |
| PDF (`JCX-24-25`) | `https://www.jct.gov/getattachment/414916a9-5018-4d0c-8c07-da061b0bce4f/x-24-25.pdf` | `200` | `application/pdf` | 78,629 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |
| PDF (`JCX-23-25`) | `https://www.jct.gov/getattachment/8047933a-d046-4845-98c2-6be26229920f/x-23-25.pdf` | `200` | `application/pdf` | 62,958 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |
| PDF (`JCX-17-25`) | `https://www.jct.gov/getattachment/58278d88-683b-455b-90ee-de646ce55963/x-17-25.pdf` | `200` | `application/pdf` | 268,395 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |
| PDF (`JCX-48-24`, Tax Exp.) | `https://www.jct.gov/getattachment/765709fb-9a4b-430a-8f9e-4d342ec97f7e/x-48-24.pdf` | `200` | `application/pdf` | 586,101 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged; annual *Estimates of Federal Tax Expenditures (FY2024–2028)* |
| PDF (`PL 117-169`) | `https://www.jct.gov/getattachment/8e7c1860-7d77-4582-ba04-8b848d9c9e7f/Energy-Estimates-For-PL-117-169.pdf` | `200` | `application/pdf` | 350,461 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |
| PDF (`JCX-3-21`) | `https://www.jct.gov/getattachment/75066500-47c9-4e66-b7f0-3ea11614eeaf/x-3-21.pdf` | `200` | `application/pdf` | 987,605 | `%PDF-1.6` | `cloudflare` | absent | Unchallenged |

**Key structural asymmetry:** On `www.jct.gov`, Cloudflare exempts `/robots.txt` and `/getattachment/<guid>/<filename>.pdf` (8/8 PDFs returned valid `%PDF-1.6` binaries), while challenging all HTML pages, sitemaps, XML/RSS feeds, `CMSPages/GetFile.aspx`, and legacy `publications.html?func=startdown` URLs with HTTP `403`. Unlike CBO's predictable `/system/files/...` paths, every JCT attachment URL requires a per-attachment Kentico CMS UUID (e.g. `eb21dc77-6439-4fc3-8f5d-fc23a8c377e0`) that only appears inside the blocked landing page HTML or `/publications-xml/` feed.

---

## 2. Discovery-path evaluation

| External / Publisher Route | Coverage of JCT `JCX-*` & Tax Expenditures | Verdict for Live Discovery | Observed Evidence (2026-11-27) |
|---|---|---|---|
| `jct.gov` sitemaps & feeds (`/sitemap.xml/`, `/publications-xml/`, `/rss*`) | Would cover all publications + attachment GUIDs | **Blocked (`403`)** | All probed sitemap/XML/RSS paths return Cloudflare `403` `cf-mitigated: challenge`. Archived `CC-MAIN-2025-26` HTML for `/publications/2024/jcx-48-24/` confirms JCT's own page links to `/publications-xml/` and `/getattachment/<guid>/<file>.pdf`. |
| Common Crawl CDX (`index.commoncrawl.org`) | **Historical only (<= June 2025); blind on late-2025 and 2026+** | **Insufficient for live** | `CC-MAIN-2025-26` (June 2025) was the last crawl with `200 OK` HTML and PDF captures (`16` `200`/`301` rows under `www.jct.gov/publications/2025/*` and `91` `200` `getattachment/*` rows in the 300-row sample, including `jcx-48-24/`). By `CC-MAIN-2025-43` (Oct 2025), CDX records `14` `403` responses out of `19` (`2,418–2,757` B HTML challenges on both `/publications/*` and `/getattachment/*`). `CC-MAIN-2025-38`, `2025-47`, `2025-51`, `2026-17`, `2026-25`, `2026-39`, and `2026-47` contain only `robots.txt` captures (`5–7` rows each), and `robots.txt` explicitly disallows `CCBot`. |
| GovInfo (`CPRT`, `CRPT`, `BILLSTATUS`) | **Biennial Blue Books only (`JCS-*`) in `CPRT`; zero `JCX-*` URLs** | **No `JCX-*` index** | `CPRT` sitemaps (`2023–2026`) and `CPRT` metadata hold only biennial JCS "Blue Books" (`CPRT-117JPRT53965` for 117th; `58326` for 118th; `0` JCT prints in 119th). `BILLSTATUS-119hr1.xml` (1,979,153 B) has `1` prose mention of `"Joint Committee on Taxation"` inside `<cboCostEstimates>` and `0` `jct.gov` URLs or `JCX-*` IDs. `CRPT-119hrpt106-pt2.htm` cites `JCX-10-23` in prose and prints generic `"on the Joint Committee on Taxation website at www.jct.gov."` pointers without attachment links. |
| Congress.gov API (`api.congress.gov/v3`) | **Mirrors GovInfo; zero `JCX-*` publications** | **No `JCX-*` index** | `/committee/joint/jstx00/reports` returns `count: 0`; `/committee/joint/jstx00/bills` returns `count: 0`; `/committee-print/{117,118,119}/nochamber` returns only biennial Blue Books (`53965`, `58326`, none in 119th); `119 H.R. 1` `cboCostEstimates` lists 9 `www.cbo.gov/publication/*` URLs and zero `jct.gov` links. |
| CBO RSS (`cbo.gov/rss/119congress-cost-estimates.xml`) | **CBO estimates only** | **No `JCX-*` index** | `471,767` B feed (`200 OK`) has `1` prose mention of `"Joint Committee on Taxation"`, `0` `jct.gov` URLs, and `0` `JCX-*` identifiers. |
| Wayback Machine CDX (`web.archive.org/cdx`) | **Partial 2025–mid-2026 captures; timeouts/503s on CDX queries** | **Fragile / secondary only** | `www.jct.gov/publications/2025/jcx-35-25/` has `200 OK` captures in Jul–Aug 2025 plus a `403` on `2025-08-06`; a `limit=10` query on `www.jct.gov/publications/2026/*` returned `8` `200 text/html` captures (`jcs-1-26`, `jcx-2-26`, `jcx-3r-26`, `jcx-11-26`, `jcx-14-26`, `jcx-15-26`, `jcx-19-26` from `2026-04-06` to `2026-06-29`), while `sitemap*`, `*rss*`, `jcx-48-24/*`, and `jcx-45-25/*` CDX queries timed out or returned `503`. |

---

## 3. Recommendation and disposition

**Explicit decision: NO-GO for automated live `jct.gov` ingestion.**

Opening a live `jct.gov` ingestion ticket now would fail at discovery: unlike `cbo.gov` (where GovInfo `BILLSTATUS` supplies the complete bill-keyed index and `cbo.gov/rss/` remains open), **no keyless or keyed public API/feed currently indexes `jct.gov` `JCX-*` publications or their `/getattachment/<guid>/` URLs** without passing a Cloudflare `403` challenge.

### Disposition & follow-up options

1. **Mark live `jct.gov` `JCX-*` ingestion as blocked (`Cloudflare 403` on discovery routes; no WAF bypass).** Do not build a scraper against `www.jct.gov/publications/*` or `sitemap.xml/`, and do not enable paid proxies or challenge solvers.
2. **Optional outreach (comparable to CBO outreach):** If live JCT revenue estimates become high priority, request that JCT (or GPO/Library of Congress) either (a) exempt `/sitemap.xml/` and `/publications-xml/` from Cloudflare Managed Challenges (note `robots.txt` already sets `Content-Signal: search=yes`), or (b) deposit `JCX-*` publications into GovInfo `CPRT` / `BILLSTATUS` metadata.
3. **Optional bounded historical / Blue Book lanes (only if separately scoped):**
   - **Pre-July 2025 JCT archive:** Common Crawl `CC-MAIN-2025-26` (and earlier crawls) holds unchallenged `200 OK` HTML landing pages (`www.jct.gov/publications/*`) and `/getattachment/<guid>/*.pdf` WARC records for historical `JCX-*` / `JCS-*` documents published through June 2025.
   - **Biennial Blue Books:** Already published keyless in GovInfo `CPRT` (e.g., `CPRT-117JPRT53965`) and indexed by `api.congress.gov/v3/committee-print/{congress}/nochamber`.
