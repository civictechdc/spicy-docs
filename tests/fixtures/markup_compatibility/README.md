# Retained markup compatibility originals

Exact retained public publisher responses from CT's paused text-quality audit,
copied without transcoding or DOCTYPE edits from
`congressional-tech/.cache/archive-release/ocr-recovery-20261113/raw-review/`.
No publisher request or OCR produced these fixtures.

| File | SHA-256 | Direct source observation |
| --- | --- | --- |
| `a8b5d817aa43.raw` | `a8b5d817aa436ffdadafec57b1b2f61d1dce2a9af335a9d47eb4488ca737c1d5` | Ways and Means H.R. 3930 action release, April 19, 2002. No encoding declaration; bytes 0x93/0x94 spell opening/closing smart quotes in Windows-1252. |
| `289eef3d0a85.raw` | `289eef3d0a85ae8fd610f49c70642d0d36502a5089bfa19cb88717ae39f9d3e3` | Amendment to H. Res. 576, offered by Ms. Foxx. UTF-8 BOM, external House amendment DTD and empty internal `[]` subset. The instruction adds “at the end of the bill” in section 6. |
| `4cad751b9ec4.raw` | `4cad751b9ec4c7584d60e1d5059b70d29672853056fd789766b9decad7092498` | Resolution XML cut inside an attribute in the table of contents. Strict readers refuse. Opt-in recovery can close syntax but cannot restore the missing legislation. |
| `663a929f5a51.raw` | `663a929f5a512742ca2f12b28c283a42ba694fd90f8ffd21ec1fd8450859f747` | Retained H.R. 3706 bill XML with a literal internal entity declaration; ordinary XML reading refuses while explicit literal recovery records its candidate separately. |

The original, recovered candidate, shared intermediate events and CT output were
read directly in the retained audit at
`congressional-tech/.cache/archive-release/ocr-recovery-20261113/repairs/ct-markup-compatibility-20261113/`.
Its named independent review is `data-review-final/independent-content-review.md`.
Fixture hashes establish identity, not publisher-wide qualification. A repaired
candidate remains partial and carries its own byte coordinates and digest.
