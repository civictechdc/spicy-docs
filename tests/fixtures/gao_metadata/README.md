Retained source-native GAO product page for `gao-17-317`, acquired through the supported SpicyDocs Zyte route on 2026-09-27. The ZIP embeds exact HTML and its provider manifest; its SHA-256 is `ab90f837d14af4b7f3bab32bf15bac324ee6081a2f3c4a7e7101b48de137d960`. Acquisition receipt: `/Users/mikewolfd/.codex/artifacts/spicy-regs-t24-gao-candidate-20260927/metadata-acquisition.json`. No credentials are retained. The page explicitly states February 15, 2017; the PDF cover alone states only February 2017.

`annual-report-gao-22-900379.html` is GAO's FY2021 Bid Protest Annual Report product page, the exact HTML Zyte returned through the supported route on 2026-10-03 (110,785 bytes, SHA-256 `8e93601e3e7aae97a9571644be4e48a38f73078923a11207f0cb7978747fb0ed`), retained by the release as failed-acquisition evidence because it states no topic field. Receipt: `corpora/mcp-chaos-2026-10-02/round5/impl-E/gao/` (`capture.py`, `runs.jsonl`, `gao-22-900379.stderr`). Its publication block states `GAO-22-900379` and `Nov 16, 2021` with no label, and its Full Report link is `/assets/./gao-22-900379.pdf`.

## Pages whose block states the number, not the page id (cut)

`number-names-page/` holds six product pages whose publication block states the number GAO's listing states, which
is not the page id in capitals, so the release refused each until acquisition policy 1.3 (2026-10-05). Five are cut
from the capture of every published decision page (`~/Work/corpora/gao-decision-pages-2026-10-03/`: `receipts.jsonl`,
the publisher's bytes at `blobs/sha256/<hex>`) and one from the product pages of 2026-10-04
(`~/Work/corpora/gao-product-pages-2026-10-04/`), both through Zyte because `www.gao.gov` refuses plain clients.
These U.S. government pages are public domain. Each cut keeps four pieces of the captured page byte for byte and in
page order -- its `<link rel="canonical">`, its `<h1>`, its publication block (`block--post-title-info`) and its
full-reports group -- inside a bare `<html><head>`/`<body>` wrapper: everything the admission and
`product_metadata` read on a page that states no topic. The cutter is
`corpora/gao-decision-pages-refused-2026-10-05/cut_fixtures.py`; `check_fixtures.py` there shows each cut reads as
its whole page does.

| Fixture | Page | SHA-256 of the captured page | Captured (receipt) | Page bytes | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- |
| `b-330776-0.html` | <https://www.gao.gov/products/b-330776-0> | `79bec1a8615301bf5897f23bb5757bd33ed150db61bad2ff487ac91977af6590` | 2026-10-03T18:34:22+00:00 | 85962 | 1413 | Drupal's duplicate-path suffix: the block states `B-330776` |
| `2020-02-0.html` | <https://www.gao.gov/products/2020-02-0> | `c70fa4154f92c51ad6c1b2a6bd433b59890be449eff42b377686275e1dadeb27` | 2026-10-03T18:32:29+00:00 | 80415 | 1389 | the suffix on a docket number: the block states `2020-02` |
| `b-401123-b-401123.2.html` | <https://www.gao.gov/products/b-401123-b-401123.2> | `50d931e0f89f8c545748aff29d42eba2c1a359106c64564bf4559d6aa80089cc` | 2026-10-03T18:45:04+00:00 | 107286 | 1367 | `; ` in the number, `-` in the path |
| `b-407114-b-407114.2.html` | <https://www.gao.gov/products/b-407114%2C-b-407114.2> | `aba1f22e21063ca324f157f543a7c26df9cc2eb2443453ab2ba105abe544d1c1` | 2026-10-03T18:42:29+00:00 | 123002 | 1350 | `, ` in the number, `,-` in the path |
| `b-419956.184-et-al.html` | <https://www.gao.gov/products/b-419956.184%2Cb-419956.185%2Cb-419956.186%2Cb-419956.187%2Cb-419956.188%2Cb-419956.189%2Cb-419956.190%2Cb-419956.191%2Cb-419956.192%2Cb-419956.193%2Cb-419956.194%2Cb-419956.195%2Cb-419956.196%2Cb-419956.197%2Cb-419956.198%2Cb-419956.199%2Cb-419956.201%2Cb-419956.202%2Cb-419956.203%2Cet-al> | `16e6a709e13c2597c4062aa8d19e01855813d913261a2efc274af273a969b75c` | 2026-10-03T18:31:49+00:00 | 303527 | 3388 | CIO-SP4: a 252-character number ending `et al`, `et-al` in the path |
| `gao-14-280r-0.html` | <https://www.gao.gov/products/gao-14-280r-0> | `1e6e149e4ba321f5e85a0d2493e79bb72ac551d39185881050a1471be233f94b` | 2026-10-04T20:00:59.639283+00:00 | 89114 | 1371 | the suffix on a report number: the block states `GAO-14-280R` |
