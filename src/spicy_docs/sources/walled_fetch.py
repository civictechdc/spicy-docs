"""One fetch ladder for walled publishers, judged by the one shared error-page classifier.

Some public publishers refuse ordinary direct clients with an Akamai or
Cloudflare block page while answering credentialed proxies, and which rung
answers cleanly differs per route (measured live 2026-09-24: CFTC and USITC
answered Zyte and Firecrawl but 403'd a direct client; FERC answered Zyte a
Drupal 404 and Firecrawl's engines all failed). :func:`walled_fetch` walks one
bounded ladder -- DIRECT, ZYTE_HTTP, FIRECRAWL_RAW, then ZYTE_SESSION when the
caller opts in, then ZYTE_BROWSER when the caller allows a rendered DOM -- and
returns the first clean answer. Every rung
is one bounded attempt; a rung that fails or finds a wall or an error page is
recorded as a :class:`RungOutcome` and the ladder escalates, so a wall on one
route is never reported as a publisher's answer. Escalation never repeats a
rung: an error page costs at most the remaining rungs, once each.

The session rung (``session_rung=True``) is for hosts whose bot manager
refuses every client that has not loaded one of its pages first: Zyte's
browser opens a session page on the target's origin (its root unless the
caller names ``session_page``), fetches the target from it same-origin, and the
rung returns the response Zyte's network capture recorded -- the publisher's
bytes, never the rendered page (measured 2026-11-09 on www.senate.gov's
Akamai: every other rung and provider mode refused; this one served the file
byte-identical to a desktop browser's). It runs after FIRECRAWL_RAW because a
browser request costs more than the raw rungs, and only for callers that opt
in, so no existing route starts paying for browser requests.

Reading the publisher's answer correctly:

* Whether an answer is a wall, an error or an interstitial page is read from
  its own bytes by the one shared classifier,
  :func:`~spicy_docs.reading.error_pages.detect_error_page`. Block-page chrome
  marks a wall on any answer; the generic words a block page shares with
  ordinary prose ("Access Denied", "captcha", "Just a moment") mark one only
  on a refusal (401/403/429), because publishers' own pages quote them.
* A caller that recognises its publisher's page passes ``publisher_page``. A
  2xx body it vouches for returns before any check; a nonempty 2xx body it
  refuses is an ``error-page`` and the ladder escalates (owner decision
  2026-11-08: a proxy's HTTP-200 "please wait" page must not end the ladder
  before the next rung runs). Without ``publisher_page``, a 2xx the classifier
  names -- a whole error or interstitial title, GovInfo's soft-404, S3's
  AccessDenied document, or HTML where ``media_types`` asked for none --
  escalates the same way.
* A 404/410 whose bytes carry no wall markers is publisher absence and
  returns immediately. Requested-empty is a different thing: a 2xx with no
  bytes returns as the publisher's answer, whatever ``publisher_page`` says.
* A 401/403 without wall markers is a publisher refusal, not a wall: the rung
  is recorded as refused and the ladder escalates, because a proxy may see the
  real answer. When every rung answers 401/403, the exhausted error says
  "publisher refused" distinctly.
* A wall -- 401/403 with wall markers, 429, or a 2xx whose bytes are a block
  page -- always escalates; the first wall body (else the first error-page
  body) is retained as refusal evidence on the exhausted error.
* A 429 is a wall and still gets exactly one bounded attempt: the ladder
  never retries it. The direct rung does honor a ``Retry-After`` header its
  429 carries by waiting that long -- capped at
  ``_MAX_RETRY_AFTER_SECONDS`` -- before its outcome is recorded, so the
  escalation to the next rung leaves the publisher's stated backoff window
  alone. Only integer delay-seconds are honored (an HTTP-date or fractional
  value is not), and the proxy rungs cannot observe the header, so a proxy
  429 escalates at once.

The direct rung follows no redirects (the shared bounded client refuses a
final URL that differs from the locator) and runs on the caller's own client
when one is given (``direct``), otherwise on a one-attempt client built for the
call. The proxy rungs record the URL the provider resolved, and an acquirer
resolves their credentials once (``proxies``). Rung outcome details are
scrubbed when an outcome is built, and the credential holders refuse reflected
credentials themselves. The exhausted error's retained evidence names the
ladder stage, never the transport: ``wall-exhausted`` when wall bytes are
retained, ``error-page-exhausted`` when only error-page bytes are,
``publisher-refused`` when every rung answered 401/403 without markers, and
``rungs-exhausted`` otherwise, so a receipt tells ladder
exhaustion apart from a per-rung transport refusal (which keeps stage
``transport``).
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from typing import TYPE_CHECKING, Final, Literal
from urllib.parse import urlsplit

from spicy_docs.reading.error_pages import detect_error_page
from spicy_docs.reading.refusals import RefusedResponse, attach_refused_response
from spicy_docs.sources.firecrawl import (
    MAX_TIMEOUT_SECONDS,
    RAW_BASE64,
    FirecrawlFetcher,
    FirecrawlTransportError,
)
from spicy_docs.sources.zyte import BROWSER_HTML, HTTP_RESPONSE_BODY, ZyteHttpFetcher, ZyteTransportError
from spicy_docs.transport.credentials import scrub_credential
from spicy_docs.transport.provider_api import absolute_public_http_url
from spicy_docs.transport.source_acquirer import utc_now

if TYPE_CHECKING:
    from spicy_docs.transport.captured import CapturedBodyResponse

logger = logging.getLogger(__name__)

#: The direct rung's client when the caller names none; the walled hosts have
#: refused every agent spelling tested, so this states who asked, nothing more.
DEFAULT_USER_AGENT: Final = "SpicyDocs walled-fetch/1.0"

#: Default bounded retries for the opt-in ``ZYTE_SESSION`` rung when budget allows
#: (``ss-9hup``: transient Zyte 520s / Akamai walls can clear on a subsequent session).
DEFAULT_SESSION_MAX_ATTEMPTS: Final = 3
DEFAULT_SESSION_RETRY_DELAY_SECONDS: Final = 2.0
_MAX_SESSION_RETRY_DELAY_SECONDS: Final = 10.0

#: The longest Retry-After wait the direct rung honors. A 429 still gets one
#: bounded attempt and still escalates; honoring the header only paces the
#: escalation, and this cap keeps a hostile or misconfigured header from
#: stalling the ladder.
_MAX_RETRY_AFTER_SECONDS: Final = 10.0


def _retry_after_seconds(value: str | None) -> float | None:
    """The integer delay-seconds a Retry-After header names, capped; ``None`` when it names none.

    RFC 9110's HTTP-date form and fractional seconds are not honored: the
    ladder is not a retry loop, and the direct rung keeps no clock arithmetic
    for a wait it caps anyway.
    """
    if value is None:
        return None
    seconds = value.strip()
    if not seconds.isascii() or not seconds.isdigit() or int(seconds) <= 0:
        return None
    return min(float(seconds), _MAX_RETRY_AFTER_SECONDS)


class Transport(str, Enum):
    """Which rung a result came from; stated on every result so a receipt cannot misattribute it."""

    DIRECT = "direct"
    ZYTE_HTTP = "zyte_http"
    ZYTE_SESSION = "zyte_session"
    ZYTE_BROWSER = "zyte_browser"
    FIRECRAWL_RAW = "firecrawl_raw"


type RungOutcomeKind = Literal["credential-error", "transport-error", "wall", "error-page", "publisher-refused"]
#: The caller's own bounded client for the DIRECT rung: ``(url, max_bytes)`` to one capture attempt.
type DirectCapture = Callable[[str, int], CapturedBodyResponse]


@dataclass(frozen=True, slots=True)
class RungOutcome:
    """Why one rung did not return a clean answer; recorded, then the ladder escalates.

    ``kind`` is a closed vocabulary: ``error-page`` is a 2xx that is not the
    requested object (refused by the caller's ``publisher_page`` or named by
    the shared classifier) without wall markers. ``detail`` is scrubbed here,
    when the outcome is built, so no outcome ever carries an unscrubbed
    detail. ``body`` is a wall or error-page body, retained (bounded by the
    caller's ``max_bytes``) as refusal evidence on the exhausted error.
    """

    transport: Transport
    kind: RungOutcomeKind
    detail: str | None = None
    body: bytes | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.detail is not None:
            object.__setattr__(self, "detail", scrub_credential(self.detail))


@dataclass(frozen=True, slots=True)
class WalledFetchResult:
    """One clean answer: the exact bytes and the facts that tie them to the locator.

    ``wall`` is always ``None`` here: a wall-marked or error-page answer
    escalates instead of returning, and the exhausted error carries its evidence.
    """

    body: bytes
    status_code: int
    content_type: str | None
    final_url: str
    transport: Transport
    wall: str | None
    request_id: str | None
    rung_outcomes: tuple[RungOutcome, ...] = field(default=(), compare=False)


class WalledFetchError(ValueError):
    """No rung returned a clean answer; ``rung_outcomes`` names each rung's outcome."""

    def __init__(self, message: str, *, rung_outcomes: tuple[RungOutcome, ...] = ()) -> None:
        super().__init__(message)
        self.rung_outcomes = rung_outcomes


def _provider[Fetcher](from_environment: Callable[[], Fetcher], error_type: type[Exception]) -> Fetcher | str:
    """The provider's client from its environment credential, or the reason it has none."""
    try:
        return from_environment()
    except error_type as error:
        return str(error)


@dataclass(frozen=True, slots=True)
class ProxyFetchers:
    """The proxy rungs' clients, resolved once by an acquirer; a string is why that provider cannot be used."""

    zyte: ZyteHttpFetcher | str
    firecrawl: FirecrawlFetcher | str

    @classmethod
    def from_environment(cls) -> ProxyFetchers:
        return cls(
            _provider(ZyteHttpFetcher.from_environment, ZyteTransportError),
            _provider(FirecrawlFetcher.from_environment, FirecrawlTransportError),
        )


def _classify_answer(
    transport: Transport,
    resolved_url: str,
    status_code: int,
    content_type: str | None,
    body: bytes,
    request_id: str | None,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
) -> WalledFetchResult | RungOutcome:
    """Whether one rung's answer is a clean return, a wall, an error page, a refusal or an absence."""
    clean = WalledFetchResult(
        body=body,
        status_code=status_code,
        content_type=content_type,
        final_url=resolved_url,
        transport=transport,
        wall=None,
        request_id=request_id,
    )
    successful = 200 <= status_code < 300
    if successful and publisher_page is not None and publisher_page(body):
        return clean
    page = detect_error_page(body, status_code=status_code, url=resolved_url, media_types=media_types)
    if page is not None and page.wall:
        return RungOutcome(transport, "wall", detail=f"the answer is a wall page ({page!r})", body=body)
    if successful:
        if page is not None:
            detail = f"the 2xx answer is an error page ({page!r}, {page.family})"
            return RungOutcome(transport, "error-page", detail=detail, body=body)
        if publisher_page is not None and body:
            detail = "the 2xx answer is not the publisher's page: the caller's content check refused it"
            return RungOutcome(transport, "error-page", detail=detail, body=body)
        return clean
    if status_code in (404, 410):
        return clean
    if status_code in (401, 403):
        return RungOutcome(
            transport,
            "publisher-refused",
            detail=f"the publisher answered HTTP {status_code} without wall markers",
        )
    if status_code == 429:
        return RungOutcome(transport, "wall", detail="the publisher answered HTTP 429")
    return RungOutcome(transport, "transport-error", detail=f"the target answered HTTP {status_code}")


def _direct_rung(
    url: str,
    *,
    max_bytes: int,
    timeout_seconds: float,
    user_agent: str | None,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
    direct: DirectCapture | None = None,
) -> WalledFetchResult | RungOutcome:
    """One bounded, no-redirect GET; the locator's final URL is itself.

    ``direct`` is the caller's own bounded client, which charges and paces its
    one attempt. Without it a ``BoundedHttpCapture`` (the client every
    ``SourceAcquirer`` builds on) is built for this call with
    ``max_requests=1``, so its retry loop is a single attempt; it accepts any
    content type and ``retain_refusal_bodies`` keeps a 401/403 body as
    evidence for the wall check.
    """
    from spicy_docs.transport.capture import BoundedHttpCapture
    from spicy_docs.transport.credentials import CredentialRefusedError
    from spicy_docs.transport.http import RetryableHTTPStatusError

    client = None
    if direct is None:
        client = BoundedHttpCapture(
            max_requests=1,
            timeout_seconds=timeout_seconds,
            min_request_interval_seconds=0,
            user_agent=user_agent or DEFAULT_USER_AGENT,
            error_type=WalledFetchError,
            transport=None,
            clock=utc_now,
            retain_refusal_bodies=True,
        )
    try:
        if client is not None:
            capture = client.capture(url, max_bytes=max_bytes, allow_unavailable=True)
        else:
            capture = direct(url, max_bytes)
    except CredentialRefusedError as error:
        refused = getattr(error, "refused_response", None)
        body = getattr(refused, "response_bytes", None) or b""
        page = detect_error_page(body, status_code=403)
        if page is not None and page.wall:
            return RungOutcome(
                Transport.DIRECT, "wall", detail=f"the direct answer is a wall page ({page!r})", body=body
            )
        return RungOutcome(Transport.DIRECT, "publisher-refused")
    except RetryableHTTPStatusError as error:
        if error.response.status_code == 429:
            wait = _retry_after_seconds(error.response.headers.get("retry-after"))
            if wait is not None:
                # Still one bounded attempt: the wait paces the escalation,
                # it never retries. Honored before the outcome is recorded so
                # the next rung leaves the publisher's stated backoff alone.
                time.sleep(wait)
                return RungOutcome(
                    Transport.DIRECT,
                    "wall",
                    detail=f"the publisher answered HTTP 429; honored Retry-After ({wait:.0f}s)",
                )
            return RungOutcome(Transport.DIRECT, "wall", detail="the publisher answered HTTP 429")
        return RungOutcome(Transport.DIRECT, "transport-error", detail=str(error))
    except (ConnectionError, ValueError) as error:
        # The shared client's own refusals (byte bounds, redirects, odd
        # encodings, retryable transport failures) all land here as one
        # recorded rung outcome; a CredentialRefusedError never does.
        return RungOutcome(Transport.DIRECT, "transport-error", detail=str(error))
    finally:
        if client is not None:
            client.close()
    return _classify_answer(
        Transport.DIRECT,
        capture.resolved_url,
        capture.status_code,
        capture.content_type,
        capture.body,
        None,
        publisher_page,
        media_types,
    )


def _zyte_rung(
    url: str,
    *,
    max_bytes: int,
    timeout_seconds: float,
    mode: str,
    fetcher: ZyteHttpFetcher,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
) -> WalledFetchResult | RungOutcome:
    """One Zyte call with the client the ladder resolved; a provider failure is a recorded rung outcome."""
    transport = Transport.ZYTE_HTTP if mode == HTTP_RESPONSE_BODY else Transport.ZYTE_BROWSER
    try:
        response = fetcher.fetch(url, timeout_seconds=timeout_seconds, max_bytes=max_bytes, mode=mode)
    except ZyteTransportError as error:
        return RungOutcome(transport, "transport-error", detail=str(error))
    return _classify_answer(
        transport,
        response.resolved_url,
        response.status_code,
        response.content_type,
        response.body,
        response.request_id,
        publisher_page,
        media_types,
    )


def _session_rung(
    url: str,
    *,
    max_bytes: int,
    timeout_seconds: float,
    session_page: str,
    fetcher: ZyteHttpFetcher,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
) -> WalledFetchResult | RungOutcome:
    """One Zyte browser session that fetches the target same-origin; judged like every other rung's answer."""
    try:
        response = fetcher.fetch_in_session(
            url, session_url=session_page, timeout_seconds=timeout_seconds, max_bytes=max_bytes
        )
    except ZyteTransportError as error:
        return RungOutcome(Transport.ZYTE_SESSION, "transport-error", detail=str(error))
    return _classify_answer(
        Transport.ZYTE_SESSION,
        response.resolved_url,
        response.status_code,
        response.content_type,
        response.body,
        response.request_id,
        publisher_page,
        media_types,
    )


def origin_root(url: str) -> str:
    """The root page of ``url``'s origin: the session rung's default session page."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/"


def _firecrawl_rung(
    url: str,
    *,
    max_bytes: int,
    timeout_seconds: float,
    fetcher: FirecrawlFetcher,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
) -> WalledFetchResult | RungOutcome:
    """One Firecrawl call in rawBase64; the provider's timeout ceiling is its own, so the wait is clamped to it."""
    try:
        response = fetcher.fetch(
            url,
            timeout_seconds=min(timeout_seconds, MAX_TIMEOUT_SECONDS),
            max_bytes=max_bytes,
            mode=RAW_BASE64,
        )
    except FirecrawlTransportError as error:
        return RungOutcome(Transport.FIRECRAWL_RAW, "transport-error", detail=str(error))
    return _classify_answer(
        Transport.FIRECRAWL_RAW,
        response.resolved_url,
        response.status_code,
        response.content_type,
        response.body,
        response.request_id,
        publisher_page,
        media_types,
    )


def _exhausted(url: str, outcomes: tuple[RungOutcome, ...], *, request_limit: int | None = None) -> WalledFetchError:
    """The error that names every rung's outcome; wall evidence and refusals are attached, everything scrubbed.

    The retained evidence's stage names the ladder exhaustion -- never
    ``transport``, which per-rung refusals carry -- so a receipt tells the
    ladder's own dead end apart from any one rung's transport refusal.
    """
    parts: list[str] = []
    for outcome in outcomes:
        part = f"{outcome.transport.value}: {outcome.kind}"
        if outcome.detail:
            part += f" ({outcome.detail})"
        parts.append(part)
    exhausted = "every rung" if request_limit is None else f"request budget of {request_limit}"
    message = f"walled_fetch exhausted {exhausted} for {scrub_credential(url)}: " + "; ".join(parts)
    refused_only = bool(outcomes) and all(outcome.kind == "publisher-refused" for outcome in outcomes)
    if refused_only:
        scope = "every rung" if request_limit is None else "every attempted rung"
        message += f"; publisher refused: {scope} answered 401/403 without wall markers"
    error = WalledFetchError(message, rung_outcomes=outcomes)
    evidence = next(
        (
            outcome
            for kind in ("wall", "error-page")
            for outcome in outcomes
            if outcome.kind == kind and outcome.body is not None
        ),
        None,
    )
    if evidence is not None and evidence.body is not None:
        stage = f"{evidence.kind}-exhausted"
        attach_refused_response(
            error,
            RefusedResponse(url, stage, evidence.body, "application/octet-stream", stage, len(evidence.body)),
        )
    elif refused_only:
        attach_refused_response(
            error, RefusedResponse(url, "publisher-refused", None, "application/octet-stream", "publisher-refused")
        )
    else:
        attach_refused_response(
            error, RefusedResponse(url, "rungs-exhausted", None, "application/octet-stream", "rungs-exhausted")
        )
    return error


def _log_rung_attempt(transport: Transport, attempt: int, outcome: RungOutcome) -> None:
    detail = f": {outcome.detail}" if outcome.detail else ""
    logger.warning("walled_fetch: %s attempt %d failed (%s)%s", transport.value, attempt, outcome.kind, detail)


def _log_rung_success(transport: Transport, attempt: int, prior_failures: int) -> None:
    if prior_failures > 0:
        logger.warning(
            "walled_fetch: %s succeeded on attempt %d after %d failed rung attempt(s)",
            transport.value,
            attempt,
            prior_failures,
        )


def _with_rung_outcomes(result: WalledFetchResult, outcomes: tuple[RungOutcome, ...]) -> WalledFetchResult:
    if not outcomes or result.rung_outcomes:
        return result
    return WalledFetchResult(
        body=result.body,
        status_code=result.status_code,
        content_type=result.content_type,
        final_url=result.final_url,
        transport=result.transport,
        wall=result.wall,
        request_id=result.request_id,
        rung_outcomes=outcomes,
    )


def walled_fetch(
    url: str,
    *,
    max_bytes: int,
    timeout_seconds: float,
    user_agent: str | None = None,
    allow_browser: bool = False,
    session_rung: bool = False,
    session_page: str | None = None,
    max_requests: int | None = None,
    session_max_attempts: int = DEFAULT_SESSION_MAX_ATTEMPTS,
    session_retry_delay_seconds: float = DEFAULT_SESSION_RETRY_DELAY_SECONDS,
    before_request: Callable[[], None] | None = None,
    publisher_page: Callable[[bytes], bool] | None = None,
    media_types: tuple[str, ...] | None = None,
    direct: DirectCapture | None = None,
    proxies: ProxyFetchers | None = None,
) -> WalledFetchResult:
    """One bounded ladder over DIRECT, ZYTE_HTTP, FIRECRAWL_RAW and (optionally) ZYTE_SESSION and ZYTE_BROWSER.

    Returns the first clean answer; a clean 404/410 is publisher absence and
    returns just the same. Escalates on walls, error pages, refusals, missing
    credentials and transport failures; when every rung fails, raises
    :class:`WalledFetchError` naming each rung's outcome. ``max_requests``
    optionally caps the attempted rungs; exhaustion stops before the next
    rung and retains the outcomes and wall evidence already received.

    ``before_request`` runs before each attempted rung and can charge a shared
    budget and pace requests; its exceptions propagate immediately without
    trying another rung. ``publisher_page`` vouches for the caller's own 2xx
    bodies, which then return before any check, and refuses the rest, which
    escalate. ``media_types`` are the types the caller requested: when none is
    HTML, a 2xx HTML body is an error page. ``direct`` is the
    caller's own client for the DIRECT rung; it charges and paces its attempt
    itself, so ``before_request`` does not run before it. ``proxies`` are the
    provider clients an acquirer resolved once (read from the environment for
    this call when omitted); a provider without a credential takes its rung's
    place as a ``credential-error`` without a request, a charge or a pacing wait.
    ``session_rung`` opts into ZYTE_SESSION; ``session_page`` (same origin as
    ``url``, default :func:`origin_root`) is the page it opens first. Opting in
    with a ``max_requests`` that stops before the session rung is refused
    before any request.
    """
    absolute_public_http_url(url, label="target URL", error_type=WalledFetchError)
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise WalledFetchError("max_bytes must be a positive integer")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise WalledFetchError("timeout_seconds must be a number")
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise WalledFetchError("timeout_seconds must be finite and positive")
    if user_agent is not None and (not isinstance(user_agent, str) or not user_agent.strip()):
        raise WalledFetchError("user_agent must be a nonempty string when given")
    if not isinstance(allow_browser, bool):
        raise WalledFetchError("allow_browser must be a bool")
    if not isinstance(session_rung, bool):
        raise WalledFetchError("session_rung must be a bool")
    if session_page is not None:
        if not session_rung:
            raise WalledFetchError("session_page needs session_rung=True")
        absolute_public_http_url(session_page, label="session page URL", error_type=WalledFetchError)
        if origin_root(session_page) != origin_root(url):
            raise WalledFetchError("session_page must share the target's origin")
    if max_requests is not None and (
        isinstance(max_requests, bool) or not isinstance(max_requests, int) or max_requests <= 0
    ):
        raise WalledFetchError("max_requests must be a positive integer")
    if isinstance(session_max_attempts, bool) or not isinstance(session_max_attempts, int) or session_max_attempts <= 0:
        raise WalledFetchError("session_max_attempts must be a positive integer")
    if (
        isinstance(session_retry_delay_seconds, bool)
        or not isinstance(session_retry_delay_seconds, (int, float))
        or not math.isfinite(session_retry_delay_seconds)
        or session_retry_delay_seconds < 0
    ):
        raise WalledFetchError("session_retry_delay_seconds must be finite and nonnegative")
    if publisher_page is not None and not callable(publisher_page):
        raise WalledFetchError("publisher_page must be callable when given")
    if media_types is not None and (
        not isinstance(media_types, tuple) or not all(isinstance(item, str) for item in media_types)
    ):
        raise WalledFetchError("media_types must be a tuple of strings when given")
    proxies = ProxyFetchers.from_environment() if proxies is None else proxies
    zyte, firecrawl = proxies.zyte, proxies.firecrawl
    shared = {
        "max_bytes": max_bytes,
        "timeout_seconds": timeout_seconds,
        "publisher_page": publisher_page,
        "media_types": media_types,
    }
    rungs: list[tuple[Transport, object, Callable[[], WalledFetchResult | RungOutcome]]] = [
        (Transport.DIRECT, None, partial(_direct_rung, url, user_agent=user_agent, direct=direct, **shared)),
        (Transport.ZYTE_HTTP, zyte, partial(_zyte_rung, url, mode=HTTP_RESPONSE_BODY, fetcher=zyte, **shared)),
        (Transport.FIRECRAWL_RAW, firecrawl, partial(_firecrawl_rung, url, fetcher=firecrawl, **shared)),
    ]
    if session_rung:
        page = session_page or origin_root(url)
        rungs.append(
            (Transport.ZYTE_SESSION, zyte, partial(_session_rung, url, session_page=page, fetcher=zyte, **shared))
        )
    if allow_browser:
        rungs.append(
            (Transport.ZYTE_BROWSER, zyte, partial(_zyte_rung, url, mode=BROWSER_HTML, fetcher=zyte, **shared))
        )
    if session_rung and max_requests is not None:
        session_position = next(i for i, (transport, _, _) in enumerate(rungs) if transport is Transport.ZYTE_SESSION)
        if max_requests <= session_position:
            # Refused before any paid call: the caller asked for the session rung and budgeted it away.
            raise WalledFetchError(
                f"max_requests={max_requests} stops before the session rung, which is attempt {session_position + 1}"
            )
    outcomes: list[RungOutcome] = []
    charged_requests = 0
    for transport, provider, rung in rungs[:max_requests]:
        if isinstance(provider, str):
            # Resolved without a credential: this rung makes no request, so it is neither charged nor paced.
            outcome = RungOutcome(transport, "credential-error", detail=provider)
            outcomes.append(outcome)
            _log_rung_attempt(transport, 1, outcome)
            continue
        if transport is Transport.ZYTE_SESSION:
            reserved_after = 1 if (allow_browser and not isinstance(zyte, str)) else 0
            deadline = time.monotonic() + (session_max_attempts * timeout_seconds)
            for attempt in range(1, session_max_attempts + 1):
                if attempt > 1:
                    if max_requests is not None and charged_requests + reserved_after >= max_requests:
                        break
                    remaining_wall = deadline - time.monotonic()
                    if remaining_wall <= 0:
                        break
                    delay = min(
                        session_retry_delay_seconds * (attempt - 1),
                        _MAX_SESSION_RETRY_DELAY_SECONDS,
                        remaining_wall,
                    )
                    if delay > 0:
                        time.sleep(delay)
                if before_request is not None:
                    before_request()
                charged_requests += 1
                answer = rung()
                if isinstance(answer, WalledFetchResult):
                    _log_rung_success(transport, attempt, len(outcomes))
                    return _with_rung_outcomes(answer, tuple(outcomes))
                outcomes.append(answer)
                _log_rung_attempt(transport, attempt, answer)
                if answer.kind == "credential-error":
                    break
            continue
        if before_request is not None and not (transport is Transport.DIRECT and direct is not None):
            before_request()
        charged_requests += 1
        answer = rung()
        if isinstance(answer, WalledFetchResult):
            _log_rung_success(transport, 1, len(outcomes))
            return _with_rung_outcomes(answer, tuple(outcomes))
        outcomes.append(answer)
        _log_rung_attempt(transport, 1, answer)
    request_limit = max_requests if max_requests is not None and max_requests < len(rungs) else None
    raise _exhausted(url, tuple(outcomes), request_limit=request_limit)


__all__ = [
    "DEFAULT_SESSION_MAX_ATTEMPTS",
    "DEFAULT_SESSION_RETRY_DELAY_SECONDS",
    "DEFAULT_USER_AGENT",
    "DirectCapture",
    "ProxyFetchers",
    "RungOutcome",
    "RungOutcomeKind",
    "Transport",
    "WalledFetchError",
    "WalledFetchResult",
    "origin_root",
    "walled_fetch",
]
