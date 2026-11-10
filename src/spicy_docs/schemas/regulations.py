"""The regulations.gov docket, document and comment record types, and the contracts of the tables published from them.

Each :class:`RecordType` pairs an S3 path pattern, Parquet schema, dedup key and extract function; ``RECORD_TYPES`` keys
them by name, and its order drives the default set of data types the pipeline processes.  ``DOCKETS``, ``DOCUMENTS``
and ``COMMENTS`` state the tables the host publishes, each keyed on its dedup key spelled ``value/1``: the extract's
columns in its order, then on documents and comments the host's ``pdf_extraction_results_json``; on comments the
extract's ``subtype`` and ``duplicate_comments``, added later, are appended after that host column.
"""

from json import dumps as json_dumps

from spicy_docs.schemas.base import RecordType
from spicy_docs.schemas.tables import INTEGER, VALUE_KEY, Reference, table_contract

#: ``duplicateComments`` is published as INTEGER (32-bit); the count is never negative.
_COUNT_BOUND = 2**31


def is_count(value: object) -> bool:
    """Whether ``value`` is a count a 32-bit INTEGER column publishes: an int that is not a bool, 0 <= n < 2**31.

    The one spelling of the rule, for the extract and for the Regulations.gov comment validator.
    """
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < _COUNT_BOUND


def _stated_count(value: object) -> int | None:
    """A stated ``duplicateComments`` as published: NULL, or a count (:func:`is_count`).

    Anything else raises rather than reaching a host's integer column, which would coerce "5" to 5, True to 1 and 1.5
    to 1; a reader turns the raise into an unreadable record.
    """
    if value is None:
        return None
    if not is_count(value):
        raise ValueError(f"duplicateComments must be an integer from 0 to 2**31 - 1, not {value!r}")
    return value


#: An attachment's restriction as the record states it, carried under the publisher's own keys and only when stated,
#: so an unrestricted attachment's entry keeps the spelling it always had.
_RESTRICTIONS = ("restrictReasonType", "restrictReason")
#: The rest of an attachment's attributes, carried the same way: under the publisher's own keys, only when stated.
ATTACHMENT_ATTRIBUTES = ("agencyNote", "authors", "docAbstract", "docOrder", "modifyDate", "publication")


def is_attachment_attribute(name: str, value: object) -> bool:
    """Whether ``value`` is a type the attachment attribute ``name`` takes: NULL or text, but a text array for
    ``authors`` and an int that is not a bool for ``docOrder``.

    The one spelling of the rule, for the extract and for the Regulations.gov record validator, which holds a
    document's and a comment's attachments to it alike. A host's typed column would otherwise take 1.5 as 1 and split
    ``"Smith"`` into letters.
    """
    if value is None:
        return True
    if name == "authors":
        return isinstance(value, list) and all(isinstance(author, str) for author in value)
    if name == "docOrder":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, str)


def _comment_attachment(record: dict) -> dict:
    """One attachment the record lists, as listed: a restricted one (``Copyrighted``) offers no file and is kept.

    ``formats`` is NULL where the record states no ``fileFormats`` (every restricted attachment measured: 58 on
    EPA-HQ-OW-2022-0114), and a rendition with no ``fileUrl`` keeps its place with ``url`` NULL. The entry ends with
    the attachment's own ``id`` as ``attachment_id``, then each of :data:`ATTACHMENT_ATTRIBUTES` the record states;
    one of another type raises, and a reader turns the raise into an unreadable record.
    """
    attrs = record.get("attributes", {})
    stated = attrs.get("fileFormats")
    entry = {
        "title": attrs.get("title", ""),
        "formats": None
        if stated is None
        else [{"url": f.get("fileUrl") or None, "format": f.get("format"), "size": f.get("size")} for f in stated],
    }
    entry.update({key: attrs[key] for key in _RESTRICTIONS if attrs.get(key) is not None})
    entry["attachment_id"] = record.get("id")
    for key in ATTACHMENT_ATTRIBUTES:
        value = attrs.get(key)
        if not is_attachment_attribute(key, value):
            raise ValueError(f"attachment {key} has a type the publisher's schema does not give it: {value!r}")
        if value is not None:
            entry[key] = value
    return entry


