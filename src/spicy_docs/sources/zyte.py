"""Bounded, secret-safe raw HTTP capture through Zyte.

Why this lives here: some public publishers, including GAO, refuse ordinary
direct clients while allowing browser-backed acquisition.  The transport is
source acquisition, not vocabulary meaning, so SpicyDocs owns its copy instead
of importing a sibling product at runtime. The rigor shared with the other
provider clients lives in :mod:`spicy_docs.transport.provider_api`.
"""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlsplit

from spicy_docs.transport.provider_api import (
    PROVIDER_ERROR_BYTES,
    absolute_public_http_url,
    read_provider_payload,
    refuse_oversized_target,
    refuse_reflected_credential,
    require_provider_credential,
    strict_provider_json,
    validate_provider_api_url,
    validate_provider_credential,
)

ZYTE_API_URL: Final = "https://api.zyte.com/v1/extract"
ZYTE_TOKEN_ENV: Final = "ZYTE_TOKEN"
#: Zyte returns the publisher's own response bytes.
HTTP_RESPONSE_BODY: Final = "httpResponseBody"
#: Zyte returns its browser's serialized DOM, which is a rendering, not the
#: publisher's bytes. Kept distinct because the two are different evidence.
BROWSER_HTML: Final = "browserHtml"
MODES: Final = (HTTP_RESPONSE_BODY, BROWSER_HTML)
#: Zyte's browser opened a session page on the target's origin, fetched the
#: target from it, and returned the response its network layer received: the
#: publisher's own bytes, captured off the wire, never a rendering
#: (:meth:`ZyteHttpFetcher.fetch_in_session`).
NETWORK_CAPTURE: Final = "networkCapture"
#: How long the session page waits for its own fetch to settle before Zyte
#: serializes it; 5 s is what served the Senate file live on 2026-11-09.
SESSION_WAIT_SECONDS: Final = 5
#: A session answer also carries the session page's rendered DOM, which Zyte
#: requires beside a network capture and this client discards. Runaway guard,
#: not a measurement: the envelope may exceed the target bound by this much.
SESSION_PAGE_BYTES: Final = 4 * 1024 * 1024
#: The only field a served session envelope was seen to repeat (2026-11-09,
#: inside the echoed capture filter, with the same value).
_SESSION_REPEATS: Final = frozenset({"filterType"})
#: Characters a browser keeps as they are in a URL's path and query (RFC 3986
#: unreserved and sub-delims, ``:@/?``, and percent-escapes); anything else it
#: would encode, so the captured URL could never equal the target.
_URL_KEPT = re.compile(r"[A-Za-z0-9\-._~!$&'()*+,;=:@/?%]*")
_DEFAULT_PORTS: Final = {"http": 80, "https": 443}
_PROVIDER: Final = "Zyte"


class ZyteTransportError(ValueError):
    """Zyte could not return one exact, bounded target response.

    ``target_status`` is the target's own status when the provider stated one
    before the failure, so a caller can let a 401/403 decide before any body check.
    """

    target_status: int | None = None


def validate_zyte_token(token: str) -> str:
    """Validate without ever including the credential in an error."""
    return validate_provider_credential(token, name=ZYTE_TOKEN_ENV, error_type=ZyteTransportError)


def require_zyte_token_from_environment() -> str:
    """Read only the named credential; never discover or parse dotenv files."""
    return require_provider_credential(ZYTE_TOKEN_ENV, error_type=ZyteTransportError)


@dataclass(frozen=True, slots=True)
class ZyteHttpResponse:
    """Target bytes and public target response metadata, with how they were obtained.

    ``mode`` is what the proxy was asked for and therefore what the body *is*:
    ``httpResponseBody`` is the publisher's own bytes as Zyte's client received
    them; ``browserHtml`` is Zyte's browser's serialized DOM, which no publisher
    ever sent. ``request_id`` is the provider's own handle on this fetch, for a
    receipt; it is never a credential.
    """

    requested_url: str
    resolved_url: str
    status_code: int
    content_type: str | None
    body: bytes
    mode: str = HTTP_RESPONSE_BODY
    request_id: str | None = None
    #: The target's stated Content-Length, where it states one and no content coding, so a caller can hold the body
    #: to it; a cut answer is otherwise invisible in the bytes.
    content_length: int | None = None
    #: For a network capture, the field names Zyte's capture item carried (names only), for a receipt.
    capture_fields: tuple[str, ...] = ()


