# GAO product pages (cut)

Cut from the product pages the orchestrator captured through Zyte on 2026-10-04
(`~/Work/corpora/gao-product-pages-2026-10-04/`: `probe.py`, `receipts.jsonl`, the publisher's bytes at
`pages/<id>.html`), because `www.gao.gov` refuses plain clients. These U.S. government pages are public domain. Each
cut keeps, byte for byte and in page order, the page's `<link rel="canonical">` and the three parts
`product_details.read_product_details` reads -- each recommendations view section, the full-reports group and the
Topics block -- inside a bare `<html><head>`/`<body>` wrapper; a part the page lacks is absent.
`gao-26-107711.html` is a whole page, unchanged, so the reader meets the navigation, the summary and the footer too.
The cutter is `corpora/gao-product-pages-2026-10-04/cut_fixtures.py`.

| Fixture | Page | SHA-256 of the captured page | Captured (receipt) | Page bytes | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- |
| `gao-26-107711.html` | <https://www.gao.gov/products/gao-26-107711> | `8422e2e384206fdedea4d1714bc72b7bc94022608e1c6a2165aaea20b2331106` | 2026-10-04T19:59:53Z | 100718 | 100718 | the whole page: 6 recommendations, 1 matter in a `visually-hidden` row, 4 files |
| `gao-10-126.html` | <https://www.gao.gov/products/gao-10-126> | `c0fbaa27979bcaa4eb77191724cb4f5a5854e62ce161011643143168743b114a` | 2026-10-04T20:00:28Z | 111492 | 31410 | 2010: unnumbered rows, 3 recommendations to 3 agencies, 5 matters, `Highlights` and `Accessible Text` |
| `ggd-91-26.html` | <https://www.gao.gov/products/ggd-91-26> | `eeb0e6d4a45c236563e6943cc5dcea18b9a8fe20ba254732fdc650b006b992a8` | 2026-10-04T20:01:11Z | 131779 | 56626 | 35 matters, the R package's largest matter count |
| `gao-26-107729.html` | <https://www.gao.gov/products/gao-26-107729> | `7ba81c48ae64f25482f20f670822134bb2248dd625cfa28e7149ce8f02b08c4f` | 2026-10-04T20:01:29Z | 94881 | 11080 | issued 2026-10-01, after the R package's copy: 4 recommendations |
| `gao-27-108012.html` | <https://www.gao.gov/products/gao-27-108012> | `a512e441d41a2265ba1edfabb16d1fb669b5771233204976ee200ed3a36b319c` | 2026-10-04T20:01:34Z | 96617 | 9850 | issued 2026-10-01: 4 matters and no recommendation |
| `gao-16-75sp-0.html` | <https://www.gao.gov/products/gao-16-75sp-0> | `7c8cdb8257176e8cf39893ffa363f1efbafa96f4e0154f111e54523375fedafb` | 2026-10-04T20:00:48Z | 86077 | 2518 | the Accessible PDF's 114 pages beside the Full Report's 92 |
| `gao-20-381.html` | <https://www.gao.gov/products/gao-20-381> | `fbbab678912638cd894adde7827ffdd804b0d5e941072dbdd6ccf861503cf7bc` | 2026-10-04T20:01:17Z | 88101 | 3014 | a page count (65) the R package does not state |
| `rced-96-156.html` | <https://www.gao.gov/products/rced-96-156> | `c72483bd516c03c2fce9d5ed9142f34c1dba3df9473661ccee65d498faf52a55` | 2026-10-04T20:00:53Z | 76935 | 1299 | 1996: no full-reports group, so no page count |
| `b-338665.html` | <https://www.gao.gov/products/b-338665> | `2828ae1122f7282129f220a1068517db9611e729a872ad12d8429a18fe9977ba` | 2026-10-04T20:00:22Z | 86982 | 886 | a major-rule report: no Topics block, one 4-page Full Report |

Offline tests establish behavior for these shapes; they do not establish coverage or continuing live availability.
GAO's own markup changed between the 2026-09-29 sample and this capture only in the node wrapper (`div` to
`article`); every part the reader reads is unchanged.
