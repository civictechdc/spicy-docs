# Original CMS hospital cost-report excerpts

Exact original record bytes from the official HOSP10FY2010.zip, captured
2026-11-13, original SHA-256
`e632cd643fd6d2a68ea9328a51a4289ee008ce54dee846f488a1f35235d9ace6`.
Source: https://downloads.cms.gov/Files/hcris/HOSP10FY2010.zip.

These files are bounded excerpts, not complete original tables. RPT record 1
identifies report 235, CCN 492007, 2010-06-01 through 2011-05-31, status 2,
transmittal A and blank NPI. NMRC source records 387, 1104, 1107, 1448 and
1497 retain the native lettered column 04A00 plus direct costs, charges, net
patient revenue and hospital beds. ALPHA source records 1 and 185 retain the native
worksheet A cost-center label and column 00000, plus the starred B10000* worksheet identity.

Tests repack these exact excerpts into a small ZIP; that test ZIP is synthetic
and its record ordinals are excerpt-local. Original-source qualification uses
the retained complete original and the lane's raw visual review and replay,
not this fixture. CMS source bytes remain unchanged.
