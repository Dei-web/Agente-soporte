"""Microsoft Graph Outlook notifier."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Final

import httpx

from app_logging import get_logger
from models import ExternalServiceError

if TYPE_CHECKING:
    from msal import ConfidentialClientApplication

logger = get_logger(__name__)

_GRAPH_BASE: Final[str] = "https://graph.microsoft.com/v1.0"
_GRAPH_SCOPE: Final[tuple[str, ...]] = (
    "https://graph.microsoft.com/.default",
)
_HTTP_BAD_REQUEST: Final[int] = 400


class BodyType(Enum):
    TEXT = "text"
    HTML = "html"


@dataclass(frozen=True)
class EmailAttachment:
    filename: str
    content: bytes
    content_type: str = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


@dataclass(frozen=True)
class EmailMessage:
    to: tuple[str, ...]
    subject: str
    body: str
    cc: tuple[str, ...] = ()
    body_type: BodyType = BodyType.TEXT
    attachments: tuple[EmailAttachment, ...] = field(default_factory=tuple)


class NotifierSendError(ExternalServiceError):
    def __init__(self, message: str) -> None:
        super().__init__("outlook", message)


class NotifierAuthError(ExternalServiceError):
    def __init__(self, message: str) -> None:
        super().__init__("outlook", message)


class GraphOutlookNotifier:
    def __init__(
        self,
        *,
        msal_app: ConfidentialClientApplication,
        sender: str,
        http_client: httpx.Client,
        save_to_sent_items: bool = True,
    ) -> None:
        if not sender:
            raise ValueError("sender must be a non-empty email address")
        self._msal = msal_app
        self._sender = sender
        self._client = http_client
        self._save_to_sent = save_to_sent_items

    def send(self, message: EmailMessage) -> None:
        if not message.to:
            raise ValueError("EmailMessage.to must contain at least one recipient")
        token = self._acquire_token()
        payload = self._build_payload(message)
        url = f"{_GRAPH_BASE}/users/{self._sender}/sendMail"
        try:
            resp = self._client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
        except httpx.HTTPError as err:
            raise NotifierSendError(f"Graph sendMail network error: {err}") from err
        if resp.status_code >= _HTTP_BAD_REQUEST:
            raise NotifierSendError(
                f"Graph sendMail {resp.status_code}: {resp.text[:500]}"
            )
        logger.info(
            "outlook_sent",
            recipients=list(message.to),
            cc=list(message.cc),
            subject=message.subject,
            attachments=len(message.attachments),
        )

    def _acquire_token(self) -> str:
        result = self._msal.acquire_token_for_client(scopes=list(_GRAPH_SCOPE))
        if not isinstance(result, dict) or "access_token" not in result:
            error = (
                result.get("error_description") if isinstance(result, dict) else result
            )
            raise NotifierAuthError(f"MSAL token acquisition failed: {error!r}")
        return str(result["access_token"])

    def _build_payload(self, message: EmailMessage) -> dict[str, object]:
        body_content_type = "Text" if message.body_type.value == "text" else "HTML"
        recipients = [{"emailAddress": {"address": addr}} for addr in message.to]
        cc_recipients = [{"emailAddress": {"address": addr}} for addr in message.cc]
        attachments = [
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": att.filename,
                "contentType": att.content_type,
                "contentBytes": base64.b64encode(att.content).decode("ascii"),
            }
            for att in message.attachments
        ]
        return {
            "message": {
                "subject": message.subject,
                "body": {
                    "contentType": body_content_type,
                    "content": message.body,
                },
                "toRecipients": recipients,
                "ccRecipients": cc_recipients,
                "attachments": attachments,
            },
            "saveToSentItems": self._save_to_sent,
        }


def build_msal_app(
    *,
    tenant_id: str,
    client_id: str,
    client_secret: str,
) -> ConfidentialClientApplication:
    from msal import ConfidentialClientApplication  # noqa: PLC0415

    return ConfidentialClientApplication(
        client_id=client_id,
        client_credential=client_secret,
        authority=f"https://login.microsoftonline.com/{tenant_id}",
    )
