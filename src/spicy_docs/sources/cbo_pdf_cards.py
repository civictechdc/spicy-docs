"""CBO PDF card observations using maintained text/structured extraction backends.

Qualification remains incomplete: see docs/research/cbo-pdf-qualification-2026-11-13.md.
The bounded retained-pair comparison does not select a production PDF backend or
replace the owner's complete native, rendered and model parity requirements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from spicy_docs.schemas.cbo_estimate_cards import CBO_ESTIMATE_CARD_SCHEMA
from spicy_docs.sources.cbo import (
    CboEstimateCard,
    CboSourceError,
    bill_month_document_paths,
    card_row,
    validate_card,
)

PRIMARY_LINK_RULE = "verified-publication-page-primary-pdf-link/1"
FEED_CONTENT_CORROBORATED_RULE = "verified-feed-pdf-content-match/1"
QUALIFIED_IDENTITY_RULES = frozenset({PRIMARY_LINK_RULE, FEED_CONTENT_CORROBORATED_RULE})
_DATE_LINE = re.compile(r"(?:Revised )?([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})(?: \(Revised\))?")


@dataclass(frozen=True)
class PdfIdentity:
    publication_id: str
    pdf_url: str
    page_source_sha256: str
    page_source_locator: str
    rule: str = PRIMARY_LINK_RULE


def _normalize_corroboration_text(text: str | None) -> str:
    if not text:
        return ""
    cleaned = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(cleaned.split()).casefold()


def identity_from_page(card, *, pdf_url, source_sha256, source_locator):
    """Require CBO's primary "View Document" link; supporting PDF links are not estimates."""
    parts = urlsplit(pdf_url)
    if (
        parts.scheme != "https"
        or parts.hostname != "www.cbo.gov"
        or parts.query
        or parts.fragment
        or parts.path not in card.estimate_documents
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", source_sha256)
        or not source_locator
    ):
        raise CboSourceError(
            "PDF identity requires the verified publication page's primary View Document link and original pin"
        )
    return PdfIdentity(card.publication_id, pdf_url, source_sha256, source_locator)


def identity_from_feed_pdf(item, feed_bills, *, pdf_url, pdf_text, source_sha256, source_locator):
    """Corroborate a PDF-only original against a unique CBO feed entry using its printed page content.

    CBO estimate PDFs never embed their own publication_id. When no archived
    /publication/<id> page exists, a filename-only bill/month match is refused;
    identity requires ALL of: a unique bill entry in that Congress's feed,
    the matching bill/month PDF path, a valid CBO cost-estimate card on page 1,
    and exact printed date, title, and committee/stage subtitle matches.
    """
    parts = urlsplit(pdf_url)
    if (
        parts.scheme != "https"
        or parts.hostname != "www.cbo.gov"
        or parts.query
        or parts.fragment
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", source_sha256)
        or not source_locator
    ):
        raise CboSourceError("PDF-only identity requires a canonical cbo.gov PDF URL and verified original pin")
    bills = feed_bills.by_publication().get(item.publication_id, ())
    if len(bills) != 1:
        raise CboSourceError("PDF-only feed corroboration requires exactly one bill identity on the feed item")
    bill = bills[0]
    bill_pubs = next((entry.publication_ids for entry in feed_bills.bills if entry.identity == bill), ())
    if bill_pubs != (item.publication_id,):
        raise CboSourceError("PDF-only feed corroboration refuses bills with multiple estimates in the Congress feed")
    if parts.path not in bill_month_document_paths(item, bills):
        raise CboSourceError("PDF URL does not match the feed item's bill/month document path")
    candidate = PdfIdentity(
        item.publication_id,
        pdf_url,
        source_sha256,
        source_locator,
        rule=FEED_CONTENT_CORROBORATED_RULE,
    )
    card = parse_pdf_card_text(pdf_text, identity=candidate)
    lines = [line.strip() for line in pdf_text.splitlines() if line.strip()]
    date_match = next((m for line in lines if (m := _DATE_LINE.fullmatch(line)) is not None), None)
    try:
        feed_dt = parsedate_to_datetime(item.date)
    except (TypeError, ValueError) as error:
        raise CboSourceError("CBO feed item Date is not parseable for PDF corroboration") from error
    expected_date = f"{feed_dt.strftime('%B')} {feed_dt.day}, {feed_dt.year}"
    if date_match is None or date_match[1] != expected_date:
        raise CboSourceError("PDF printed publication date does not match the CBO feed item Date")
    if _normalize_corroboration_text(card.title) != _normalize_corroboration_text(item.title):
        raise CboSourceError("PDF printed heading does not match the CBO feed item Title")
    if not item.description or not card.subtitle:
        raise CboSourceError("PDF-only feed corroboration requires both feed Description and PDF subtitle")
    if _normalize_corroboration_text(card.subtitle) != _normalize_corroboration_text(item.description):
        raise CboSourceError("PDF printed subtitle does not match the CBO feed item Description")
    return candidate


