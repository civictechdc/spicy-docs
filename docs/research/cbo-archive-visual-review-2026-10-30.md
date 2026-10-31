# CBO archive route: visual review of 20 archived pages and 20 PDFs (2026-10-30)

Ticket ss-7ovu, D12. A raw review of retained originals before the archive
route is accepted as a source. Coverage and request accounting are in
[cbo-archive-routes-2026-10-30.md](cbo-archive-routes-2026-10-30.md).

## What was reviewed, and how

* **Originals.** Each page and PDF is one Common Crawl gzip WARC member, fetched
  by a ranged GET from data.commoncrawl.org and retained through spicy-regs
  `CaptureEvidence` in `~/Work/corpora/spicyregs/raw/objects/sha256/<sha256>`.
  The receipt of each names authority `archive`, operator Common Crawl, the
  publisher URL, the archive timestamp, the index answer's SHA-256 and the row's
  digest, crawl, WARC file, offset, length, record id and the archived publisher
  headers. Every record's payload SHA-1, recomputed with stdlib `hashlib`,
  equalled the archive's stated digest (one independent check: the index digest
  and `WARC-Payload-Digest` are both Common Crawl's own statements).
* **Sample.** Pages: 20 of the 945 covered 119th items, one or more per feed month
  from 2025-01 to 2026-09, bill types spread (hr, s, hconres, sconres, none),
  with the planner's two probe shapes forced in (62720 bill estimate, 62589
  suspension notice). PDFs: the 6 PDFs the gated cards link that were archived
  (`page_pdf`), then 14 `bill_month` matches, newest first.
* **Viewing.** Every payload was first re-extracted from its raw-store object
  (SHA-256 of the object recomputed, then the WARC member read) and compared
  byte for byte with the review copy: 40 of 40 equal. All 20 PDFs were rendered
  with pymupdf (page 1 at 70 dpi) and every page 1 was viewed. All 20 pages were
  rendered from the archived HTML with headless Chrome, offline (scripts
  stripped, every host resolved to nothing, so no CBO stylesheet: the card shows
  as a plain table), and every rendering was viewed: the card region of the 12
  card pages, and the body of the 8 absent ones. Each viewed card was compared
  cell by cell with the parser's output for that page; every cell, period
  heading and answer agrees. The images are in the implementer's work directory
  (`~/Work/worktrees/wf-cbo-archive-work/review/png/`), regenerable from the
  originals. In addition, for the 6 page/PDF pairs every card cell was compared
  with the PDF's own At A Glance table read by pymupdf text (a different reader
  from the card's BeautifulSoup parser); for all 20 PDFs the bill the feed item
  names was checked against the PDF's heading as viewed.
* **Limits.** 20 of 945 pages; 6 page/PDF pairs. The 2026 tagged markup is
  represented by 2 pages. 14 of the 20 PDFs are `bill_month` matches, which the
  planned table (D13) does not use; they were reviewed for the match rule, not
  for table values. No Wayback capture (CDX 503). The first pass (before
  2026-10-31) viewed only 4 PDFs as images and read the pages as text; this
  revision replaces it.

## Pages

