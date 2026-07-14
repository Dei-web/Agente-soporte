"""Unit tests for :class:`GraphOutlookNotifier`."""

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import httpx
import pytest

from clients.outlook import (
    BodyType,
    EmailAttachment,
    EmailMessage,
    GraphOutlookNotifier,
    NotifierAuthError,
    NotifierSendError,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def _msg(
    *,
    to: tuple[str, ...] = ("ada@x.com",),
    cc: tuple[str, ...] = (),
    body_type: BodyType = BodyType.TEXT,
    attachments: tuple[EmailAttachment, ...] = (),
) -> EmailMessage:
    return EmailMessage(
        to=to, cc=cc, subject="Subj", body="Hola",
        body_type=body_type, attachments=attachments,
    )


def _mock_msal(token: str = "fake-token") -> MagicMock:
    msal = MagicMock()
    msal.acquire_token_for_client.return_value = {"access_token": token}
    return msal


def _http_client_with_handler(
    handler: Callable[[httpx.Request], httpx.Response],
) -> httpx.Client:
    transport = httpx.MockTransport(handler)
    return httpx.Client(transport=transport, timeout=5.0)


class TestSenderValidation:
    def test_empty_sender_raises(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            GraphOutlookNotifier(
                msal_app=_mock_msal(),
                sender="",
                http_client=httpx.Client(),
            )


class TestSend:
    def test_no_recipients_raises(self) -> None:
        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=httpx.Client(),
        )
        with pytest.raises(ValueError, match="at least one recipient"):
            notifier.send(_msg(to=()))

    def test_success_posts_to_graph_with_token(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["auth"] = request.headers.get("Authorization")
            captured["body"] = request.read()
            return httpx.Response(202)

        client = _http_client_with_handler(handler)
        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal("abc"),
            sender="bot@x.com",
            http_client=client,
        )
        notifier.send(_msg())
        assert captured["url"].endswith("/users/bot@x.com/sendMail")
        assert captured["auth"] == "Bearer abc"

    def test_payload_includes_attachments_base64(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["payload"] = json.loads(request.read())
            return httpx.Response(202)

        client = _http_client_with_handler(handler)
        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=client,
        )
        att = EmailAttachment(filename="report.xlsx", content=b"PK\x03\x04xxx")
        notifier.send(_msg(attachments=(att,)))
        msg = captured["payload"]["message"]
        assert msg["subject"] == "Subj"
        assert msg["body"]["contentType"] == "Text"
        assert msg["toRecipients"] == [
            {"emailAddress": {"address": "ada@x.com"}}
        ]
        attachments = msg["attachments"]
        assert len(attachments) == 1
        a = attachments[0]
        assert a["@odata.type"] == "#microsoft.graph.fileAttachment"
        assert a["name"] == "report.xlsx"
        assert a["contentBytes"] == base64.b64encode(b"PK\x03\x04xxx").decode("ascii")

    def test_html_body_type_routes_to_html(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["payload"] = json.loads(request.read())
            return httpx.Response(202)

        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=_http_client_with_handler(handler),
        )
        notifier.send(_msg(body_type=BodyType.HTML))
        assert captured["payload"]["message"]["body"]["contentType"] == "HTML"

    def test_400_response_raises_send_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, text="bad request")

        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=_http_client_with_handler(handler),
        )
        with pytest.raises(NotifierSendError):
            notifier.send(_msg())

    def test_network_error_raises_send_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom")

        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=_http_client_with_handler(handler),
        )
        with pytest.raises(NotifierSendError):
            notifier.send(_msg())

    def test_msal_failure_raises_auth_error(self) -> None:
        msal = MagicMock()
        msal.acquire_token_for_client.return_value = {
            "error": "invalid_client",
            "error_description": "creds wrong",
        }
        notifier = GraphOutlookNotifier(
            msal_app=msal,
            sender="bot@x.com",
            http_client=httpx.Client(),
        )
        with pytest.raises(NotifierAuthError):
            notifier.send(_msg())

    def test_cc_recipients_passed_through(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["payload"] = json.loads(request.read())
            return httpx.Response(202)

        notifier = GraphOutlookNotifier(
            msal_app=_mock_msal(),
            sender="bot@x.com",
            http_client=_http_client_with_handler(handler),
        )
        notifier.send(_msg(cc=("a@x.com", "b@x.com")))
        cc = captured["payload"]["message"]["ccRecipients"]
        assert cc == [
            {"emailAddress": {"address": "a@x.com"}},
            {"emailAddress": {"address": "b@x.com"}},
        ]