_MEASURES = {
    "direct_spending_outlays": r"Direct Spending \(Outlays\)",
    "revenues": r"Revenues",
    "increase_or_decrease_in_the_deficit": r"Increase or Decrease \(-\) in the Deficit",
    "spending_subject_to_appropriation_outlays": r"Spending Subject to Appropriation \(Outlays\)",
}
_QUESTIONS = {
    "increase_net_spending": r"Increases net direct spending in any of the four consecutive 10-year periods beginning in [0-9]{4}\?",
    "pay_go": r"Statutory pay-as-you-go procedures apply\?",
    "increase_budget_deficits": r"Increases on-budget deficits in any of the four consecutive 10-year periods beginning in [0-9]{4}\?",
    "mandate_effect_intergovernmental": r"Contains intergovernmental mandate\?",
    "mandate_effect_private_sector": r"Contains private-sector mandate\?",
}
_CELL = r"(?:-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\*|[Nn]ot estimated|a)"


def parse_pdf_card_text(text, *, identity: PdfIdentity):
    """Strictly read the observed first-page layout; unknown cells refuse.

    Input is a maintained backend's observation, not publisher bytes. Caller
    retains that observation, its method and the original page separately.
    """
    if not isinstance(identity, PdfIdentity) or identity.rule not in QUALIFIED_IDENTITY_RULES:
        raise CboSourceError("PDF-only bill/month candidates have unresolved publication identity")
    flat = " ".join(text.split())
    unit = re.search(r"By Fiscal Year, (Millions|Billions) of Dollars\s+", flat)
    if unit is None or "Congressional Budget Office" not in flat or not re.search(r"(?:Cost|Dynamic) Estimate", flat):
        raise CboSourceError("PDF page does not state the expected CBO card and source unit")
    source_unit = "billions-usd" if unit[1] == "Billions" else "millions-usd"
    body = flat[unit.end() :]
    periods = re.match(r"([0-9]{4}(?:-[0-9]{4})?)\s+([0-9]{4}(?:-[0-9]{4})?)\s+([0-9]{4}(?:-[0-9]{4})?)\s+", body)
    if periods is None:
        raise CboSourceError("PDF card does not state three positional fiscal window headings")
    question_ends = [match.end() for label in _QUESTIONS.values() if (match := re.search(label, body))]
    table_end = max(question_ends, default=len(body))
    matches = sorted(
        (match.start(), match.end(), name, kind)
        for kind, labels in (("measure", _MEASURES), ("question", _QUESTIONS))
        for name, label in labels.items()
        for match in re.finditer(label, body)
        if match.start() < table_end
    )
    measures, answers, reported = {}, {}, []
    tail = ""
    for position, (start, end, name, kind) in enumerate(matches):
        if name in measures or name in answers:
            raise CboSourceError("PDF first page repeats a card label")
        stop = matches[position + 1][0] if position + 1 < len(matches) else len(body)
        value = body[end:stop].strip()
        if kind == "measure":
            cells = re.fullmatch(rf"({_CELL})\s+({_CELL})\s+({_CELL})", value)
            if cells is None:
                raise CboSourceError(f"PDF card has unread or extra cells for {name}")
            measures[name] = cells.groups()
            reported.append(
                {"source_field": name, "label": body[start:end], "source_unit": source_unit, "literals": cells.groups()}
            )
        else:
            # The last answer is followed by footnotes and explanatory prose.
            answer = re.match(
                r"(No|Yes(?:,\s*(?:Over Threshold|Under Threshold|Cannot Determine Costs))?|Excluded from UMRA|[<>] \$[0-9.]+ billion|\*|a|n\.a\.)(?=\s|$)",
                value,
            )
            if answer is None:
                raise CboSourceError(f"PDF card has an unread answer for {name}")
            answers[name] = answer[1]
            if position == len(matches) - 1:
                tail = value[answer.end() :].strip()
            elif value[answer.end() :].strip() not in {"", "Mandate Effects"}:
                raise CboSourceError(f"PDF card has extra answer content for {name}")
    if not measures or set(answers) != set(_QUESTIONS):
        raise CboSourceError("PDF card labels are incomplete")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # The publisher's date precedes bill and reconciliation headings alike.
    date_index = next(
        (
            index
            for index, line in enumerate(lines)
            if re.fullmatch(r"(?:Revised )?[A-Z][a-z]+ [0-9]{1,2}, [0-9]{4}(?: \(Revised\))?", line)
        ),
        None,
    )
    if date_index is None:
        raise CboSourceError("PDF estimate heading is unread")
    unit_index = next(
        index
        for index, line in enumerate(lines)
        if re.search(r"By Fiscal Year, (?:Millions|Billions) of Dollars", line)
    )
    header = [line for line in lines[date_index + 1 : unit_index] if line != "At a Glance"]
    if not header:
        raise CboSourceError("PDF estimate heading is unread")
    context_index = next((index for index, line in enumerate(header) if line.startswith("As ")), len(header))
    heading = " ".join(header[:context_index])
    subtitle = " ".join(header[context_index:]) or None
    footnotes = tuple(line for line in lines if line.startswith("* =") or "table applies to each bill" in line.lower())
    card = CboEstimateCard(
        identity.publication_id,
        heading,
        subtitle,
        periods.groups(),
        measures,
        answers,
        footnotes,
        (urlsplit(identity.pdf_url).path,),
        markup="pdf-first-page",
        source_unit=source_unit,
        reported_measures=tuple(reported),
        # Keep the complete first-page tail, including wrapped legends, limits,
        # uncertainty and explanatory prose. No unprinted context is inferred.
        notes=(tail,) if tail else (),
        estimate_documents=(urlsplit(identity.pdf_url).path,),
    )
    card_row(card, card_source="pdf-native")
    return card