| Publication | Original (raw store object, SHA-256) | Crawl, archive timestamp | WARC file, offset, length | Gate outcome | Card markup | Viewed image |
|---|---|---|---|---|---|---|
| 62589 | `5c83f4b55c32d8eeab29e953ab11cae5a613dc2aa4b7b7868af96c6c5174f4ca` | CC-MAIN-2026-43, 20261017061902 | `CC-MAIN-20261017050455-20261017080455-00849.warc.gz`, 620795108, 14511 | absent | - | `review/png/62589-page.png` |
| 62720 | `8f8e11b7ab57fd4c8d06d045fadb90e047a101efb4b7b5b2ab92192bd55b9bd5` | CC-MAIN-2026-43, 20261017051839 | `CC-MAIN-20261017050455-20261017080455-00576.warc.gz`, 593181977, 12341 | card | data-cbo | `review/png/62720-page.png` |
| 61167 | `6e25c7af45067c95bfb1f085ae310081472df4f382b0917016718f85b1895eec` | CC-MAIN-2026-25, 20260609184707 | `CC-MAIN-20260609170904-20260609200904-00150.warc.gz`, 545989753, 9915 | absent | - | `review/png/61167-page.png` |
| 61232 | `f99ac7e609c5bbe7eeeada3c3cb5c16e5838c83762c67d8415e7a6ccb172b522` | CC-MAIN-2026-34, 20260816071259 | `CC-MAIN-20260816062741-20260816092741-00013.warc.gz`, 531131152, 11115 | card | legacy | `review/png/61232-page.png` |
| 61246 | `c19156b007becb71e24dc3bbb1a79e216b79e6ec2f07206034be1570e7b6d3bc` | CC-MAIN-2026-21, 20260519001448 | `CC-MAIN-20260518234655-20260519024655-00048.warc.gz`, 605063830, 10937 | card | legacy | `review/png/61246-page.png` |
| 61369 | `cf2be441bfdfee17c96c7bc49451fe730a398ae9012970ead53f6e51a9fb7b5c` | CC-MAIN-2026-39, 20260906001145 | `CC-MAIN-20260905224859-20260906014859-00074.warc.gz`, 617409212, 12603 | card | legacy | `review/png/61369-page.png` |
| 61447 | `affd886261c6225dc8dac20763c0ab43fb4157ca275c21156dbf2dd0bef8a364` | CC-MAIN-2026-34, 20260812110704 | `CC-MAIN-20260812105035-20260812135035-00971.warc.gz`, 585796498, 10939 | card | legacy | `review/png/61447-page.png` |
| 61535 | `43edacb4a18bd4478cfd869c6c155c553cca22ab1520dedbceee356b53b4fe99` | CC-MAIN-2026-43, 20261007010950 | `CC-MAIN-20261006233730-20261007023730-00899.warc.gz`, 548730554, 10085 | absent | - | `review/png/61535-page.png` |
| 61611 | `d68581b84b2e5ed6065beb6b6f547aa4e0dcd7b470ed88a56ff4c5491567a4ce` | CC-MAIN-2026-43, 20261011201838 | `CC-MAIN-20261011200325-20261011230325-00794.warc.gz`, 555936686, 12522 | card | legacy | `review/png/61611-page.png` |
| 61583 | `8ad122ae7383da7cb8fa3536b2c1b4351c1bb508100a525eb8263d32044c96eb` | CC-MAIN-2026-30, 20260714230506 | `CC-MAIN-20260714212152-20260715002152-00052.warc.gz`, 606150896, 9979 | absent | - | `review/png/61583-page.png` |
| 61780 | `0408a0c6c14112a678862462cce0bb3e0c36c69d4142ec3ad1a8cf20b6e6931e` | CC-MAIN-2025-43, 20251017173303 | `CC-MAIN-20251017160008-20251017190008-00971.warc.gz`, 672984072, 11576 | card | legacy | `review/png/61780-page.png` |
| 61837 | `260f164c558f891b6be896106b0baaabc70e1548074c3932cc16ec89ec939a86` | CC-MAIN-2026-34, 20260811015509 | `CC-MAIN-20260811011751-20260811041751-00784.warc.gz`, 564159990, 9986 | absent | - | `review/png/61837-page.png` |
| 61918 | `3c4b1d4086b378c3260e5401f7338efd74fb628da884f664adaad34ecb804a06` | CC-MAIN-2026-21, 20260521053143 | `CC-MAIN-20260521035034-20260521065034-00684.warc.gz`, 569363053, 11241 | card | legacy | `review/png/61918-page.png` |
| 61720 | `8f52a8c819f3ed48d142b556b869ad0a501fe58dc75a186681228e2fef258a23` | CC-MAIN-2026-17, 20260420223854 | `CC-MAIN-20260420210113-20260421000113-00785.warc.gz`, 563645626, 11138 | absent | - | `review/png/61720-page.png` |
| 62049 | `1688d5b7171b233796f62cfe9af7cb795bededf26f2163984edece6d57d05960` | CC-MAIN-2026-30, 20260713005230 | `CC-MAIN-20260712232836-20260713022836-00920.warc.gz`, 583607856, 13840 | card | legacy | `review/png/62049-page.png` |
| 62181 | `1abe43a6c8812dcff6dfc646a8af55910a4fd48390e10fe729e23ab83c2e8f84` | CC-MAIN-2026-12, 20260308102942 | `CC-MAIN-20260308093858-20260308123858-00997.warc.gz`, 492270488, 10908 | card | legacy | `review/png/62181-page.png` |
| 62285 | `7e5b253e1582d6731075d548fd6b3fa4cc66e227cf3a98d252ae6b5b4c7e3127` | CC-MAIN-2026-17, 20260417150436 | `CC-MAIN-20260417143000-20260417173000-00962.warc.gz`, 596729517, 10982 | card | legacy | `review/png/62285-page.png` |
| 62251 | `b6e6898635698aa2162d026472fb235bce9fd4b3d3e662945bfb4de6d71fb074` | CC-MAIN-2026-43, 20261014134010 | `CC-MAIN-20261014123931-20261014153931-00865.warc.gz`, 579014435, 10236 | absent | - | `review/png/62251-page.png` |
| 62447 | `fe67a3c655ef2023c7909de2036078ad172a0535c2c9e6f523da928fae1a76da` | CC-MAIN-2026-25, 20260608141302 | `CC-MAIN-20260608133404-20260608163404-00762.warc.gz`, 572718204, 9364 | absent | - | `review/png/62447-page.png` |
| 62545 | `664cbc5c45fcc098f438c65d5b7eb6fbc21c16567a7cb0fb2de530939f5f5cc9` | CC-MAIN-2026-30, 20260712212234 | `CC-MAIN-20260712202419-20260712232419-00721.warc.gz`, 593523496, 14126 | card | data-cbo | `review/png/62545-page.png` |

