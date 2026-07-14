"""Freshservice HTTP client — API calls, DTOs and port types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from app_logging import get_logger
from http_client import (
    HttpClientConfig,
    make_http_client,
    retry_idempotent_http,
)
from models import ExternalServiceError

if TYPE_CHECKING:
    import httpx

logger = get_logger(__name__)

_PER_PAGE = 100


# ─────────────────────────── port DTOs ───────────────────────────


@dataclass(frozen=True)
class TicketSummary:
    ticket_id: int
    status: int
    type: str | None
    subject: str
    description_text: str
    responder_id: int | None
    requester_id: int | None
    created_at: str
    updated_at: str
    custom_fields: dict[str, object]
    raw: dict[str, object]


@dataclass(frozen=True)
class AgentInfo:
    agent_id: int
    first_name: str
    last_name: str
    email: str

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


@dataclass(frozen=True)
class ConversationMessage:
    conversation_id: int
    user_id: int | None
    incoming: bool
    from_email: str | None
    to_emails: tuple[str, ...]
    body_text: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class StatusChoice:
    status_id: int
    label: str
    display_label: str = ""
    is_default: bool = False


# ─────────────────────────── internal pydantic DTOs ───────────────────────────


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class TicketDTO(_Tolerant):
    id: int
    status: int
    type: str | None = None
    subject: str = ""
    description_text: str = ""
    responder_id: int | None = None
    requester_id: int | None = None
    created_at: str = ""
    updated_at: str = ""
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class TicketResponseDTO(_Tolerant):
    ticket: TicketDTO


class TicketListResponseDTO(_Tolerant):
    tickets: list[TicketDTO] = Field(default_factory=list)


class AgentDTO(_Tolerant):
    id: int
    first_name: str = ""
    last_name: str = ""
    email: str = ""


class AgentResponseDTO(_Tolerant):
    agent: AgentDTO


class ConversationDTO(_Tolerant):
    id: int
    user_id: int | None = None
    incoming: bool = False
    from_email: str | None = None
    to_emails: list[str] = Field(default_factory=list)
    body_text: str = ""
    created_at: str = ""
    updated_at: str = ""


class ConversationsResponseDTO(_Tolerant):
    conversations: list[ConversationDTO] = Field(default_factory=list)


class TicketFieldDTO(_Tolerant):
    id: int | None = None
    name: str = ""
    label: str = ""
    field_type: str = ""
    default: bool = False
    choices: Any = None


class TicketFieldsResponseDTO(_Tolerant):
    ticket_fields: list[TicketFieldDTO] = Field(default_factory=list)


# ─────────────────────────── HTTP client ───────────────────────────


class FreshserviceHTTPClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout_seconds: float = 30.0,
        requests_per_minute: int = 60,
    ) -> None:
        self._config = HttpClientConfig(
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            requests_per_minute=requests_per_minute,
        )
        self._client = make_http_client(self._config, auth=(api_key, "X"))

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> FreshserviceHTTPClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @retry_idempotent_http()
    def get_ticket(self, ticket_id: int, *, include_conversations: bool = False) -> TicketSummary:
        params: dict[str, str] = {}
        if include_conversations:
            params["include"] = "conversations"
        response = self._client.get(f"/tickets/{ticket_id}", params=params)
        self._raise_for_status(response, context=f"get_ticket({ticket_id})")
        parsed = TicketResponseDTO.model_validate(response.json())
        return _to_ticket_summary(parsed.ticket.model_dump(), raw=response.json().get("ticket", {}))

    @retry_idempotent_http()
    def list_by_filter(self, query: str, page: int) -> tuple[list[TicketSummary], bool]:
        params = {"query": query, "per_page": str(_PER_PAGE), "page": str(page)}
        response = self._client.get("/tickets/filter", params=params)
        self._raise_for_status(response, context=f"list_by_filter(page={page})")
        body = response.json()
        parsed = TicketListResponseDTO.model_validate(body)
        raw_tickets = body.get("tickets", []) if isinstance(body, dict) else []
        summaries = [
            _to_ticket_summary(t.model_dump(), raw=raw_t)
            for t, raw_t in zip(parsed.tickets, raw_tickets, strict=False)
        ]
        has_more = len(parsed.tickets) == _PER_PAGE
        return summaries, has_more

    @retry_idempotent_http()
    def patch_custom_field(self, ticket_id: int, field: str, value: object) -> None:
        payload = {"custom_fields": {field: value}}
        response = self._client.patch(f"/tickets/{ticket_id}", json=payload)
        self._raise_for_status(response, context=f"patch_custom_field({ticket_id},{field})")

    @retry_idempotent_http()
    def get_agent(self, agent_id: int) -> AgentInfo:
        response = self._client.get(f"/agents/{agent_id}")
        self._raise_for_status(response, context=f"get_agent({agent_id})")
        parsed = AgentResponseDTO.model_validate(response.json())
        return AgentInfo(
            agent_id=parsed.agent.id,
            first_name=parsed.agent.first_name,
            last_name=parsed.agent.last_name,
            email=parsed.agent.email,
        )

    @retry_idempotent_http()
    def get_conversations(self, ticket_id: int) -> list[ConversationMessage]:
        response = self._client.get(f"/tickets/{ticket_id}/conversations")
        self._raise_for_status(response, context=f"get_conversations({ticket_id})")
        parsed = ConversationsResponseDTO.model_validate(response.json())
        return [
            ConversationMessage(
                conversation_id=c.id,
                user_id=c.user_id,
                incoming=c.incoming,
                from_email=c.from_email,
                to_emails=tuple(c.to_emails),
                body_text=c.body_text,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in parsed.conversations
        ]

    @retry_idempotent_http()
    def get_status_choices(self) -> list[StatusChoice]:
        response = self._client.get("/ticket_form_fields")
        self._raise_for_status(response, context="get_status_choices")
        parsed = TicketFieldsResponseDTO.model_validate(response.json())
        for field in parsed.ticket_fields:
            if field.name in {"status", "default_status"} or field.label.lower() == "status":
                return _parse_choices(field.choices)
        logger.warning("status_field_not_found", available=[f.name for f in parsed.ticket_fields])
        return []

    @staticmethod
    def _raise_for_status(response: httpx.Response, *, context: str) -> None:
        if response.is_success:
            return
        msg = f"{context} -> HTTP {response.status_code}: {response.text[:200]}"
        logger.error("freshservice_error", status=response.status_code, context=context)
        raise ExternalServiceError("freshservice", msg)


# ─────────────────────────── parsing helpers ───────────────────────────


def _to_ticket_summary(d: dict[str, Any], *, raw: dict[str, Any]) -> TicketSummary:
    return TicketSummary(
        ticket_id=int(d["id"]),
        status=int(d["status"]),
        type=d.get("type"),
        subject=d.get("subject", ""),
        description_text=d.get("description_text", ""),
        responder_id=d.get("responder_id"),
        requester_id=d.get("requester_id"),
        created_at=d.get("created_at", ""),
        updated_at=d.get("updated_at", ""),
        custom_fields=d.get("custom_fields") or {},
        raw=raw,
    )


def _parse_choices(raw: Any) -> list[StatusChoice]:
    if raw is None:
        return []
    choices: list[StatusChoice] = []
    if isinstance(raw, dict):
        for label, value in raw.items():
            sid = _coerce_status_id(value)
            if sid is not None:
                choices.append(StatusChoice(status_id=sid, label=str(label)))
        return _dedupe_sorted(choices)
    if isinstance(raw, list):
        for entry in raw:
            sid, label, display = _coerce_choice(entry)
            if sid is not None and label is not None:
                choices.append(
                    StatusChoice(status_id=sid, label=label, display_label=display or "")
                )
        return _dedupe_sorted(choices)
    logger.warning("unknown_choices_shape", type=type(raw).__name__)
    return []


def _coerce_status_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    if isinstance(value, list) and value:
        return _coerce_status_id(value[0])
    return None


def _coerce_choice(entry: Any) -> tuple[int | None, str | None, str | None]:
    if isinstance(entry, dict):
        sid = _coerce_status_id(entry.get("id"))
        if sid is None:
            sid = _coerce_status_id(entry.get("value"))
        label = entry.get("value") or entry.get("name") or entry.get("label")
        if not isinstance(label, str):
            label = str(label) if label is not None else None
        display = entry.get("requester_display_value") or entry.get("display_name")
        if display is not None and not isinstance(display, str):
            display = str(display)
        return sid, label, display
    if isinstance(entry, list | tuple) and entry:
        first, *rest = entry
        if isinstance(first, int) and rest:
            return first, str(rest[0]), None
        if isinstance(first, str) and rest:
            return _coerce_status_id(rest[0]), first, None
        if isinstance(first, str) and not rest:
            return None, first, None
    return None, None, None


def _dedupe_sorted(choices: list[StatusChoice]) -> list[StatusChoice]:
    seen: dict[int, StatusChoice] = {}
    for c in choices:
        seen.setdefault(c.status_id, c)
    return sorted(seen.values(), key=lambda x: x.status_id)


FreshserviceClient = FreshserviceHTTPClient
