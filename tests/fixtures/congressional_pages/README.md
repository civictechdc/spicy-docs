# Congressional web page fixtures

Complete, unchanged publisher responses, so the HTML body-text tests read a
real committee page instead of markup written to match the reader. A House
committee page is a U.S. government work and public. Offline tests establish
behavior for this shape; they do not establish coverage of other sites.

| Fixture | Publisher response | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `waysandmeans-johnson-opening-statement-2011-09-23.html` | [Ways and Means opening statement](https://waysandmeans.house.gov/2011/09/23/johnson-opening-statement-joint-hearing-on-work-incentives-in-social-security-disability-programs/), `200 text/html`, retrieved 2026-10-15T13:43:02Z | 43,113 | `0f75d772186645f126a6469d2557e13c3d2845124c07f570251bd240b26c5083` |

Not reduced or reformatted; `.gitattributes` keeps its nine carriage returns.
The bytes are congressional-tech's retained capture of that response (family
`documents`), read on 2026-11-09 from its public archive origin at
`bodies/sha256/0f/<sha256>.gz` and checked against the SHA-256 its captures
table records. It is the shape ct-chc4 reported: a WordPress page whose head
carries a schema.org JSON-LD graph and inline CSS, and whose foot carries
inline scripts.

Counted with a regular expression over the decoded page, not with the reader:

| Element | Count | Characters of content |
| --- | --- | --- |
| `<title>` | 1 | 115 |
| `<script>` (JSON-LD, speculation rules, emoji settings, inline code; three load a `src` and are empty) | 9 | 8,051 |
| `<style>` | 6 | 18,891 |
| `<noscript>`, `<template>` | 0 | 0 |
