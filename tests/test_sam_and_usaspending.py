"""SAM.gov and USAspending list routes: placeholder credentials dropped, POST pages recorded.

SAM.gov caps a walk at the first 10,000 records while every reachable page still advertises a continuation past the
cap, so ``entities`` refuses on the first page rather than walking into the publisher's ``400``."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from spicy_docs.reading.paged_json import PagedJsonBudget, PagedJsonSourceError
from spicy_docs.sources.sam import (
    MAX_REACHABLE_RECORDS,
    SAM,
    SamEntitiesReader,
    entities_url,
    reachable_records,
    windowed_entities,
)
from spicy_docs.sources.usaspending import (
    MONTHLY_FILES_URL,
    RECIPIENTS_URL,
    USASPENDING,
    UsaspendingMonthlyFilesReader,
    UsaspendingRecipientsReader,
    monthly_files_request,
    recipients_request,
    validate_monthly_files_capture,
)
from spicy_docs.transport import retry
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "listings"
SAM_PAGE = (FIXTURES / "sam-entities-p1.json").read_bytes()
USA_PAGE = (FIXTURES / "usaspending-recipient-p1.json").read_bytes()
BUDGET = PagedJsonBudget(3, 256 * 1024, 7, 0)
KEY = "SAMkey0123456789abcdef"


def monthly_row(**changes):
    return {
        "agency_name": "All",
        "agency_acronym": None,
        "file_name": "native.zip",
        "fiscal_year": 2026,
        "type": "contracts",
        "updated_date": "publisher spelling",
        "url": "https://files.usaspending.gov/native.zip",
        "unknown": 9007199254740993,
        **changes,
    }


def test_monthly_files_one_post_no_archive_fetch_and_exact_numbers():
    from spicy_docs.reading.paged_json import encode_body

    transport = Transport(json.dumps({"monthly_files": [monthly_row()]}).encode())
    _, body = monthly_files_request(agency="all", fiscal_year=2026, type="contracts")
    with UsaspendingMonthlyFilesReader(budget=PagedJsonBudget(1, 256 * 1024, 7, 0), transport=transport) as reader:
        capture = reader.monthly_files(body)
    assert len(transport.calls) == 1
    request = transport.calls[0]
    assert str(request.url) == MONTHLY_FILES_URL and request.method == "POST"
    assert request.content == capture.request_body == encode_body(body)
    assert request.headers["content-type"] == "application/json"
    assert validate_monthly_files_capture(capture, body)["monthly_files"][0]["unknown"] == 9007199254740993


@pytest.mark.parametrize(
    "change",
    [{"agency": True}, {"agency": "050"}, {"agency": 0}, {"fiscal_year": True}, {"fiscal_year": 1.5}, {"type": "all"}],
)
def test_monthly_files_request_refuses_ambiguous_selection(change):
    with pytest.raises(PagedJsonSourceError):
        monthly_files_request(**({"agency": "all", "fiscal_year": 2026, "type": "contracts"} | change))


@pytest.mark.parametrize(
    "payload",
    [
        b"{}",
        b'{"monthly_files":[],"monthly_files":[]}',
        b'{"monthly_files":[],"next":"x"}',
        b'{"monthly_files":[],"unknown":0.1}',
        b'{"monthly_files":{}}',
        b'{"monthly_files":[null]}',
        json.dumps({"monthly_files": [monthly_row(), monthly_row()]}).encode(),
        json.dumps({"monthly_files": [monthly_row(fiscal_year=True)]}).encode(),
        json.dumps({"monthly_files": [monthly_row(fiscal_year="2026")]}).encode(),
        json.dumps({"monthly_files": [{k: v for k, v in monthly_row().items() if k != "fiscal_year"}]}).encode(),
        json.dumps({"monthly_files": [monthly_row(fiscal_year=2025)]}).encode(),
        json.dumps({"monthly_files": [monthly_row(type="assistance")]}).encode(),
        json.dumps({"monthly_files": [monthly_row(url="https://files.usaspending.gov/?api_key=secret")]}).encode(),
        b'{"monthly_files":[],"unknown":' + b"9" * 5000 + b"}",
    ],
)
def test_monthly_files_invalid_page_keeps_capture(payload):
    from spicy_docs.transport.captured import attached_capture

    transport = Transport(payload)
    with (
        UsaspendingMonthlyFilesReader(budget=PagedJsonBudget(1, 256 * 1024, 7, 0), transport=transport) as reader,
        pytest.raises(ValueError) as raised,
    ):
        reader.monthly_files({"agency": "all", "fiscal_year": 2026, "type": "contracts"})
    assert attached_capture(raised.value).body == payload
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "field", ["hasNext", "has_next", "next_page", "next_url", "continuation_token", "continuationToken"]
)
def test_monthly_files_undocumented_continuation_cannot_look_terminal(field):
    transport = Transport(json.dumps({"monthly_files": [], field: True}).encode())
    with (
        UsaspendingMonthlyFilesReader(budget=PagedJsonBudget(1, 256 * 1024, 7, 0), transport=transport) as reader,
        pytest.raises(PagedJsonSourceError, match="undocumented pagination"),
    ):
        reader.monthly_files({"agency": "all", "fiscal_year": 2026, "type": "contracts"})
    assert len(transport.calls) == 1


@pytest.mark.parametrize("status", [401, 403, 404, 410, 502])
def test_monthly_files_http_refusals_are_not_empty_inventory(status):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(status, stream=httpx.ByteStream(b"{}"), headers={"content-type": "application/json"})
    )
    with (
        UsaspendingMonthlyFilesReader(budget=PagedJsonBudget(1, 256 * 1024, 7, 0), transport=transport) as reader,
        pytest.raises((ValueError, CredentialRefusedError, httpx.HTTPStatusError)),
    ):
        reader.monthly_files({"agency": "all", "fiscal_year": 2026, "type": "contracts"})


def test_monthly_files_budget_media_redirect_and_byte_refusals():
    for budget in (
        PagedJsonBudget(2, 1024, 7, 0),
        PagedJsonBudget(1, 256 * 1024 + 1, 7, 0),
        PagedJsonBudget(1, 1024, 31, 0),
    ):
        with pytest.raises(ValueError):
            UsaspendingMonthlyFilesReader(budget=budget)
    for response in (
        httpx.Response(200, stream=httpx.ByteStream(b'{"monthly_files":[]}'), headers={"content-type": "text/html"}),
        httpx.Response(302, stream=httpx.ByteStream(b""), headers={"location": "https://foreign.test/list"}),
        httpx.Response(200, stream=httpx.ByteStream(b" " * 1025), headers={"content-type": "application/json"}),
    ):
        with (
            UsaspendingMonthlyFilesReader(
                budget=PagedJsonBudget(1, 1024, 7, 0),
                transport=httpx.MockTransport(lambda _, response=response: response),
            ) as reader,
            pytest.raises(ValueError),
        ):
            reader.monthly_files({"agency": "all", "fiscal_year": 2026, "type": "contracts"})


class Transport(httpx.MockTransport):
    def __init__(self, *bodies):
        self.bodies = iter(bodies)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return httpx.Response(
            200, stream=httpx.ByteStream(next(self.bodies)), headers={"content-type": "application/json"}
        )


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)


def test_sam_family_and_url():
    assert SAM.requires_credential and SAM.credential_header == "X-Api-Key" and "api_key" in SAM.drop_query_names
    assert (
        entities_url(size=2) == "https://api.sam.gov/entity-information/v4/entities?registrationStatus=A&size=2&page=0"
    )
    assert entities_url(
        registration_status=None, registered_from=date(2025, 1, 1), registered_to=date(2025, 12, 31)
    ) == ("https://api.sam.gov/entity-information/v4/entities?registrationDate=[01/01/2025,12/31/2025]&size=10&page=0")
    for kwargs in (
        {"registration_status": "X"},
        {"size": 11},
        {"page": -1},
        {"registered_from": date(2025, 1, 1)},
        {"registered_from": date(2025, 2, 1), "registered_to": date(2025, 1, 1)},
    ):
        with pytest.raises(PagedJsonSourceError):
            entities_url(**kwargs)


def test_sam_pinned_page_drops_the_placeholder_and_keeps_the_key_in_the_header():
    transport = Transport(SAM_PAGE)
    with SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=transport) as source:
        page = source.page(entities_url(size=2), records_key="entityData")
    assert page.declared_count == 790124 and len(page.records) == 2
    assert page.next_url == "https://api.sam.gov/entity-information/v4/entities?registrationStatus=A&size=2&page=1"
    assert b"REPLACE_WITH_API_KEY" in page.capture.body
    assert page.records[0]["entityRegistration"]["ueiSAM"]
    assert transport.calls[0].headers["x-api-key"] == KEY and "api_key" not in str(transport.calls[0].url)
    with pytest.raises(ValueError, match="requires an explicit API key"):
        SamEntitiesReader(budget=BUDGET, api_key=None, transport=transport)


def test_reachable_records_counts_whole_pages_within_the_publishers_cap():
    assert MAX_REACHABLE_RECORDS == 10_000
    # The publisher refuses once (page + 1) * size passes the cap: at size 10 page
    # 999 served and page 1000 did not; at size 7 page 1427 served and page 1428 did not.
    assert reachable_records(10) == 10_000 and reachable_records(1) == 10_000
    assert reachable_records(7) == 9_996 and reachable_records(3) == 9_999
    for size in (0, -1, True, 2.0, "10"):
        with pytest.raises(PagedJsonSourceError, match="size must be"):
            reachable_records(size)


def test_a_query_deeper_than_the_cap_refuses_on_its_first_page_and_keeps_that_page():
    # The pinned page is itself such a query: registrationStatus=A declared
    # 790,124 records, and nextLink keeps pointing past the cap all the way to
    # the page that answers 400, so a walk would spend 1,000 requests to learn it.
    transport = Transport(SAM_PAGE)
    with (
        SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=transport) as source,
        pytest.raises(PagedJsonSourceError, match="narrow the registrationDate window") as raised,
    ):
        list(source.entities(entities_url(size=2)))
    assert "790124" in str(raised.value) and "10000" in str(raised.value)
    assert len(transport.calls) == 1, "the refusal costs one request and follows no continuation"
    assert raised.value.first_page.capture.body == SAM_PAGE, "the page's exact bytes stay the caller's evidence"


def test_a_query_that_fits_the_cap_walks_to_the_publishers_terminal_page():
    """A synthetic total: the pinned bytes with a declared count a walk can reach."""
    first = json.loads(SAM_PAGE)
    first["totalRecords"] = 4
    last = json.loads(SAM_PAGE)
    last["totalRecords"] = 4
    del last["links"]["nextLink"]
    transport = Transport(json.dumps(first).encode(), json.dumps(last).encode())
    with SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=transport) as source:
        pages = list(source.entities(entities_url(size=2)))
    assert [page.declared_count for page in pages] == [4, 4]
    assert sum(len(page.records) for page in pages) == 4 and pages[-1].next_url is None
    assert [str(call.url).rsplit("page=", 1)[1] for call in transport.calls] == ["0", "1"]


def test_usaspending_family_and_request():
    assert (
        USASPENDING.method == "POST"
        and USASPENDING.next_kind == "page-number"
        and USASPENDING.credential_header is None
    )
    url, body = recipients_request(limit=2)
    assert url == RECIPIENTS_URL and body == {
        "limit": 2,
        "page": 1,
        "order": "desc",
        "sort": "amount",
        "award_type": "all",
    }
    assert recipients_request(keyword="acme", award_type="grants")[1]["keyword"] == "acme"
    for kwargs in (
        {"limit": 0},
        {"limit": 101},
        {"page": 0},
        {"sort": "id"},
        {"order": "up"},
        {"award_type": "idv"},
        {"keyword": " "},
    ):
        with pytest.raises(PagedJsonSourceError):
            recipients_request(**kwargs)


def test_usaspending_pinned_page_and_walk_record_each_request_body():
    first = USA_PAGE
    second = json.loads(USA_PAGE)
    second["page_metadata"].update(page=2, next=None, hasNext=False, total=4)
    first_dict = json.loads(first)
    first_dict["page_metadata"]["total"] = 4
    transport = Transport(json.dumps(first_dict).encode(), json.dumps(second).encode())
    with UsaspendingRecipientsReader(budget=BUDGET, transport=transport) as source:
        pages = list(source.recipients(recipients_request(limit=2)[1]))
    assert [p.request_body["page"] for p in pages] == [1, 2]
    assert pages[0].capture.request_body == b'{"award_type":"all","limit":2,"order":"desc","page":1,"sort":"amount"}'
    assert pages[0].records[0]["uei"] and pages[0].records[0]["recipient_level"]
    assert transport.calls[1].method == "POST" and json.loads(transport.calls[1].read())["page"] == 2
    with UsaspendingRecipientsReader(budget=BUDGET, transport=Transport(USA_PAGE)) as source:
        page = source.page(RECIPIENTS_URL, records_key="results", body=recipients_request(limit=2)[1])
    assert page.declared_count == 18302930 and page.next_body["page"] == 2


# -- windowed_entities: adaptive subdivision under the reach bound ------------


class _Page:
    def __init__(self, declared_count, records=()):
        self.declared_count = declared_count
        self.records = records


def test_windowed_entities_subdivides_windows_over_the_reach_bound(monkeypatch):
    reader = SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=Transport(b""))
    probes: list[str] = []
    walks: list[str] = []

    def fake_entities(url, *, max_pages=1):
        if "size=1&page=0" in url and "size=10" not in url:
            probes.append(url)
            # Full year is over the reach bound; each half is under it.
            yield _Page(declared_count=15000 if ("01/01/2025" in url and "12/31/2025" in url) else 4000)
        else:
            walks.append(url)
            yield _Page(declared_count=0, records=[{"entityRegistration": {"ueiSAM": "X"}}])

    monkeypatch.setattr(reader, "entities", fake_entities)
    got = list(windowed_entities(reader, registered_from=date(2025, 1, 1), registered_to=date(2025, 12, 31)))
    assert len(got) == 2  # two leaf windows, one record each
    assert len(walks) == 2 and len(probes) == 3


def test_windowed_entities_walks_a_small_window_without_splitting(monkeypatch):
    reader = SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=Transport(b""))
    walks: list[str] = []

    def fake_entities(url, *, max_pages=1):
        if "size=1&page=0" in url and "size=10" not in url:
            yield _Page(declared_count=12)
        else:
            walks.append(url)
            yield _Page(declared_count=0, records=[{"entityRegistration": {"ueiSAM": "solo"}}])

    monkeypatch.setattr(reader, "entities", fake_entities)
    got = list(windowed_entities(reader, registered_from=date(2025, 1, 1), registered_to=date(2025, 12, 31)))
    assert len(walks) == 1  # the whole year paged once, no split
    assert [r["entityRegistration"]["ueiSAM"] for r in got] == ["solo"]


def test_windowed_entities_refuses_a_single_day_over_the_bound(monkeypatch):
    reader = SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=Transport(b""))

    def fake_entities(url, *, max_pages=1):
        yield _Page(declared_count=15000)

    monkeypatch.setattr(reader, "entities", fake_entities)
    with pytest.raises(PagedJsonSourceError, match="bulk extract"):
        list(windowed_entities(reader, registered_from=date(2025, 1, 1), registered_to=date(2025, 1, 1)))


def test_windowed_entities_bounds_max_records_across_windows(monkeypatch):
    reader = SamEntitiesReader(budget=BUDGET, api_key=KEY, transport=Transport(b""))
    walks = 0

    def fake_entities(url, *, max_pages=1):
        nonlocal walks
        if "size=1&page=0" in url and "size=10" not in url:
            yield _Page(declared_count=15000 if ("01/01/2025" in url and "12/31/2025" in url) else 4000)
        else:
            walks += 1
            yield _Page(
                declared_count=0,
                records=[
                    {"entityRegistration": {"ueiSAM": f"W{walks}-0"}},
                    {"entityRegistration": {"ueiSAM": f"W{walks}-1"}},
                ],
            )

    monkeypatch.setattr(reader, "entities", fake_entities)
    got = list(
        windowed_entities(
            reader,
            registered_from=date(2025, 1, 1),
            registered_to=date(2025, 12, 31),
            max_records=2,
        )
    )
    assert [r["entityRegistration"]["ueiSAM"] for r in got] == ["W1-0", "W1-1"]
    assert walks == 1  # the second window was never walked — the budget was spent