## Findings, each with its outcome

1. **Two card markups.** 2 pages carry the tagged card (`data-cbo-*`); 10 carry
   an older untagged `table.at-a-glance` (all 2025 estimates and early-2026
   ones). The first parser read only the tagged one and called 10 genuine cards
   absent. **Correction:** spicy-docs `879d597d` reads the untagged card by CBO's
   own row labels and question texts; all 12 now gate as cards, and fixtures
   61780 and 62049 cover it.
2. **Card carrier varies.** 61780's card article has no `cbo-data-region`; 62049
   adds an "At a Glance" h2 and prose `tr.footer` rows; 62545 adds an
   `at-a-glance-heading` caption field. **Correction:** same commit; the card is
   found through the Drupal field `field--name-field-estimate-table`.
3. **Absent pages are genuine.** The 8 absent pages are suspension-calendar
   notices (62589, 61167, 61583, 61720, 62251) and reconciliation analyses
   (61535, 61837, 62447): no At A Glance card exists. **Determination:** valid;
   no row.
4. **Card equals PDF.** 6 pairs, 125 cells (periods, four measures in three
   windows, five answers, the footnote): every value agrees. Two apparent
   differences ("Yes, Over" / "Yes, Under") are the PDF wrapping "Threshold" to
   the next line, confirmed on the rendered images of 61369 and 61611. The
   rendered pages of all 12 card pages agree with the parser cell for cell.
   **Determination:** the card values are valid.
5. **Units and windows.** Every card and PDF states "By Fiscal Year, Millions of
   Dollars" and three windows: the budget year, about 5 years and about 10 years
   (2025 / 2025-2030 / 2025-2035 for early estimates, 2026 / 2026-2031 /
   2026-2036 for tagged 2026 ones, 2026 / 2026-2030 / 2026-2035 for 61918 and
   62049). **Determination:** valid; the window layout must keep each card's own
   period labels, since the 5- and 10-year spans differ between cards.