def _target_headers(value: object) -> tuple[str | None, int | None]:
    """The target's Content-Type, and its Content-Length where it states no content coding.

    Zyte hands back the body its client decoded, so a length stated for an encoded body cannot be held against it and
    is dropped. A repeated or unreadable length refuses rather than being guessed at.
    """
    if not isinstance(value, list):
        raise ZyteTransportError("Zyte response omitted httpResponseHeaders")
    stated: dict[str, list[str]] = {"content-type": [], "content-length": [], "content-encoding": []}
    for ordinal, header in enumerate(value):
        if not isinstance(header, dict):
            raise ZyteTransportError(f"Zyte response header {ordinal} must be an object")
        name = header.get("name")
        item_value = header.get("value")
        if not isinstance(name, str) or not isinstance(item_value, str):
            raise ZyteTransportError(f"Zyte response header {ordinal} must contain string name and value")
        if name.casefold() in stated:
            stated[name.casefold()].append(item_value.strip())
    content_types, lengths, encodings = stated.values()
    if len(content_types) > 1:
        raise ZyteTransportError("Zyte target response repeats Content-Type")
    if content_types and not content_types[0]:
        raise ZyteTransportError("Zyte target Content-Type must not be empty")
    # ASCII digits only: str.isdigit also accepts digits that are not bytes of a count, such as "\u00b2" and "\u0661".
    if len(lengths) > 1 or (lengths and not (lengths[0].isascii() and lengths[0].isdigit())):
        raise ZyteTransportError("Zyte target Content-Length is repeated or not a byte count")
    encoded = any(encoding.casefold() != "identity" for encoding in encodings)
    return (content_types[0] if content_types else None), (int(lengths[0]) if lengths and not encoded else None)


#: Zyte's own error slugs are a closed vocabulary (``/download/temporary-error``
#: and the like). Only this shape is ever copied out of a provider error body:
#: a slug says whether the target was banned, unreachable or refused, which a
#: bare status code cannot, while free provider prose is never recorded.
_PROVIDER_ERROR_TYPE = re.compile(r'"type"\s*:\s*"(/[a-z0-9/_-]{1,64})"')


def _provider_error_kind(error: urllib.error.HTTPError, secrets: tuple[str, ...]) -> str:
    """The provider's own error slug, for a receipt; never its prose and never a credential."""
    try:
        payload = error.read(PROVIDER_ERROR_BYTES)
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    finally:
        error.close()
    match = _PROVIDER_ERROR_TYPE.search(payload.decode("utf-8", "replace"))
    if match is None or any(secret in match[1] for secret in secrets):
        return ""
    return f" ({match[1]})"


def _request_id_from_provider_headers(headers: Any) -> str | None:
    """The provider's own handle on this fetch, for a receipt.

    Zyte has spelled it more than one way, so the name is matched rather than
    guessed, and a response that states none reads as ``None`` -- an absent id
    is recorded as absent, never fabricated.
    """

    try:
        items = list(headers.items())
    except AttributeError:
        return None
    for name, value in items:
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        folded = name.casefold()
        if "request-id" in folded or folded == "x-amzn-requestid":
            stripped = value.strip()
            if stripped:
                return stripped
    return None


