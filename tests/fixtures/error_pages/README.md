# Real error, wall and interstitial pages

One real page per family the shared classifier
(`src/spicy_docs/reading/error_pages.py`) names, so its tests read publisher
bytes rather than strings written to match. These U.S. government responses
and the edge providers' block pages in front of them are public. Several carry
a per-request reference, so a digest pins this capture only and no test may
assert it. DataDome's family uses `../cbo/cbo-datadome-challenge.html`.

| Fixture | Request | Status | Bytes | SHA-256 | Provenance and transformation |
| --- | --- | --- | --- | --- | --- |
| `akamai-fcc-ecfs-document-403.html` | `https://www.fcc.gov/ecfs/document/26110074740/1` | 403 | 404 | `1da37af04b5e650d0154231c67a5a8f313175421ba95c844de4ed917240f65a5` | Unchanged copy of receipt `supply-2026-09-02/receipts/publisher-questions-2026-09-24/q1-fcc-ecfs-document-host/03-browser-agent-accept-headers.body`. Its URLs are entity-escaped, so only the permission sentence and the title mark it. |
| `cloudflare-cftc-portal-403.html` | `https://comments.cftc.gov/PublicComments/ReleasesWithComments.aspx`, `User-Agent: SpicyDocs walled-fetch/1.0`, 2026-11-09T01:08Z | 403 | 5,181 | `99cf232587157747630df8003f2d08d482345e690254e3262c58815548ba1487` | The hidden `cf-footer-ip` value (the requesting client's address) replaced with the documentation address `192.0.2.1`; otherwise unchanged. The original was 5,183 bytes, SHA-256 `544ce3f75b04f540f28914a0c6c9979d5da9c6a85d4ea2b9844be28e21ea7c04`, and was not retained. |
| `cloudfront-regulations-gov-403.html` | regulations.gov attachment host, rejected client | 403 | 919 | `b1f9de41e4803a5df3cf5ac992c78f416bf763c2a21dd1e1731bc729b0c1c411` | Unchanged copy of receipt `publisher-questions-2026-09-14/q2-regulations-gov-403/01-rejected-client.body`. |
| `s3-regulations-gov-access-denied-403.xml` | regulations.gov attachment host, key the bucket refuses | 403 | 111 | `a824bc7739e226e1b40ea0f8c4e4f4c6f796fc3b4abfa6e9abe3bd119a30d938` | Unchanged copy of `.../q2-regulations-gov-403/02-absent-object.body`; stable digest across captures. Its `<Message>Access Denied</Message>` also carries Akamai's refusal words. |
| `govinfo-error-page-200.html` | `https://www.govinfo.gov/content/pkg/BILLS-119hr9999999ih/xml/BILLS-119hr9999999ih.xml` (no such bill), followed redirect, 2026-11-09T01:08Z | 302 then 200 at `https://www.govinfo.gov/error` | 44,172 | `ab214ce9f7a706cc4ee93703502f950222090c2547e47fafd75a299545919743` | Complete, unchanged "Page Not Found \| GovInfo" body; the documented 2026-09 measurement was 44,165 bytes. |
| `cloudflare-challenge-cftc-pdf.html` | `https://comments.cftc.gov/Handlers/PdfHandler.ashx?id=10`, direct rung, 2026-09-24 | a refusal (the receipt names the refusal-only marker `Just a moment`; the status was not recorded) | 5,790 | `ee42566096cdfe04ab5b79227c713acd457364349c9a3c88b7b28ff0cf5fa6f3` | Unchanged copy of the body retained by receipt `scraper-review-live-2026-09-24T225923Z/cftc-cap/` (`events.jsonl` names it). Cloudflare's JavaScript challenge, titled `Just a moment...`. No retained receipt holds a proxy (Zyte or Firecrawl) HTTP-200 interstitial, so the tests also read this page as a 200 to stand in for one. |
