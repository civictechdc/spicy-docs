# Federal Register publisher XML with a split presidential marker

Reduced copies of three executive orders' full-document XML, fetched keyless
2026-11-10 from `https://www.federalregister.gov/documents/full_text/xml/<yyyy>/<mm>/<dd>/<number>.xml`
(status 200, `text/xml`). Each keeps the original bytes from the start through
the first `</P>`, then from the line holding `<PLACE>` to the end, which carries
the `FRDOC` and `FILED` leaves and the closing tags; the middle paragraphs are
removed. Nothing else is changed. spicy-docs 0.84.0 refused all three; see
[the decision](../../../docs/decisions.md#a-presidential-frdoc-marker-is-read-in-the-split-shapes-the-publisher-serves).

| Fixture | Order | Published | Original bytes | Original SHA-256 | Shape kept for |
| --- | --- | --- | ---: | --- | --- |
| `2015-30191-reduced.xml` | EO 13712 | 2015-11-25 | 11,528 | `8a96fed41ca3823372d463704d4d511fb3c70aba2a6a55d5e3273f6147aa3cfd` | `FR Doc. 2015-30191 ` + `Filed 11-24-15; 8:45 am`: neither bracket |
| `2017-23630-reduced.xml` | EO 13815 | 2017-10-27 | 14,009 | `7cf5a94a07e6f05fb6e7ebefcba670164005b5fef7192e40c302d1bb4760bfab` | `[FR Doc. 2017-23630 ` + `10-26-17; 11:15 am] `: no `Filed` |
| `2019-19895-reduced.xml` | EO 13886 | 2019-09-12 | 8,711 | `9e79436e0e406aeabe5be6f2fe3331b7f95636625280aa0d02b80d77be8e924b` | `[FR Doc. 2019-19895 ` + `2019-19895 8:45 am]`: the number where the date belongs |