@dataclass(frozen=True, slots=True)
class ZyteHttpFetcher:
    """Fetch exact target bytes in O(P + B) time and O(P + B) space.

    ``P`` is the bounded provider JSON and ``B`` is the caller-bounded target
    body.  Base64 requires both forms briefly, so this is deliberately a
    single-document adapter rather than a corpus accumulator.
    """

    token: str = field(repr=False)
    api_url: str = ZYTE_API_URL

    def __post_init__(self) -> None:
        validate_zyte_token(self.token)
        validate_provider_api_url(self.api_url, provider=_PROVIDER, error_type=ZyteTransportError)

    @classmethod
    def from_environment(cls) -> ZyteHttpFetcher:
        return cls(token=require_zyte_token_from_environment())

    def _post(
        self,
        request_fields: dict[str, Any],
        *,
        timeout_seconds: float,
        payload_bytes: int,
        secrets: tuple[str, ...],
        repeatable: frozenset[str] = frozenset(),
    ) -> tuple[dict[str, Any], str | None]:
        """One provider call; the bounded JSON envelope and the provider's request id."""
        request_payload = json.dumps(request_fields, separators=(",", ":"), sort_keys=True).encode()
        basic = base64.b64encode(f"{self.token}:".encode("iso-8859-1")).decode("ascii")
        request = urllib.request.Request(
            self.api_url,
            data=request_payload,
            headers={
                "Accept": "application/json",
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/json",
                "User-Agent": "SpicyDocs bounded raw capture/1.0",
            },
            method="POST",
        )
        # Provider and socket errors can carry request text; none is chained or copied.
        try:
            response = urllib.request.urlopen(request, timeout=timeout_seconds)
        except urllib.error.HTTPError as error:
            kind = _provider_error_kind(error, secrets)
            raise ZyteTransportError(f"Zyte acquisition failed with HTTP {error.code}{kind}") from None
        except (OSError, urllib.error.URLError, http.client.HTTPException):
            raise ZyteTransportError("Zyte acquisition failed before receiving a response") from None
        with response:
            provider_payload = read_provider_payload(
                response, max_bytes=payload_bytes, provider=_PROVIDER, error_type=ZyteTransportError
            )
            request_id = _request_id_from_provider_headers(response.headers)
        value = strict_provider_json(
            provider_payload, provider=_PROVIDER, error_type=ZyteTransportError, repeatable=repeatable
        )
        return value, request_id

    def _secrets(self, extra_secrets: Sequence[str] = ()) -> tuple[str, ...]:
        basic = base64.b64encode(f"{self.token}:".encode("iso-8859-1")).decode("ascii")
        return (self.token, basic, *extra_secrets)

    def fetch_in_session(
        self,
        url: str,
        *,
        session_url: str,
        timeout_seconds: float,
        max_bytes: int,
    ) -> ZyteHttpResponse:
        """One browser call: open ``session_url``, fetch ``url`` from it same-origin, return the captured response.

        For hosts whose bot manager refuses every client that has not loaded a
        page first (measured: www.senate.gov's Akamai answered direct, Zyte HTTP,
        Zyte browser on the file itself, Zyte proxy mode, Firecrawl and Bright
        Data with refusals on 2026-11-09, and served this route). The body is the
        ``networkCapture`` item whose URL is exactly ``url``: the publisher's
        bytes as the browser's network layer received them, with its own status
        and Content-Type. The rendered session page is never the body. A target
        the browser would rewrite (a fragment, an upper-case host, a default
        port, a dot segment, a character it would encode) is refused before the
        paid request, because its capture could never match exactly. A capture
        without a status, or with a 3xx (the browser followed a redirect away
        from the target), refuses.
        """
        if timeout_seconds <= 0:
            raise ZyteTransportError("timeout_seconds must be positive")
        if max_bytes <= 0:
            raise ZyteTransportError("max_bytes must be positive")
        absolute_public_http_url(url, label="target URL", error_type=ZyteTransportError)
        absolute_public_http_url(session_url, label="session page URL", error_type=ZyteTransportError)
        _require_browser_canonical(url)
        target, page = urlsplit(url), urlsplit(session_url)
        if (target.scheme, target.netloc) != (page.scheme, page.netloc):
            raise ZyteTransportError("Zyte session page must share the target's origin")
        # json.dumps writes a JavaScript string literal: quotes, backslashes and U+2028/9 are escaped.
        source = f"fetch({json.dumps(url)})"
        secrets = self._secrets()
        value, request_id = self._post(
            {
                "url": session_url,
                "browserHtml": True,
                "actions": [
                    {"action": "evaluate", "source": source},
                    {"action": "waitForTimeout", "timeout": SESSION_WAIT_SECONDS},
                ],
                # ``contains`` on the whole absolute URL can only also catch a URL that embeds it; the exact
                # match below then refuses anything but the target itself.
                "networkCapture": [
                    {"filterType": "url", "httpResponseBody": True, "value": url, "matchType": "contains"}
                ],
            },
            timeout_seconds=timeout_seconds,
            payload_bytes=max_bytes + SESSION_PAGE_BYTES,
            secrets=secrets,
            # Measured 2026-11-09: a served session envelope repeats ``filterType``.
            repeatable=_SESSION_REPEATS,
        )
        body, stated = _captured(value.get("networkCapture"), url=url)
        if not isinstance(value.get("browserHtml"), str):
            raise ZyteTransportError("Zyte session omitted the session page")
        status, content_type = stated.get("statusCode"), stated.get("contentType")
        if not isinstance(status, int) or isinstance(status, bool):
            raise ZyteTransportError("Zyte session capture stated no status for the target")
        if 300 <= status < 400:
            raise ZyteTransportError(f"Zyte session capture is a redirect (HTTP {status}), not the target")
        # The capture's URL is the target by construction (_captured matched it exactly).
        resolved_url = url
        if content_type is not None and (not isinstance(content_type, str) or not content_type.strip()):
            raise ZyteTransportError("Zyte session Content-Type must be a nonempty string")
        refuse_reflected_credential(
            body,
            secrets=secrets,
            metadata=(url, resolved_url, content_type or "", request_id or ""),
            error_type=ZyteTransportError,
            message="Zyte target response contains a reflected transport credential",
        )
        refuse_oversized_target(body, url=url, max_bytes=max_bytes, provider=_PROVIDER, error_type=ZyteTransportError)
        return ZyteHttpResponse(
            requested_url=url,
            resolved_url=resolved_url,
            status_code=status,
            content_type=content_type,
            body=body,
            mode=NETWORK_CAPTURE,
            request_id=request_id,
            capture_fields=stated.get("fields", ()),
        )

    def fetch(
        self,
        url: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
        mode: str = HTTP_RESPONSE_BODY,
        target_headers: Sequence[tuple[str, str]] = (),
        extra_secrets: Sequence[str] = (),
    ) -> ZyteHttpResponse:
        """One provider call, no retry and no second URL; ``mode`` states what the body is.

        ``target_headers`` travel to the target (``httpResponseBody`` only).
        ``extra_secrets`` join this fetcher's own credential: none is ever
        repeated in an error, and a response reflecting one is not retained.
        """
        if timeout_seconds <= 0:
            raise ZyteTransportError("timeout_seconds must be positive")
        if max_bytes <= 0:
            raise ZyteTransportError("max_bytes must be positive")
        if mode not in MODES:
            raise ZyteTransportError(f"Zyte mode must be one of {MODES}")
        if target_headers and mode != HTTP_RESPONSE_BODY:
            raise ZyteTransportError("Zyte target headers need httpResponseBody mode")
        if any(
            not isinstance(part, str) or not part or any(character in part for character in "\r\n\0")
            for header in target_headers
            for part in header
        ) or any(not isinstance(secret, str) or not secret for secret in extra_secrets):
            raise ZyteTransportError("Zyte target headers and secrets must be nonempty single-line strings")
        absolute_public_http_url(url, label="target URL", error_type=ZyteTransportError)
        request_fields: dict[str, Any] = {"url": url}
        if mode == HTTP_RESPONSE_BODY:
            request_fields["httpResponseBody"] = True
            request_fields["httpResponseHeaders"] = True
        else:
            request_fields["browserHtml"] = True
        if target_headers:
            request_fields["customHttpRequestHeaders"] = [
                {"name": name, "value": value} for name, value in target_headers
            ]
        secrets = self._secrets(extra_secrets)
        value, request_id = self._post(
            request_fields, timeout_seconds=timeout_seconds, payload_bytes=max_bytes, secrets=secrets
        )
        target_status = value.get("statusCode")
        if not isinstance(target_status, int) or isinstance(target_status, bool):
            raise ZyteTransportError("Zyte response omitted target statusCode")
        try:
            resolved_url, content_type, content_length, body = _target_answer(
                value, url=url, mode=mode, max_bytes=max_bytes, secrets=secrets, request_id=request_id
            )
        except ZyteTransportError as error:
            error.target_status = target_status
            raise
        return ZyteHttpResponse(
            requested_url=url,
            resolved_url=resolved_url,
            status_code=target_status,
            content_type=content_type,
            body=body,
            mode=mode,
            request_id=request_id,
            content_length=content_length,
        )


