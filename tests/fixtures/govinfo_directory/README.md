# Congressional Directory roster fixtures

Captured 2026-11-08 for ss-ehci from GovInfo (`api.govinfo.gov/packages/{package}/granules/{granule}/htm`
and `/packages/{package}/mods`). These U.S. government documents are public domain. Offline tests establish
the reader's behavior on these shapes; they do not establish coverage of an edition.

| Fixture | Selection | Original | Original bytes | Original SHA-256 | Fixture bytes | Fixture SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| `CDIR-2014-02-18-HOUSECOMMITTEES-4.htm` | whole | `CDIR-2014-02-18-HOUSECOMMITTEES-4.htm` | 8,291 | `e648ccfcfe0acbaf3709c6ca79119fe79cb53d10f08e3ba14bbdacdceeb6bc6c` | 8,291 | `e648ccfcfe0acbaf3709c6ca79119fe79cb53d10f08e3ba14bbdacdceeb6bc6c` |
| `CDIR-2022-10-26-HOUSECOMMITTEES-2.htm` | whole | `CDIR-2022-10-26-HOUSECOMMITTEES-2.htm` | 16,779 | `2bceb180f378ff14a1686cd5b0582dd6bb943d56b2d642a777891d5aaa28b34d` | 16,779 | `2bceb180f378ff14a1686cd5b0582dd6bb943d56b2d642a777891d5aaa28b34d` |
| `CDIR-2016-02-12-HOUSECOMMITTEES-2.htm` | whole | `CDIR-2016-02-12-HOUSECOMMITTEES-2.htm` | 12,956 | `827e6d7b7ba5dbacea352f0ba29de4ecca488409f58feb847842e3482f31616c` | 12,956 | `827e6d7b7ba5dbacea352f0ba29de4ecca488409f58feb847842e3482f31616c` |
| `CDIR-2018-10-29-SENATECOMMITTEES-appropriations.htm` | lines [(1, 4), (142, 334)] of the <pre> text | `CDIR-2018-10-29-SENATECOMMITTEES.htm` | 112,122 | `1ff00c09270918a02b0be80f7c07412a340646261d7fdd1ca4be2b39822ee4ca` | 9,021 | `dd6b8755f7f33d6a4f89d79180b85cd18d8bae5174510ae90b684877217486b9` |
| `CDIR-2016-02-12-HOUSECOMMITTEES-small-business.htm` | lines [(1, 4), (2740, 2856)] of the <pre> text | `CDIR-2016-02-12-HOUSECOMMITTEES.htm` | 150,268 | `da717ac682d4a7264cf15cb901ceb556e54208a18fde601e5d4a762955729f18` | 4,411 | `a78de1f9cfdcd9076bdefad8c2735ab005783de91092e5d43f3bc90b910b24b1` |
| `CDIR-2022-10-26-SENATECOMMITTEES-energy.htm` | lines [(1, 4), (1412, 1480)] of the <pre> text | `CDIR-2022-10-26-SENATECOMMITTEES.htm` | 114,473 | `44e0dfad172e2b7df65e6d5db4518a9cfe6543eeb2c7e602b8d289d9be64565c` | 3,169 | `bef69432ee63f60ae543c5491ccf8547ff77a6b86af6e2d833481fe77be1e6bd` |
| `CDIR-2014-02-18-HOUSECOMMITTEES-judiciary.htm` | lines [(1, 4), (1889, 1957)] of the <pre> text | `CDIR-2014-02-18-HOUSECOMMITTEES.htm` | 152,680 | `e3cc69b1c25bf4665537e308010ac288b36c91658b55c6f44171052d95e3f663` | 3,690 | `d4c7657f27fcbdeffb8e3e69e8dcc56c1cb221c449747b32e8254b85d15dc651` |
| `CDIR-2018-10-29-SENATECOMMITTEES-agriculture.htm` | lines [(1, 4), (5, 102)] of the <pre> text | `CDIR-2018-10-29-SENATECOMMITTEES.htm` | 112,122 | `1ff00c09270918a02b0be80f7c07412a340646261d7fdd1ca4be2b39822ee4ca` | 4,486 | `ebd85c2166c6740e9fac659282299f9dba3ac5750540cea3830a7fb1e5827a24` |
| `CDIR-2020-07-22-SENATECOMMITTEES-commerce.htm` | lines [(1, 4), (1188, 1229)] of the <pre> text | `CDIR-2020-07-22-SENATECOMMITTEES.htm` | 118,551 | `e166e024652c5b343a6daed53725ad7aade923fa767fb48700969608c79398bd` | 2,236 | `e5051045e2632b4e5665e73b5fffab56816825a0f8976cbf6e02ba22dddb3167` |
| `CDIR-2014-02-18.mods.xml` | everything before the first constituent relatedItem, the MS-H-3 (Harper) and NY-S-1 (Schumer) constituents whole, closed | `package MODS` | 2,972,239 | `f7786504b935eda4432eb8faf3eba60d2007a82dadb0f565d5fd9653ebd6b0f6` | 13,901 | `4394cd3b1461a4e06b329c428bd05eb9cbf1b2895e963a9ac4fcf0e45fcd9dcb` |

## Reductions, stated exactly

Every reduction is a byte-exact selection of whole lines of the original; nothing kept was rewritten.

- **Granule excerpts** keep the original up to and including its `<pre>` line, the first four lines of its text,
  then the stated line range of its text (line 1 is the first line after `<pre>`), then `</pre></body>` and
  `</html>`. Line numbers inside an excerpt therefore differ from the original's.
- **MODS** keeps everything before the first `relatedItem type="constituent"`, then two constituents whole
  (`CDIR-2014-02-18-MS-H-3`, Gregg Harper; `CDIR-2014-02-18-NY-S-1`, Charles E. Schumer), then `</mods>`.