def _extract_comment(d: dict) -> dict:
    attrs = d.get("data", {}).get("attributes", {})
    # NULL where the record states no ``included`` set, ``[]`` where it states one with no attachment.
    included = d.get("included")
    attachments = (
        None if included is None else [_comment_attachment(inc) for inc in included if inc.get("type") == "attachments"]
    )

    return {
        "comment_id": d.get("data", {}).get("id"),
        "docket_id": (v.strip('"') if (v := attrs.get("docketId")) else v),
        "comment_on_document_id": attrs.get("commentOnDocumentId"),
        "comment_on_object_id": attrs.get("commentOn"),
        "original_document_id": attrs.get("originalDocumentId"),
        "comment_reference_values_json": json_dumps(
            {key: attrs[key] for key in ("commentOnDocumentId", "commentOn", "originalDocumentId") if key in attrs}
        ),
        "agency_code": attrs.get("agencyId"),
        "first_name": attrs.get("firstName"),
        "last_name": attrs.get("lastName"),
        "organization": attrs.get("organization"),
        "category": attrs.get("category"),
        "title": attrs.get("title"),
        "comment": attrs.get("comment"),
        "document_type": attrs.get("documentType"),
        "posted_date": attrs.get("postedDate"),
        "modify_date": attrs.get("modifyDate"),
        "receive_date": attrs.get("receiveDate"),
        "attachments_json": None if attachments is None else json_dumps(attachments),
        # Left None here; filled downstream. The run-pipeline ETL (which stays in
        # spicy-regs) fills it inline from Mirrulations' pre-extracted text
        # (transforms.EnrichCommentText), with the PDF text-extraction step
        # (spicy_regs.enrich_pdf) as the backfill for attachments not yet
        # extracted upstream.
        "text_content": None,
        "text_extraction_status": None,
        # Appended (docs/tables.md): as stated, so NULL means the record did not state it and 0 a stated zero.
        "subtype": attrs.get("subtype"),
        "duplicate_comments": _stated_count(attrs.get("duplicateComments")),
    }


def _extract_document(d: dict, *, attachment_records_json: str | None = None) -> dict:
    """``attachment_records_json`` is the caller's already-validated value, NULL when no relationship was read.

    Validation stays in ``sources``: ``sources.regulations_gov.attachment_records.attachment_records_json`` checks a
    read ``AttachmentRelationship`` against this document and returns the string passed here, so this layer imports
    nothing from ``sources``.
    """
    attrs = d.get("data", {}).get("attributes", {})

    # Each fileFormats entry is one downloadable rendition of the document
    # (e.g. content.pdf), carrying its own URL, format, and byte size. Keep the
    # full list — the single file_url below is retained for backward compat.
    attachments = [
        {"url": f["fileUrl"], "format": f.get("format"), "size": f.get("size")}
        for f in attrs.get("fileFormats") or []
        if f.get("fileUrl")
    ]

    return {
        "document_id": d.get("data", {}).get("id"),
        "docket_id": (v.strip('"') if (v := attrs.get("docketId")) else v),
        "agency_code": attrs.get("agencyId"),
        "title": attrs.get("title"),
        "document_type": attrs.get("documentType"),
        "posted_date": attrs.get("postedDate"),
        "modify_date": attrs.get("modifyDate"),
        "comment_start_date": attrs.get("commentStartDate"),
        "comment_end_date": attrs.get("commentEndDate"),
        "file_url": attachments[0]["url"] if attachments else None,
        "attachments_json": json_dumps(attachments) if attachments else None,
        "attachment_records_json": attachment_records_json,
        "fr_doc_num": attrs.get("frDocNum"),
        "withdrawn": attrs.get("withdrawn"),
        "reason_withdrawn": attrs.get("reasonWithdrawn"),
        "additional_rins": (json_dumps(rins) if (rins := attrs.get("additionalRins")) else None),
        # Populated out-of-band by the PDF text-extraction step
        # (spicy_regs.enrich_pdf, which stays in spicy-regs); the raw JSON has
        # no text layer.
        "text_content": None,
        "text_extraction_status": None,
    }


DOCKET = RecordType(
    name="dockets",
    path_pattern="/docket/",
    schema={
        "docket_id": str,
        "agency_code": str,
        "title": str,
        "docket_type": str,
        "modify_date": str,
        "abstract": str,
        "rin": str,
    },
    dedup_key="docket_id",
    extract=lambda d: {
        "docket_id": (v.strip('"') if (v := d.get("data", {}).get("id")) else v),
        "agency_code": d.get("data", {}).get("attributes", {}).get("agencyId"),
        "title": d.get("data", {}).get("attributes", {}).get("title"),
        "docket_type": d.get("data", {}).get("attributes", {}).get("docketType"),
        "modify_date": d.get("data", {}).get("attributes", {}).get("modifyDate"),
        "abstract": d.get("data", {}).get("attributes", {}).get("dkAbstract"),
        "rin": d.get("data", {}).get("attributes", {}).get("rin"),
    },
)


