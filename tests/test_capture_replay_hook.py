"""A transport's ``replay_response`` hook must be callable, or configuration refuses."""

import pytest

from spicy_docs.transport.capture import BoundedHttpCapture


def test_non_callable_replay_hook_refuses_at_construction():
    class FakeTransport:
        replay_response = "not callable"

    with pytest.raises(TypeError, match="replay_response must be callable"):
        BoundedHttpCapture(
            max_requests=2,
            timeout_seconds=1,
            min_request_interval_seconds=0,
            user_agent="test",
            error_type=ValueError,
            transport=FakeTransport(),
            clock=lambda: 0,
        )
