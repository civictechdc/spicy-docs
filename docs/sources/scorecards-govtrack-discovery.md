# GovTrack scorecard publisher discovery

`spicy_docs.sources.scorecards.govtrack_discovery` reads publisher metadata
from a caller-selected immutable commit of
[GovTrack's advocacy organization scorecards repository](https://github.com/govtrack/advocacy-organization-scorecards).
Its output is a discovery lead with original publisher links. It does not read
ratings into records or establish that a publisher currently offers a scorecard.

`GovTrackDiscoveryAcquirer.acquire(commit=..., retain=...)` resolves the commit's
root tree through the GitHub commit API, requires a complete tree listing, then
captures every direct `scorecards/*.yaml` entry. `retain(key, response)` receives
successful captures for private storage. Exceptions abort acquisition; an empty
or incomplete tree never becomes an empty successful result. Shared transport
aborts on `401`/`403`, bounds requests and bytes, and retries transient failures
within its request budget. Refusal exceptions retain the shared transport's
available evidence; callers must not publish exception bodies or messages.

The defaults bound each body to 2 MiB and membership to 128 files. The request
budget includes the commit and tree reads. Nested paths, symlinks, changed entry
shapes, unknown metadata fields and redirected captures refuse. Each raw file
must match its tree-declared byte size and Git blob SHA-1. SHA-256 additionally
identifies the captured body and the parsed metadata prefix.

`parse_retained(captures, commit=...)` repeats the checks without network access.
Its mapping must contain `commit`, `tree`, and exactly the tree-listed file paths.
It returns immutable `DiscoveryLead` values; `to_dict()` gives JSON-ready metadata.
Install the existing `acquisition` and `yaml` extras for the live reader.

## Mixed YAML and CSV

The upstream files place YAML metadata before a column-zero `...` marker and
member ratings in a CSV tail. The reader decodes only the YAML prefix through
SpicyDocs' bounded YAML loader. It rejects duplicate keys, YAML aliases and
ambiguous fields. The CSV tail is never decoded, parsed or emitted. Whole-file
bytes are still required privately to verify the Git blob hash.

The reader preserves `name`, `abbrev`, `homepage`, `link`, `updated`, `based-on`
and `type` as source text, alongside the commit, path, blob hash, capture hash,
metadata hash, metadata line boundary and observation time. `discovery_id` is
based on the repository path, so changing ratings or observation dates does not
change that identity. A repository rename requires downstream alias review.

The [pinned upstream README](https://github.com/govtrack/advocacy-organization-scorecards/blob/fa63a2b5326edd4b8835386082c2317627f058ce/README.md)
describes `updated` as either publication or import time. Consequently it remains
`updated_text`; it is never a publisher publication or verification timestamp.
The supplied original links remain unverified, unfetched discovery metadata.

## Rights and downstream use

The pinned repository tree contains no license grant. This implementation does
not copy its `lint.py`, redistribute its mixed files, or import secondary ratings.
Tests use synthetic inputs. Keep capture bodies in private retained storage;
publish only necessary discovery metadata and hashes after the caller's review.
No redistribution right for an original publisher's scorecard follows from its
presence in this directory.

SpicyRegs owns census reconciliation, alias decisions and import timestamps.
Discovery does not update source support status or the scorecard publication
family. See its `docs/scorecard-discovery.md` for the retained replay commands.