DOCUMENT = RecordType(
    name="documents",
    path_pattern="/documents/",
    schema={
        "document_id": str,
        "docket_id": str,
        "agency_code": str,
        "title": str,
        "document_type": str,
        "posted_date": str,
        "modify_date": str,
        "comment_start_date": str,
        "comment_end_date": str,
        "file_url": str,
        "attachments_json": str,
        "attachment_records_json": str,
        "fr_doc_num": str,
        "withdrawn": str,
        "reason_withdrawn": str,
        "additional_rins": str,
        # Text extracted from the document's PDF rendition, plus the outcome
        # of that extraction ("ok"/"empty"/"encrypted"/"error"/None if not yet run).
        "text_content": str,
        "text_extraction_status": str,
    },
    dedup_key="document_id",
    extract=_extract_document,
)


COMMENT = RecordType(
    name="comments",
    path_pattern="/comments/",
    schema={
        "comment_id": str,
        "docket_id": str,
        "comment_on_document_id": str,
        "comment_on_object_id": str,
        "original_document_id": str,
        "comment_reference_values_json": str,
        "agency_code": str,
        "first_name": str,
        "last_name": str,
        "organization": str,
        "category": str,
        "title": str,
        "comment": str,
        "document_type": str,
        "posted_date": str,
        "modify_date": str,
        "receive_date": str,
        "attachments_json": str,
        # Text extracted from the comment's PDF attachment(s), plus the outcome
        # ("ok"/"empty"/"encrypted"/"error"/None if not yet run).
        "text_content": str,
        "text_extraction_status": str,
        "subtype": str,
        "duplicate_comments": int,
    },
    dedup_key="comment_id",
    extract=_extract_comment,
)


# Registry keyed by record-type name. Order matters: it drives the default
# set of data types the pipeline processes.
RECORD_TYPES: dict[str, RecordType] = {
    "dockets": DOCKET,
    "documents": DOCUMENT,
    "comments": COMMENT,
}


# The published tables.  Each key is the publisher's own id, which DocSpec
# decision 0004 keeps as the identity even for a document filed under two
# agencies.  ``modify_date`` versions only the publisher's fields: the host's
# text columns change without it (``docs/tables.md``).
DOCKETS = table_contract(
    "dockets",
    grain="One row per Regulations.gov docket, the folder an agency opens for one rulemaking or other action.",
    identity=(DOCKET.dedup_key,),
    version_column="modify_date",
    key_spelling=VALUE_KEY,
    columns={
        "docket_id": "The publisher's docket id, such as `ACF-2007-0125`.",
        "agency_code": "The publisher's code for the agency that owns the docket (`agencyId`).",
        "title": "The docket's title as the publisher states it.",
        "docket_type": "The publisher's docket category: `Rulemaking` or `Nonrulemaking`.",
        "modify_date": "When the publisher last modified the docket, an ISO 8601 UTC instant that sorts as it reads.",
        "abstract": "The agency's summary of the docket (`dkAbstract`), often NULL.",
        "rin": "The Regulation Identifier Number the publisher ties the docket to, often NULL or `Not Assigned`.",
    },
)

DOCUMENTS = table_contract(
    "documents",
    references=(Reference(("docket_id",), "dockets", ("docket_id",)),),
    grain="One row per document an agency posted on Regulations.gov: a rule, notice or supporting material.",
    identity=(DOCUMENT.dedup_key,),
    version_column="modify_date",
    key_spelling=VALUE_KEY,
    columns={
        "document_id": "The publisher's document id, usually its docket id and a sequence (`FAA-2016-6907-0001`).",
        "docket_id": "The docket the publisher files the document under (`docketId`); NULL when it names none.",
        "agency_code": "The publisher's code for the posting agency (`agencyId`).",
        "title": "The document's title as the publisher states it.",
        "document_type": (
            "The publisher's category: `Rule`, `Proposed Rule`, `Notice`, `Supporting & Related Material`, `Other` "
            "or `Public Submission`."
        ),
        "posted_date": "When the document was posted, an ISO 8601 UTC instant kept as stated, year 0000 included.",
        "modify_date": "When the publisher last modified the document, an ISO 8601 UTC instant.",
        "comment_start_date": "When the comment period this document opens begins; NULL when it opens none.",
        "comment_end_date": (
            "When that period closes, almost always 23:59:59 Eastern spelled in UTC, so its UTC date is the day after "
            "the deadline."
        ),
        "file_url": "The first rendition the publisher lists, kept for older readers; `attachments_json` has them all.",
        "attachments_json": (
            "Every rendition the publisher lists, a JSON array of `url`, `format` and `size` objects in its order; "
            "NULL when it lists none."
        ),
        "attachment_records_json": "Literal records from an explicitly read document attachment relationship; NULL means unread, [] means read empty. Restrictions and alternative file formats remain native.",
        "fr_doc_num": "The Federal Register document number the publisher states (`frDocNum`), often NULL.",
        "withdrawn": "The publisher's withdrawal flag, `true` or `false`; NULL when the record states none.",
        "reason_withdrawn": "The publisher's reason for a withdrawal, spelled as stated; NULL when it states none.",
        "additional_rins": "Further Regulation Identifier Numbers the publisher lists, a JSON array; NULL when none.",
        "text_content": "Text the host extracted from the document's PDF renditions; NULL until one produced text.",
        "text_extraction_status": "The outcome of the host's PDF extraction, in its vocabulary; NULL before one.",
        "pdf_extraction_results_json": (
            "The host's latest PDF attempt, a JSON array with each selected URL's outcome and the SHA-256 of the "
            "bytes read; NULL when none is recorded."
        ),
    },
)