6. **What "*" means differs by card.** "* = between zero and $500,000" on cards
   whose effects are one-signed, "* = between -$500,000 and $500,000" on others;
   cards with no "*" print no footnote (61246, 62545). **Determination:** valid;
   the footnote is kept literal per card and "*" parses to NULL millions.
7. **Combined estimates.** 62618, 62619 and 62626 are three files
   (hr4283.pdf, hr6006.pdf, hr9570.pdf, different bytes) of one "Legislation to
   Name United States Post Offices" estimate whose footnote says "The table
   applies to each bill separately"; each names all nine bills, its own among them (pymupdf text; page 1 renders
   identically for the three). **Determination:** the
   `bill_month` match is valid; the card's values apply per bill, which the
   literal footnote records.
8. **Answers are not only Yes/No.** Seen: "< $2.5 billion" (long-term direct
   spending), "Yes, Under Threshold", "Yes, Over Threshold", "Yes, Cannot
   Determine Costs", "Excluded from UMRA". **Determination:** valid; answers are
   kept literal and any boolean is read only from a leading Yes/No.
9. **Negative values** appear as "-30" / "-190" / "-445" (62049) with ASCII
   hyphen-minus; no Unicode minus was seen. **Determination:** valid.
10. **PDF availability.** Only 6 of the 12 cards' linked PDFs are archived.
    **Unresolved issue:** a PDF is optional per row; measure its rate on the full
    run.
11. **Wayback.** CDX answered 503. **Unresolved issue:** no Wayback capture was
    reviewed; the route stays Common Crawl only and `web_archive.py` does not
    request web.archive.org.
12. **Revisions between crawls.** For 6 cards with a capture in another crawl,
    the earliest other capture was fetched and every cell compared (102 cells):
    all equal. **Determination:** the latest capture is valid for those 6; a
    revision elsewhere stays possible and the row records its capture count
    ([coverage doc](cbo-archive-routes-2026-10-30.md), "Captures per publication").

## PDFs

