# GPO symbol-font pages

Single pages cut from retained originals under `corpora/spicyregs/raw/` with PyMuPDF
`insert_pdf` and `tobytes(garbage=4, deflate=True)`, which keeps each page's embedded fonts.
Pages from one document share one file so its font is stored once. Every cut was checked:
its spans (font and text) equal the source page's under `pymupdf==1.28.2`. The source sha256
is the decompressed original, copied from the 2026-10-30 GPO scan's `documents.csv`, and
re-hashed at cut time. `CHRG-111hhrg50914.pdf` also drops the page's signature widget and the
catalog's AcroForm, which otherwise pull in every page's signature appearance images (2 MB); its
spans are unchanged. These U.S. government documents are public domain. Total: 1,735,924 bytes.

| Fixture | Source pages | Bytes | Source sha256 | Raw object | What it holds |
| --- | --- | ---: | --- | --- | --- |
| `CRPT-105hrpt149.pdf` | 525, 938 | 151,395 | `0bcbbd65b4a88386cbce577df38ee641c25b5382bd755683a671aed8fb4cdf3c` | `objects/sha256/0b/0bcbbd65b4a88386cbce577df38ee641c25b5382bd755683a671aed8fb4cdf3c` | p525: CBO table, 56 `¥` printed as minus (negative, zero and positive cells on one page); p938: `ƒ`/`≈` italic brackets |
| `CRPT-107hrpt66.pdf` | 4 | 73,462 | `cd4cc9a4c8384ccdc020727a3abdc4bc227fc40a5fd807d9ec364c02acac08ba` | `objects/sha256/cd/cd4cc9a4c8384ccdc020727a3abdc4bc227fc40a5fd807d9ec364c02acac08ba` | p4: 6 `¥` minus, BGsddV01 with a ToUnicode map |
| `CRPT-106hrpt436-pt1.pdf` | 96, 152 | 147,983 | `734a0b20b356a85d5032fbcc74e158f3fdf6314a307f0fad4993925a4f497957` | `objects/sha256/73/734a0b20b356a85d5032fbcc74e158f3fdf6314a307f0fad4993925a4f497957` | p96: `ø`/`¿` omitted-matter brackets; p152: `Æ` end mark |
| `CHRG-111hhrg48030.pdf` | 8 | 84,084 | `0e08680c0685c8050d9fb2a458d2bfc3f93a5ebf9efe7bfd2135a13486b4f047` | `objects/sha256/0e/0e08680c0685c8050d9fb2a458d2bfc3f93a5ebf9efe7bfd2135a13486b4f047.gz` | p8: `¥` as URL underscore (`hearings_markups_details.aspx`) |
| `CRPT-106hrpt479.pdf` | 527 | 124,396 | `d2263645703a3c7cd52376f3116e42d7e229af1d860a98ce545ec1f372c95e2f` | `objects/sha256/d2/d2263645703a3c7cd52376f3116e42d7e229af1d860a98ce545ec1f372c95e2f` | p527: `∂` as plus (`Medicare+Choice`) |
| `CHRG-109hhrg20735.pdf` | 78, 86 | 71,610 | `e30558e19aa8ef522ed699679cc890697c2c31f8e65e329db06e6de76e7aff46` | `objects/sha256/e3/e30558e19aa8ef522ed699679cc890697c2c31f8e65e329db06e6de76e7aff46.gz` | p78: `d` as ¾; p86: `o` as ⅔ and AGsddV01 `B` as ⅓ |
| `CHRG-116hhrg36188.pdf` | 50, 231 | 133,235 | `70c2456971c98bf489027bb475cd7d379733ea2306efa8a4c55206deba435c6b` | `objects/sha256/70/70c2456971c98bf489027bb475cd7d379733ea2306efa8a4c55206deba435c6b.gz` | p50: `»` sub-bullet ◦; p231: CGsddV01 `#` as æ (`Dædalus`) |
| `CRPT-106hrpt478.pdf` | 183 | 128,174 | `6db404de7f99991f0f67512b2fd0e174a11865c15387b6b76edca2aea010f66d` | `objects/sha256/6d/6db404de7f99991f0f67512b2fd0e174a11865c15387b6b76edca2aea010f66d` | p183: `Ø` before table amounts, renders blank; left as extracted and flagged |
| `BILLS-117HR6448RH-RCP117-65.pdf` | 12 | 17,929 | `b1f90b4cc583a8b81e5a75e313697a3a14aa69f63014609f24825f0f9a42818d` | `objects/sha256/b1/b1f90b4cc583a8b81e5a75e313697a3a14aa69f63014609f24825f0f9a42818d.gz` | p12: `◊`, left as extracted and flagged |
| `CHRG-116hhrg35231.pdf` | 142 | 61,178 | `bf11d9010cfbad8d29bbf21260509e88cce6bc42f7c0a7489a55e49910ff8c1a` | `objects/sha256/bf/bf11d9010cfbad8d29bbf21260509e88cce6bc42f7c0a7489a55e49910ff8c1a.gz` | p142: CGsddV01 `Ö` as € |
| `CHRG-110hhrg34040.pdf` | 52 | 64,027 | `41cde9df451876cabc3ad9ca731327983ae94db4a582f2acab8a82c77e96f00a` | `objects/sha256/41/41cde9df451876cabc3ad9ca731327983ae94db4a582f2acab8a82c77e96f00a.gz` | p52: CGsddV01 `÷` as € |
| `CRECB-1989-pt4-10-1.pdf` | 17 | 379,876 | `c759d6d6497750349a886a96c0fd45bc4a11f0066cb9bffb199a1232e121b054` | `objects/sha256/c7/c759d6d6497750349a886a96c0fd45bc4a11f0066cb9bffb199a1232e121b054` | p17: Times-Roman OCR layer `2¥2` (a printed 2½); must pass through |
| `CHRG-109hhrg28627.pdf` | 250 | 79,935 | `103ab8990dd987873c3492609aaf916d3106a03cd37fe42f6012b5b142510b54` | `objects/sha256/10/103ab8990dd987873c3492609aaf916d3106a03cd37fe42f6012b5b142510b54.gz` | p250: `¥` as underscore in identifiers (`STAT_UNUSED`, `CTR_TOTAL`) |
| `CHRG-111hhrg50914.pdf` | 1 | 29,812 | `ecb796489c724342abdb7adab0a359e550448a2c304025b207b9f057c2e9c3b0` | `objects/sha256/ec/ecb796489c724342abdb7adab0a359e550448a2c304025b207b9f057c2e9c3b0.gz` | p1: AGsddV01 `(` drawn as the hearing-cover ornament (rendered: the seal between the committee line and the web address), dropped |
| `advocacy-72a970b3.pdf` | 1, 3 | 188,828 | `72a970b3e677d7b9bac30213e9b52770a69bad80a402f5a0b96ad3c1c98ed031` | `objects/sha256/72/72a970b3e677d7b9bac30213e9b52770a69bad80a402f5a0b96ad3c1c98ed031.gz` | p1: Calibri ToUnicode omits code 0x23, the "ti" ligature, printed `#` (`Pa#ents`); p3: a real Helvetica `###` |