COMMENTS = table_contract(
    "comments",
    references=(Reference(("docket_id",), "dockets", ("docket_id",)),),
    grain="One row per public comment posted on Regulations.gov.",
    identity=(COMMENT.dedup_key,),
    version_column="modify_date",
    key_spelling=VALUE_KEY,
    types={"duplicate_comments": INTEGER},
    columns={
        "comment_id": "The publisher's comment id, usually its docket id and a sequence (`APHIS-2004-0018-0031`).",
        "docket_id": "The docket the publisher files the comment under (`docketId`); NULL when it names none.",
        "comment_on_document_id": (
            "The explicit parent document ID (`commentOnDocumentId`), independently nullable from the docket."
        ),
        "comment_on_object_id": "Literal `commentOn` object reference; not the public document ID namespace.",
        "original_document_id": "Literal `originalDocumentId`; unresolved legacy source reference, not a current key.",
        "comment_reference_values_json": (
            "Only present native reference fields as a JSON object, preserving null and empty values. "
            "An empty object means read with no fields; SQL NULL means not retained by an older projection."
        ),
        "agency_code": "The publisher's code for the agency that received the comment (`agencyId`).",
        "first_name": "The submitter's first name, when given.",
        "last_name": "The submitter's last name, when given.",
        "organization": "The organization the submitter names, when given.",
        "category": "The submitter category the publisher assigns, often NULL.",
        "title": "The comment's title as the publisher states it.",
        "comment": "The comment's body as the publisher states it, markup included.",
        "document_type": "The publisher's category, `Public Submission` for almost every comment.",
        "posted_date": "When the comment was posted, an ISO 8601 UTC instant.",
        "modify_date": "When the publisher last modified the comment, an ISO 8601 UTC instant.",
        "receive_date": "When the agency received the comment, an ISO 8601 UTC instant.",
        "attachments_json": (
            "Every attachment the record lists, in its order, as a JSON array of objects: `title`, `formats` (each "
            "rendition's `url`, `format` and `size`; `url` NULL where the record gives no fileUrl, `formats` NULL "
            "where it states no fileFormats) and, only where stated, `restrictReasonType` and `restrictReason`: a "
            "Copyrighted attachment offers no file but is listed. Then `attachment_id`, the attachment's own `id`, "
            "and, only where stated and under the publisher's keys, `agencyNote`, `authors` (a text array), "
            "`docAbstract`, `docOrder` (an integer), `modifyDate` and `publication`.  NULL where the record states "
            "no attachment set, `[]` where it states an empty one.  A row read before spicy-docs 0.85.0 lacks "
            "`attachment_id` and those six, and one read before 2026-10-03 lacks the attachments with no file (58 on "
            "16 records of EPA-HQ-OW-2022-0114) and is NULL where only those were listed, until re-read."
        ),
        "text_content": (
            "Text of the attachments, from Mirrulations' own extraction where it has one, else the host's PDF step; "
            "NULL when neither produced text."
        ),
        "text_extraction_status": (
            "Where `text_content` came from: `derived` for Mirrulations' extraction, else the outcome of the host's "
            "PDF step in its vocabulary; NULL before either."
        ),
        "pdf_extraction_results_json": (
            "Provenance of `text_content` as JSON: for `derived` text the Mirrulations objects it was read from, else "
            "the host's latest PDF attempts; NULL when neither is recorded."
        ),
        "subtype": (
            "The agency's own class for the submission (`subtype`), spelled as stated. It is agency-specific: a "
            "submitter class such as a mass-mail campaign or an organization at EPA, a generic label at many agencies. "
            "NULL when the record states none or the host has not read it."
        ),
        "duplicate_comments": (
            "How many received submissions the agency says this posted record stands for (`duplicateComments`), as "
            "stated. Agencies that do not count state 0; EPA states 1 for a single comment and the campaign's size on "
            "a mass-mail record. NULL when the record states none or the host has not read it."
        ),
    },
)