| Publication | PDF path (publisher) | Match rule | Original (WARC member SHA-256) | Crawl, archive timestamp | Payload bytes | Viewed image |
|---|---|---|---|---|---|---|
| 61232 | `/system/files/2025-02/hr649.pdf` | page_pdf | `727080f235381b20240a55c94817a7fbbc863bfa633ccd27064e0cbe15083404` | CC-MAIN-2025-18, 20250422155128 | 174238 | `review/png/61232-p1.png` |
| 61246 | `/system/files/2025-03/hconres9.pdf` | page_pdf | `fb5f8680b8e91a412ccb51422f3acf4acc31bc159f88042c75190bf4c595879b` | CC-MAIN-2025-13, 20250325121705 | 172333 | `review/png/61246-p1.png` |
| 61369 | `/system/files/2025-04/hr2683.pdf` | page_pdf | `bf5f35ec4684e07213a00abd8b0e3cb028f9f7b8504059e1a9a708a93ce154bb` | CC-MAIN-2026-43, 20261017061954 | 218372 | `review/png/61369-p1.png` |
| 61447 | `/system/files/2025-05/s748.pdf` | page_pdf | `311ae0acb81d7ebb9553fec37e18a9f88bf9900286f64387107158719a676483` | CC-MAIN-2026-39, 20260911231204 | 172202 | `review/png/61447-p1.png` |
| 61611 | `/system/files/2025-07/s161.pdf` | page_pdf | `0433a262f35155c314fd7c0aec843ea8fc1bae70e09b84ec91e9351b7d999ec6` | CC-MAIN-2025-33, 20250811135739 | 215989 | `review/png/61611-p1.png` |
| 61918 | `/system/files/2025-11/s2018.pdf` | page_pdf | `bee2393842503f903b023520dc4401f31688c41fed96014a46143d10356f99e3` | CC-MAIN-2025-51, 20251214014527 | 175719 | `review/png/61918-p1.png` |
| 62746 | `/system/files/2026-09/hr7894.pdf` | bill_month | `9d15f4cbbbe9dc887ff339371c47b76df52b8664393b08a74bf24fd66d22f40a` | CC-MAIN-2026-39, 20260910224410 | 184559 | `review/png/62746-p1.png` |
| 62744 | `/system/files/2026-09/hr7889.pdf` | bill_month | `157d438e4cc3e12f860d311f826644c4d068fe1ae5e661e4a2fb19f2c9235377` | CC-MAIN-2026-39, 20260910221020 | 211033 | `review/png/62744-p1.png` |
| 62743 | `/system/files/2026-08/hr2556.pdf` | bill_month | `ec1cec3ae8d0a7430f0afbfe21fb66ee2d67d336422e87a623ce3b55289325d2` | CC-MAIN-2026-39, 20260910225036 | 215379 | `review/png/62743-p1.png` |
| 62739 | `/system/files/2026-08/hr4795.pdf` | bill_month | `fe3439a6ed217ee94b6517f58dd667a2185965699e07adeb9c4e2de73c46c720` | CC-MAIN-2026-39, 20260910230203 | 187239 | `review/png/62739-p1.png` |
| 62734 | `/system/files/2026-08/hr5853.pdf` | bill_month | `d47d0db97d42a50a513bb7e46f12ccdb654af15e34328ed531a3f00f63d6141c` | CC-MAIN-2026-43, 20261017055642 | 204234 | `review/png/62734-p1.png` |
| 62647 | `/system/files/2026-08/s2933.pdf` | bill_month | `e6d3360481461cd609af8205760ba50d02caf294cc3b64fe013e04730a1ef94d` | CC-MAIN-2026-43, 20261017062141 | 180402 | `review/png/62647-p1.png` |
| 62640 | `/system/files/2026-08/hr5351.pdf` | bill_month | `e226a3fce0b722b99c2731ddb2205b6a5a8283cde9a45674da47f470650d2e3c` | CC-MAIN-2026-34, 20260808100546 | 217450 | `review/png/62640-p1.png` |
| 62615 | `/system/files/2026-08/hr7448.pdf` | bill_month | `b1113d87a78dc0727603219957312b4186ee402cf8f93f74523e682e9e3a0cbe` | CC-MAIN-2026-39, 20260911222602 | 176147 | `review/png/62615-p1.png` |
| 62637 | `/system/files/2026-08/hr1693.pdf` | bill_month | `197d154d75d060d295838ea9fa3191d713be7b5c19aae34c08769d8e2733a435` | CC-MAIN-2026-34, 20260808092925 | 178181 | `review/png/62637-p1.png` |
| 62618 | `/system/files/2026-08/hr4283.pdf` | bill_month | `fe849198135fec2f777559c4248a081ad0496f886c373d9ef2689a883526d781` | CC-MAIN-2026-34, 20260808094658 | 187122 | `review/png/62618-p1.png` |
| 62619 | `/system/files/2026-08/hr6006.pdf` | bill_month | `76ca063013cede67db4a14ed2b42dae4cee00f84431d9453e40593b3c14ee4a1` | CC-MAIN-2026-34, 20260808093519 | 187129 | `review/png/62619-p1.png` |
| 62626 | `/system/files/2026-08/hr9570.pdf` | bill_month | `950cb8e9f27b24277778b0bef2d1df67e71291ed518d769dc026d41e92682187` | CC-MAIN-2026-39, 20260911231827 | 187142 | `review/png/62626-p1.png` |
| 62608 | `/system/files/2026-07/hr5517.pdf` | bill_month | `0174a0fee138881103647330a2d6aa84115ce9fcd5799f0c6a46724de62cff00` | CC-MAIN-2026-39, 20260911223311 | 202452 | `review/png/62608-p1.png` |
| 62593 | `/system/files/2026-07/s3733.pdf` | bill_month | `10cea36fc1de064bf00882df26c70ac04c21bd617e67164181da84334aa8cf00` | CC-MAIN-2026-34, 20260815041949 | 174077 | `review/png/62593-p1.png` |