def _captured(items: object, *, url: str) -> tuple[bytes, dict[str, Any]]:
    """The one captured response whose URL is exactly ``url``, and what its capture item states.

    No capture, a capture of another URL only, or two different bodies for the
    target refuse: none of them is one exact publisher response.
    """
    if not isinstance(items, list):
        raise ZyteTransportError("Zyte session returned no networkCapture")
    bodies: dict[bytes, dict[str, Any]] = {}
    for ordinal, item in enumerate(items):
        if not isinstance(item, dict):
            raise ZyteTransportError(f"Zyte networkCapture item {ordinal} must be an object")
        if item.get("url") != url:
            continue
        encoded = item.get("httpResponseBody")
        if not isinstance(encoded, str):
            raise ZyteTransportError("Zyte networkCapture item omitted httpResponseBody")
        try:
            body = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise ZyteTransportError("Zyte returned invalid base64 captured bytes") from None
        interception = item.get("interceptionStatus")
        if interception is not None and (not isinstance(interception, dict) or interception.get("status") != "success"):
            raise ZyteTransportError("Zyte networkCapture item did not intercept the response successfully")
        # Measured 2026-11-09: an item states statusCode, url, a ``headers``
        # object (lower-case names), interceptionStatus, and echoes its filter
        # and request; only the status and Content-Type are read here.
        stated: dict[str, Any] = {"fields": tuple(sorted(str(name) for name in item)), "url": item.get("url")}
        if item.get("statusCode") is not None:
            stated["statusCode"] = item["statusCode"]
        headers = item.get("headers")
        if headers is not None:
            if not isinstance(headers, dict) or not all(isinstance(value, str) for value in headers.values()):
                raise ZyteTransportError("Zyte networkCapture headers must be an object of strings")
            stated["contentType"] = {name.casefold(): value for name, value in headers.items()}.get("content-type")
        bodies[body] = stated
    if not bodies:
        raise ZyteTransportError("Zyte session captured no response for the exact target URL")
    if len(bodies) > 1:
        raise ZyteTransportError("Zyte session captured more than one different response for the target URL")
    [(body, stated)] = bodies.items()
    return body, stated


