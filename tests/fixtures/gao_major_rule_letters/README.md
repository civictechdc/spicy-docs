# GAO major-rule letters (cut)

Cut from the product pages of GAO's major-rule reports captured through Zyte on 2026-10-04
(`~/Work/corpora/fork-execution-2026-09-21/gao-cra-major-rules/letters-2026-10-04/`: `receipts.jsonl`, the
publisher's bytes at `blobs/sha256/<hex>`), because `www.gao.gov` refuses plain clients. These U.S. government
pages are public domain. Each `.html` fixture keeps two pieces of the captured page byte for byte -- its
`<link rel="canonical">` and its View Decision block (the `<div>` whose class names `js-endpoint-view-decision`, to
its matching `</div>`) -- inside a bare `<html><head>`/`<body>` wrapper. A page without the block keeps its
canonical link alone. `b-338665-whole.html` is a whole page, unchanged. The cutter is the corpus's `cut_fixtures.py`.

`b-336972.pdf` is the publisher's PDF unchanged: the Full Report link of the page `b-336972.html` cuts
(`/assets/880/874605.pdf`), fetched keyless from `https://files.gao.gov/assets/880/874605.pdf` on
2026-10-04T21:07:45Z (`route-probe/requests.jsonl`), 150088 bytes, SHA-256
`e3057a475dc1d802a027f4b701cef0a8fdeaa1a338740833d23b5945282a366c`.

| Fixture | Page | SHA-256 of the captured page | Captured (receipt) | Page bytes | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- |
| `ogc-99-12.html` | <https://www.gao.gov/products/ogc-99-12> | `bcbd36a4c565b5c42eebf0a7ded4ee6df7c9ebfe7d47500187a90c83c302e1dd` | 2026-10-04T21:06:35+00:00 | 91453 | 10949 | 1998: three agencies, their RINs in one list, the publication sentence in the next paragraph |
| `gao-01-300r.html` | <https://www.gao.gov/products/gao-01-300r> | `14ae937270e1ca56077d646c91cfb285df9a322c54b4b1ba5d96c6399999fb2a` | 2026-10-04T21:06:38+00:00 | 87325 | 7331 | an FCC docket where the RIN would be (`not-stated`); `entitled:` |
| `gao-02-578r.html` | <https://www.gao.gov/products/gao-02-578r> | `2bb380727a940c584195144809ec75959d4b53fb12ea9bd43c134cbd715aaffd` | 2026-10-04T21:23:57+00:00 | 86855 | 6777 | the opening broken by one `<br>` (`this is our report on<br>a major rule`) |
| `gao-03-359r.html` | <https://www.gao.gov/products/gao-03-359r> | `f3135440ef3c67ba34f3b240097aaa0e421f986b5dfd75be29e4f622447bed18` | 2026-10-04T21:06:39+00:00 | 89158 | 8502 | the 2001-2011 template's paragraph anchors; the citation after a raw line break |
| `gao-04-193r.html` | <https://www.gao.gov/products/gao-04-193r> | `9066dc98d5424919e52ecc7e8a58fd57c9beb188bf5cc01e8655eb3035d8e956` | 2026-10-04T21:28:51+00:00 | 88661 | 8057 | `2003.68 Fed. Reg. 58894`, no space after the full stop |
| `gao-05-314r.html` | <https://www.gao.gov/products/gao-05-314r> | `e88cf0fc5d9ad229a8ec49db65eaee9e65323b6aa8c32307bb270235d46fd60b` | 2026-10-04T21:06:44+00:00 | 88777 | 8406 | `70Fed. Reg. 4194`, no space before Fed. |
| `gao-07-810r.html` | <https://www.gao.gov/products/gao-07-810r> | `3b705a4fb474c3a57c691e70d0b27b90890da1df9180a392d346f1ba2dbe18a8` | 2026-10-04T21:24:02+00:00 | 94089 | 13976 | the publication sentence after the description: `no-publication-statement` |
| `b-329681.html` | <https://www.gao.gov/products/b-329681> | `5736bf2dc4af9444c706d60ae9e3fc439ca9a30e22aeba3b4ef41cb297a97a2a` | 2026-10-04T21:28:59+00:00 | 89548 | 8441 | `our amended report[1] on`, a footnote mark |
| `b-333023.html` | <https://www.gao.gov/products/b-333023> | `19cf70da681ca31251ed5f798c60f3e989c9932068b841992861e75a6626aac3` | 2026-10-04T21:07:08+00:00 | 91143 | 9312 | RINs typed with en dashes; a footnote mark after them |
| `b-334189.html` | <https://www.gao.gov/products/b-334189> | `7080eaeeac9e02d61baa7a16113ae2df43b87748ba6c294d0a0320dd2dcbbc15` | 2026-10-04T21:24:19+00:00 | 89255 | 8010 | a RIN typed with U+2011, a non-breaking hyphen |
| `b-336427.html` | <https://www.gao.gov/products/b-336427> | `d68c92e4befe54f152882ba66d4195db2bbb3b82d4214da06589e1ff33454d94` | 2026-10-04T21:24:21+00:00 | 91026 | 9523 | the title broken by one `<br>`, its RIN on the next line |
| `b-338364.html` | <https://www.gao.gov/products/b-338364> | `893fed5b48f182a14e3ed2e7f329029bf49673990b089b16cf935f8b40a061ff` | 2026-10-04T21:07:16+00:00 | 89540 | 8120 | three agencies `(collectively, the Agencies)`; a no-break space inside the citation |
| `b-336972.html` | <https://www.gao.gov/products/b-336972> | `c9091e919f127dff81843fc5fcca8bd1852550b897707a8a2e7d14215bf84f8e` | 2026-10-04T21:07:14+00:00 | 80463 | 109 | no View Decision block: the letter is only in the PDF |
| `b-338665.html` | <https://www.gao.gov/products/b-338665> | `2828ae1122f7282129f220a1068517db9611e729a872ad12d8429a18fe9977ba` | 2026-10-04T21:07:17+00:00 | 86982 | 6659 | the cut of the whole page below |
| `b-335090.html` | <https://www.gao.gov/products/b-335090> | `320b6a32510440e8200bb220585bed794e410895389dfb8c86b583ab52cb9a49` | 2026-10-04T21:24:20+00:00 | 89219 | 8908 | `titled,` where most letters say `entitled` |
| `b-330560.html` | <https://www.gao.gov/products/b-330560> | `4ff3b6cdca7832984b40e23f409db1ead99b3671c7c2884e1a83769b5f173141` | 2026-10-04T21:33:50+00:00 | 90102 | 9367 | the page prints another report's letter (B-330546's): refused |
| `gao-09-211r.html` | <https://www.gao.gov/products/gao-09-211r> | `538f01843414f9313bc112ea2b4c6e99dcd0758f162cdfcec02dac10438bda24` | 2026-10-04T21:36:31+00:00 | 97194 | 14184 | the citation alone in the paragraph after the publication sentence |
| `b-338079.html` | <https://www.gao.gov/products/b-338079> | `62f49812ef9258cf58e0456add6f9e37e5d9521a0a6c34eb8fc461fcf48b9922` | 2026-10-04T21:30:56+00:00 | 88349 | 7469 | a zero-width joiner inside `91 Fed. Reg. 1043` |
| `gao-14-201r.html` | <https://www.gao.gov/products/gao-14-201r> | `34bbba3a13c0398c7818155823dad5bf4db9de145d32ad3b2921c35fe4f65652` | 2026-10-04T21:35:10+00:00 | 92233 | 11055 | `FederalRegister`, the space lost in GAO's markup |
| `gao-10-408r.html` | <https://www.gao.gov/products/gao-10-408r> | `fc32ef022b0840e82bfc548099d58248e6478cb003c42f38bb75e99aee2d523a` | 2026-10-04T21:36:11+00:00 | 90545 | 10164 | the RIN inside a docket's parenthesis (`Docket No. R-1316 and RIN: 3804-AA94`) |
| `gao-11-246r.html` | <https://www.gao.gov/products/gao-11-246r> | `495f045477f38791162bd6269fba29e3eb9f7eaa17f5b0c56b08d0d80f02ccf3` | 2026-10-04T21:35:53+00:00 | 97035 | 14463 | `RINS:` in capitals |
| `b-336186.html` | <https://www.gao.gov/products/b-336186> | `53497d6a0f3311fb17ffa9bd86ed5c6d6b99fc57f755ebb5ceec2f867d674c18` | 2026-10-04T21:31:42+00:00 | 89904 | 9056 | `major final rules` |
| `b-329093.html` | <https://www.gao.gov/products/b-329093> | `3f9ec562ef3a59a6c1f663b8a7912104002effd7cfa21c3c0612c84d7a260d82` | 2026-10-04T21:34:08+00:00 | 86925 | 6269 | an aside after `a major rule` (`(hereinafter “announcement”)`) |
| `gao-13-595r.html` | <https://www.gao.gov/products/gao-13-595r> | `fecb306de07f62951529a8031b7ba45e641fe884b2733a2040a4a30a2ed37c78` | 2026-10-04T21:35:18+00:00 | 93198 | 11902 | `promulgated jointly by` |
| `b-338090.html` | <https://www.gao.gov/products/b-338090> | `5b1abb50cfc49767b599950a81a5f2217b6fbd79054c460f8741be7bbbe02156` | 2026-10-04T21:30:56+00:00 | 89372 | 8870 | a footnote mark after `major rule` |
| `gao-17-392r.html` | <https://www.gao.gov/products/gao-17-392r> | `377f2548b93411b725e0903db5550c381838caf9f5a3e9ab030ea594d81525eb` | 2026-10-04T21:34:09+00:00 | 88553 | 8469 | `promulgated by the following agencies: ...`: the agency `unreadable` |
| `b-331577.html` | <https://www.gao.gov/products/b-331577> | `d6785c4940fe09073a1084efb114e52e8f2453811b4bbb6ca1032a2e2cd5eede` | 2026-10-04T21:33:34+00:00 | 89677 | 8369 | GAO's typo `7100-AF 45`: the RIN `unreadable` |
| `b-336285.html` | <https://www.gao.gov/products/b-336285> | `ef44ba468e6f72c933e82414b75cc1518d352cdc94b5cb112df1c9526e231163` | 2026-10-04T21:31:37+00:00 | 88831 | 8087 | a `ZRIN`, which is no RIN: `not-stated` |
| `b-336035.html` | <https://www.gao.gov/products/b-336035> | `a91ffff8a76055783fe03babd77f7fd8a9e231568d7c4e7849bdef821a1defd9` | 2026-10-04T21:31:48+00:00 | 90002 | 8876 | `will not be published in the Federal Register`: `not-published` |
| `b-338665-whole.html` | <https://www.gao.gov/products/b-338665> | `2828ae1122f7282129f220a1068517db9611e729a872ad12d8429a18fe9977ba` | 2026-10-04T21:07:17+00:00 | 86982 | 86982 | the whole page, to show the cut hides nothing the reader reads |

## The 1996-2000 letters and rule `/2`

Cut the same way on 2026-10-04 by the corpus's `early-2026-10-04/cut_fixtures.py`. The `ogc-` pages are from the
old-index walk (`~/Work/corpora/fork-execution-2026-09-21/gao-cra-major-rules/early-2026-10-04/walk/`:
`receipts.jsonl`, bytes at `blobs/sha256/<hex>`, receipts stamped 2026-10-05 UTC); `b-335463.html` and
`gao-16-610r.html` are from the `letters-2026-10-04/` capture above.

`ogc-01-6.pdf` is the publisher's PDF unchanged: the Full Report link of the page `ogc-01-6.html` cuts
(`/assets/ogc-01-6.pdf`), fetched through Zyte from `https://www.gao.gov/assets/ogc-01-6.pdf` on
2026-10-05T01:51:40Z (`early-2026-10-04/pdfs/receipts.jsonl`, request id `390ab5db6b7bae6b54b40cc64dc04af7`),
14898 bytes, SHA-256 `a42dc631b4b61d1d8e57e4b02d8fa2d52689d2900d24baba17e6b4ec29ff8650`.

| Fixture | Page | SHA-256 of the captured page | Captured (receipt) | Page bytes | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- |
| `ogc-99-44.html` | <https://www.gao.gov/products/ogc-99-44> | `273cc1a408dd03682d4e69cb830cde31df38914255149cad3892257ea6741978` | 2026-10-05T01:41:53.058128Z | 85291 | 7311 | the opening cut twice by `</p> <p>` (`this is our report</p> <p>on a major rule ... We received the rule </p> <p>on April 21, 1999.`) |
| `ogc-97-39.html` | <https://www.gao.gov/products/ogc-97-39> | `978e51e32c9050479ea62143fd867ad6a8626ee3578989c0f281ff7d4d8d5a65` | 2026-10-05T01:44:08.175555Z | 89135 | 10708 | the opening cut after a semicolon, between two of its three agencies |
| `b-335463.html` | <https://www.gao.gov/products/b-335463> | `a1867b13de0371822ffa0c059aee1184d2b384b42700ea22443449c14c0b97b2` | 2026-10-04T21:32:01+00:00 | 87186 | 6183 | the opening cut between the title's closing quotation mark and `(RIN: 2060-AV45)` |
| `ogc-98-69.html` | <https://www.gao.gov/products/ogc-98-69> | `a8d965d3db1d895da0c0c5bc7f2fb3b31fcc23bdb8f4e4d301483d0727413559` | 2026-10-05T01:43:32.640540Z | 86152 | 8102 | `two major interim rules`; a second RIN in its own parenthesis, which is not read |
| `ogc-98-65.html` | <https://www.gao.gov/products/ogc-98-65> | `5edbe43b8dba1edb7cd27c7074e9dda87bab4b630400dc48f557d48b35c35f14` | 2026-10-05T01:43:25.832805Z | 82643 | 5001 | `a major rule issued by`; a release number where the RIN would be |
| `ogc-97-60.html` | <https://www.gao.gov/products/ogc-97-60> | `474f7e83409754e739b03039dc9d3dbc1cfd44265e60fd05e666a2ba311656cc` | 2026-10-05T01:43:55.759678Z | 87601 | 9276 | the sentence ends after the agency: `Fish and Wildlife Service. The rule is entitled` |
| `ogc-98-2.html` | <https://www.gao.gov/products/ogc-98-2> | `f2f93ccb50a31973318150b3a2bc7bc75daf8550453255a028b4060b0c65a131` | 2026-10-05T01:43:52.079441Z | 87092 | 9193 | `two major rules promulgated by ... Fish and Wildlife Service. One is entitled` |
| `ogc-99-38.html` | <https://www.gao.gov/products/ogc-99-38> | `63dc02c1053087b6380bc365a82559f4722a6be6077c3a643e36086692bd85d6` | 2026-10-05T01:41:59.811813Z | 83265 | 5893 | `four major rules promulgated by ... (NOAA). The rules are entitled:` and a list; its RINs are in the list |
| `gao-16-610r.html` | <https://www.gao.gov/products/gao-16-610r> | `acba30d5792f5b84e1e9eee74e226cb89ef3093d0440617547aebe9aa1dab35e` | 2026-10-04T21:34:30+00:00 | 103487 | 21771 | `(EBSA) consisting of seven documents entitled:` |
| `ogc-98-64.html` | <https://www.gao.gov/products/ogc-98-64> | `32150e5f8fdc2b0279007ac1d6ebbcae817c809be5aa63f874c31616a7d915fd` | 2026-10-05T01:43:27.613755Z | 87140 | 9348 | `two major rules filed with us by`: no agency clause |
| `ogc-96-21.html` | <https://www.gao.gov/products/ogc-96-21> | `f64789f1df3bdc9b7f909bfa19a6ec968a562712cd29b7134d44007568d74dc3` | 2026-10-05T01:44:46.586334Z | 85244 | 7713 | the publication sentence states no citation: `no-citation` |
| `ogc-01-6.html` | <https://www.gao.gov/products/ogc-01-6> | `30e5b1810913b74a6c97d87b4a1cbe87f325e98fa21370fe762cf070a18c1aad` | 2026-10-05T01:38:48.630939Z | 83326 | 5147 | the page prints the letter with `801( a)( 2)( A)`, so no opening: the letter is read from its PDF |

## Reports on several rules: rule `/3`

Cut the same way on 2026-10-04 by the corpus's `all-rules-2026-10-04/cut_fixtures.py`, from the two captures above
(the `ogc-` pages from `early-2026-10-04/walk/`, the others from `letters-2026-10-04/`); no request was made. Five
letters above are read under `/3` for more than they were cut for: `ogc-98-69.html` (a second RIN in its own
parenthesis, a page alone), `ogc-98-2.html` and `ogc-98-64.html` (two citations), `ogc-99-38.html` (four rules in a
list) and `gao-16-610r.html` (seven documents' pages).

| Fixture | Page | SHA-256 of the captured page | Captured (receipt) | Page bytes | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- |
| `ogc-96-47.html` | <https://www.gao.gov/products/ogc-96-47> | `4c101dcf23a2ff65b0e1bac20bcb24b14f534d2ae5d507fb0ef386312548dcdc` | 2026-10-05T01:44:30.551555Z | 88592 | 10691 | two rules stated together: `They were published ... 61 Fed. Reg. 42979 and 61 Fed. Reg. 42970.`; one RIN for both |
| `ogc-97-9.html` | <https://www.gao.gov/products/ogc-97-9> | `4fce516f783b7e87f69ee8ba437aae12b10cf697f340bda0799e97a3453825ed` | 2026-10-05T01:44:22.497854Z | 94292 | 15464 | `a major rule`, a rule and a notice: `They were published ... 61 Fed. Reg. 59490 and 59717.`, the second a page alone |
| `ogc-96-48.html` | <https://www.gao.gov/products/ogc-96-48> | `e0aedb62abdf763a4bc0a4bb4e0cf6a567195b88937ac28d70749ab055dd875f` | 2026-10-05T01:44:33.343864Z | 86388 | 9112 | two rules one after another, the second without the publication phrase: `the Department promulgated the rule ... 61 Fed. Reg. 49637.` |
| `ogc-97-44.html` | <https://www.gao.gov/products/ogc-97-44> | `656987a81597d7ac483159012fcd79a3499186d501e88c032dc7aac98943194a` | 2026-10-05T01:44:03.764305Z | 90319 | 12028 | `major rules`, counted by its two titles; the second rule `was previously published on October 4, 1996 ... 61 Fed. Reg. 52190.` |
| `ogc-97-20.html` | <https://www.gao.gov/products/ogc-97-20> | `4bb20fae44de67f138dbbbd05b18575c638006467c0d40119e60163f93077612` | 2026-10-05T01:44:16.157641Z | 87212 | 9358 | two RINs joined by a slash: `(RIN: 3235-AG42/RIN: 3235-AG77)` |
| `gao-12-145r.html` | <https://www.gao.gov/products/gao-12-145r> | `612d0f06c086633027b36420b91b75736deaeb5aa25c6f22ed67e4a44c3810e5` | 2026-10-04T21:35:40+00:00 | 92077 | 12296 | one rule and its correction cited together (`76 Fed. Reg. 54,112; 76 Fed. Reg. 65,112.`): `It was published`, so only the first |
| `gao-09-265r.html` | <https://www.gao.gov/products/gao-09-265r> | `a7c49fc950661dc04cdf39bdde17cd784528f1e462a90e2f4610f9fc3c5cf5c6` | 2026-10-04T21:36:29+00:00 | 90386 | 10304 | a second publication statement that is no second rule: `A delay of effective date was published in the Federal Register ... 73 Fed. Reg. 74,070.` |
| `b-329577.html` | <https://www.gao.gov/products/b-329577> | `763f85700bc87b6e2380a597533b0a556b2bd5daef6bb6785c5d78dc387cd6ee` | 2026-10-04T21:34:04+00:00 | 88830 | 8136 | `A correction which does not affect our report was published ... 82 Fed. Reg. 51,773.` |