def read_native_pdf_card(payload, *, identity, reader=None):
    """Read one original page through the existing PyMuPDF backend; retain the returned observation."""
    from spicy_docs.extraction.pages import DefaultReader

    with (reader or DefaultReader()).open(payload, "application/pdf") as document:
        observation = document.page(1).native()
    card = parse_pdf_card_text(observation.text, identity=identity)
    return card, observation


def structured_pdf_reader(client, *, model, identity, generation=None):
    """Configure the existing injectable structured interface with the same card schema."""
    from spicy_docs.extraction.gemini import Gemini
    from spicy_docs.extraction.prompts import CBO_ESTIMATE_CARD

    return Gemini(
        client,
        model=model,
        mode="structured",
        generation=generation,
        prompt=CBO_ESTIMATE_CARD + "\nVerified publication_id: " + identity.publication_id,
        outcome_schema=CBO_ESTIMATE_CARD_SCHEMA,
    )


def structured_card_observation(recognizer, image, *, identity, page_number=1, **provenance):
    """Return the retained conversation and validated observation; never claim model accuracy."""
    import hashlib
    import json

    if type(page_number) is not int or page_number < 1:
        raise ValueError("PDF page_number must be one-based")
    observation = recognizer.recognize(image)
    row = dict(observation.raw["outcome"])
    if row["publication_id"] != identity.publication_id:
        raise CboSourceError("Model card publication identity differs from the pinned page/PDF association")
    request = observation.raw["calls"][0]["request"]
    request_id = (
        provenance.pop("request_id", None)
        or "sha256:" + hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    )
    row.update(
        provenance,
        card_source="pdf-llm",
        page_number=page_number,
        identity_rule=identity.rule,
        extraction_method="structured",
        model_id=recognizer.model,
        request_id=request_id,
        pdf_urls=[identity.pdf_url],
    )
    validate_card(row)
    return row, observation