def _require_browser_canonical(url: str) -> None:
    """Refuse a target the browser would rewrite before fetching; its capture could never equal it."""
    parts = urlsplit(url)
    default = _DEFAULT_PORTS.get(parts.scheme)
    path_segments = parts.path.split("/")
    if (
        parts.fragment
        or "#" in url
        or parts.netloc != parts.netloc.lower()
        or parts.scheme != parts.scheme.lower()
        or parts.username is not None
        or (default is not None and parts.port == default)
        or not parts.path.startswith("/")
        or "." in path_segments
        or ".." in path_segments
        or not _URL_KEPT.fullmatch(parts.path + ("?" + parts.query if parts.query else ""))
    ):
        raise ZyteTransportError(
            "Zyte session target must be in the browser's own form (no fragment, lower-case host, no default "
            "port or dot segment, nothing it would percent-encode)"
        )


def _target_answer(
    value: dict[str, Any],
    *,
    url: str,
    mode: str,
    max_bytes: int,
    secrets: tuple[str, ...],
    request_id: str | None,
) -> tuple[str, str | None, int | None, bytes]:
    """The target's final URL, media type, stated length and exact bytes, refused when unproven, reflected or over
    bound."""
    # A final URL the provider did not state is unproven; defaulting it to the
    # requested URL would make every caller's final-URL check agree with itself.
    resolved_url = value.get("url")
    if not isinstance(resolved_url, str):
        raise ZyteTransportError("Zyte response omitted the target's final URL")
    absolute_public_http_url(resolved_url, label="resolved target URL", error_type=ZyteTransportError)
    if mode == HTTP_RESPONSE_BODY:
        encoded_body = value.get("httpResponseBody")
        if not isinstance(encoded_body, str):
            raise ZyteTransportError("Zyte response omitted httpResponseBody")
        content_type, content_length = _target_headers(value.get("httpResponseHeaders"))
        try:
            body = base64.b64decode(encoded_body, validate=True)
        except (ValueError, binascii.Error):
            raise ZyteTransportError("Zyte returned invalid base64 target bytes") from None
    else:
        rendered = value.get("browserHtml")
        if not isinstance(rendered, str):
            raise ZyteTransportError("Zyte response omitted browserHtml")
        # No Content-Type is stated, and inventing one would describe a
        # rendered DOM as a publisher's declared media type.
        content_type = content_length = None
        body = rendered.encode("utf-8")
    refuse_reflected_credential(
        body,
        secrets=secrets,
        metadata=(url, resolved_url, content_type or "", request_id or ""),
        error_type=ZyteTransportError,
        message="Zyte target response contains a reflected transport credential",
    )
    refuse_oversized_target(body, url=url, max_bytes=max_bytes, provider=_PROVIDER, error_type=ZyteTransportError)
    return resolved_url, content_type, content_length, body


__all__ = [
    "BROWSER_HTML",
    "HTTP_RESPONSE_BODY",
    "MODES",
    "NETWORK_CAPTURE",
    "SESSION_PAGE_BYTES",
    "ZYTE_API_URL",
    "ZYTE_TOKEN_ENV",
    "ZyteHttpFetcher",
    "ZyteHttpResponse",
    "ZyteTransportError",
    "require_zyte_token_from_environment",
    "validate_zyte_token",
]
