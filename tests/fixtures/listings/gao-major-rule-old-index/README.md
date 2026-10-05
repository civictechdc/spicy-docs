# GAO old major-rule index fixtures

GAO's own index of its 1996-2000 major-rule reports, as the Internet Archive
captured it, and one report's product page. These U.S. government pages are
public domain. Both files are complete, unchanged response bodies, retained
by the reader's own walk on 2026-10-04 (receipts stamped 2026-10-05 UTC;
`corpora/fork-execution-2026-09-21/gao-cra-major-rules/early-2026-10-04/walk/`:
`receipts.jsonl`, the bytes at `blobs/sha256/<hex>`). Offline tests establish
behavior for these shapes; they do not establish continuing availability.

| Fixture | Request | Captured | Bytes | SHA-256 | Route |
| --- | --- | --- | --- | --- | --- |
| `majrule-2000-12-15.htm` | <https://web.archive.org/web/20001215164700id_/http://www.gao.gov:80/decisions/majrule/majrule.htm> | 2026-10-05T01:37:09Z | 86,664 | `d565b8f4946ea346b09e0843aa8013f36dc578023d9da6839057b97d8c82f01a` | Keyless, from the Archive. |
| `ogc-96-9.html` | <https://www.gao.gov/products/ogc-96-9> | 2026-10-05T01:44:50Z | 84,810 | `891cd9724d328be972b3d2b3ca7267a41f99772272bf44a5e2a463066c617d7c` | Zyte (`httpResponseBody`), request id `f0aa8d82057c4daabc9561d97896b9a0`; `www.gao.gov` refuses plain clients. |

`majrule-2000-12-15.htm` is the capture the reader pins: `www.gao.gov/decisions/majrule/majrule.htm`
as the Archive holds it for 2000-12-15 ("This page was last revised Fri Dec 15
13:23:01 2000"), GAO's own bytes (`id_`). Its digest is `INDEX_SHA256`, so the
file must stay byte for byte; it is ASCII with LF line ends. It lists the
reports OGC-01-13 down to OGC-96-9 once each, and holds every untidy line the
reader has a rule for: strays under misnamed links (`og015.htm`, `d013.htm`,
`#d01200r2.htm#`, the editor's backup `og00041.htm~`), lines stating GAO's
later `GAO-` numbers, and two entries with no date.

`ogc-96-9.html` is the first report's page, whole: its canonical link, its one
heading, its publication block (`OGC-96-9`, `Apr 26, 1996`) and the letter
under View Decision. The walk tests serve it for every listed report with
only the id and the number renamed, cut to the three pieces the reader reads;
one test shows the whole page reads the same.