## Evidence behind each table entry

`extraction.font_glyphs.FONT_GLYPHS` was derived from rendered originals, not from glyph
names. Occurrences over the 414 retained GPO PDFs that carry a GPO symbol font (513 readable
of 751 retained GPO "PDF" objects), by font, glyph and documents:

| Font | Glyph | Occurrences (docs) | Printed | Visual check |
| --- | --- | --- | --- | --- |
| BGsddV01 | `¥` | 7,354 (85): 6,279 without a ToUnicode map, 1,075 with one | minus; `_` where set small below the baseline | CBO table p525; URL and identifier lines below |
| BGsddV01 | `ø` / `¿` | 10,874 / 3,660 (83) | black brackets `[` `]` (matter to be omitted) | CRPT-106hrpt436-pt1 p96 |
| BGsddV01 | `ƒ` / `≈` | 10 / 7 (1) | italic brackets `[` `]` | CRPT-105hrpt149 p938, p1474 |
| BGsddV01 | `∂` | 2 (2) | `+` | both: CRPT-106hrpt479 p527, CHRG-110hhrg44269 p65 `(+ ~ $60,000,000)` |
| BGsddV01 | `d` / `o` | 2 / 2 (1) | ¾ / ⅔ | all four: CHRG-109hhrg20735 p78, p86, p91 |
| BGsddV01 | `»` | 24 (1) | open sub-bullet ◦ | CHRG-116hhrg36188 p50 |
| BGsddV01 | `Æ` | 468 (379) | end-of-document circle ○ | CRPT-106hrpt436-pt1 p152 |
| BGsddV01 | `Ø` | 25 (1) | unresolved (renders blank) | CRPT-106hrpt478 p183 |
| BGsddV01 | `◊` | 1 (1) | unresolved | BILLS-117HR6448RH-RCP117-65 p12 |
| AGsddV01 | `B` | 1 (1) | ⅓ | CHRG-109hhrg20735 p86 |
| AGsddV01 | `(` | 227 (218) | hearing-cover ornament; dropped (owner, 2026-10-31) | CHRG-111hhrg50914 p1 |
| CGsddV01 | `Ö` / `÷` | 1 / 4 (2) | € | all five: CHRG-116hhrg35231 p142, CHRG-110hhrg34040 p52-53 |
| CGsddV01 | `#` | 2 (1) | æ | both: CHRG-116hhrg36188 p231, p351 |

The brackets map to ASCII because GPO's own text rendition does: the `htm` body of
CRPT-119hrpt796 (`govinfo_bodies/body-CRPT-119hrpt796.htm`, line 1122) prints omitted matter
as `[In the case]`. `¥` from any other font is real or an OCR misread and passes through:
47 occurrences (Times-Roman 23, HiddenHorzOCR 14, Helvetica 3, Helvetica-Oblique 3,
Times-Bold 2, Times-Italic 2), of which only 14 come from an OCR layer font.

GPO composes its underscore from the minus glyph (same glyph id), set at about 0.71 of the text
size and dropped below the text's baseline, so `font_glyphs` reads `_` from that drawing, not from
the characters around it. Over all 7,354 BGsddV01 `¥` (scan in the evidence directory,
`geom/yen_all.json`), 182 are small and lowered: every one prints `_` (URLs, file names, and code
identifiers such as `STAT_UNUSED`, `CTR_TOTAL` and `P25–CAB_ISSI_REQ`). The rest are full size on
the baseline or raised as an exponent and print as minus.

`yen_decisions.json` holds the reviewed decisions with the measured size and baseline of each `¥`
span and its neighbours: every `¥` whose neighbours are both alphanumeric or `/` (194, read from
the line; the identifier, exponent and arithmetic lines rendered and read), plus the URL edges a
neighbour test misses, rendered and read (`_Mission_at_EPA.html`, `guidelines_—book.pdf`,
`vvsg_%20vol`, `Warm _home.html`, `RegionalDraft7-06_—revised.pdf`), and minus controls
(`(+/−)`, `+3% and −7%` on a rotated table page). 182 underscores and 20 minus signs.
