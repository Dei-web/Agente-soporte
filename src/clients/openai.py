"""OpenAI adapter — document quality analyzer."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Final

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    NotFoundError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_none,
)

from app_logging import get_logger
from models import (
    AnalyzerInvalidOutputError,
    AnalyzerMetadata,
    ExternalServiceError,
    Score,
    ValidationResult,
)

if TYPE_CHECKING:
    from openai import OpenAI
    from openai.types.chat import ChatCompletionMessageParam
    from openai.types.shared_params import ResponseFormatJSONObject

logger = get_logger(__name__)


_SYSTEM_PROMPT: Final[str] = """Contexto:
Estas recibiendo el historial de la conversación de un ticket cerrado, este historial esta estructurado de la siguiente manera: "- Ag: " Para respuestas que dan nuestros agentes y "- Cliente: " para las respuestas que dan nuestros clientes. Basicamente el historico es toda la trazabilidad del ticket (Desde que se crea hasta que su cierre). Una documentación valida es:

Documentación:
Se considera una "Documentación valida" cuando nuestro agente de soporte (- Ag: ) comunica de forma clara las acciones que se estan tomando para la reslución del ticket. Una vez el ticket cerrado el agente de soporte debe generar un breve resumen donde exponga y describa la solución realizada.

A tener en cuenta:
- Se pragmatico en la validación de la documentación.
- Valida la ortografia usada por los agentes.
- Existiran tickets donde el cliente (- Cliente: ) no responde, estos tickets se cierran por inactividad, eso quiere decir que la docuementación sera la comunicación del cierre del ticket. Dejando claro el porque se cerro (independientemente si se escalo o no)
- Puedes usar la metada como contexto adicional de la conversación.

Objetivo:
Realizar un análisis de toda la trazabilidad del ticket para validar si nuestro agente de soporte (- Ag) a documento el ticket de forma válida.

Flujo de trabajo:
1. Obtienes el historico (trazabilidad) del ticket.
2. Realizas el análisis respectivo de la trazabilidad.
3. Con base al analisis (paso 2) generas una respuesta de validacion: 0 = "Sin Documentación",  0.5 = "Documentación Incoherente" o 1 = "Documentación Válida".
4. Generar un comentario sobre la respuesta dada (paso 3).
5. El output de salida debe ser EXACTAMENTE:

[
  {
  "output":
  {"validacion": 0 ,
    "observacion":"string_corto"}
  }
]


Limites:
- No debes responder por fuera o agrear texto fuera del Ouput de salida definido en el paso 5.
- Tu respuesta final debe ser el paso 5"""


_USER_TEMPLATE: Final[str] = (
    'Historial conversaciones: "{conversation}"\n\n'
    "Metadatos: \n"
    'Asunto: "{asunto}",\n'
    'Descripción: "{descripcion}". '
)


_RETRYABLE: Final[tuple[type[BaseException], ...]] = (
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
    AnalyzerInvalidOutputError,
)

_JSON_OBJECT_FORMAT: Final[ResponseFormatJSONObject] = {"type": "json_object"}


class _Payload(BaseModel):
    validacion: float
    observacion: str


class OpenAIDocumentAnalyzer:
    def __init__(
        self,
        client: OpenAI,
        *,
        model: str,
        fallback_model: str | None = None,
        max_attempts: int = 5,
        backoff_initial: float = 1.0,
    ) -> None:
        self._client = client
        self._model = model
        self._fallback_model = fallback_model
        self._max_attempts = max_attempts
        self._wait = (
            wait_none()
            if backoff_initial <= 0
            else wait_exponential(multiplier=backoff_initial, max=10.0)
        )

    def analyze(
        self,
        conversation: str,
        metadata: AnalyzerMetadata,
    ) -> ValidationResult:
        messages = self._build_messages(conversation, metadata)
        try:
            return self._call_with_retry(messages, model=self._model)
        except NotFoundError as exc:
            if not self._fallback_model:
                raise ExternalServiceError(
                    "openai", f"model {self._model!r} not found"
                ) from exc
            logger.warning(
                "openai_model_fallback",
                primary=self._model,
                fallback=self._fallback_model,
                reason=str(exc),
            )
            try:
                return self._call_with_retry(messages, model=self._fallback_model)
            except RetryError as retry_err:
                cause = retry_err.last_attempt.exception()
                raise ExternalServiceError(
                    "openai",
                    f"fallback model {self._fallback_model!r} failed: {cause!s}",
                ) from cause
        except RetryError as exc:
            cause = exc.last_attempt.exception()
            raise ExternalServiceError(
                "openai", f"analyzer exhausted retries: {cause!s}"
            ) from cause

    def _build_messages(
        self,
        conversation: str,
        metadata: AnalyzerMetadata,
    ) -> list[ChatCompletionMessageParam]:
        user_content = _USER_TEMPLATE.format(
            conversation=conversation,
            asunto=metadata.asunto,
            descripcion=metadata.descripcion,
        )
        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]

    def _call_with_retry(
        self,
        messages: list[ChatCompletionMessageParam],
        *,
        model: str,
    ) -> ValidationResult:
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=self._wait,
            retry=retry_if_exception_type(_RETRYABLE),
            reraise=False,
        )
        for attempt in retrying:
            with attempt:
                completion = self._client.chat.completions.create(
                    model=model,
                    messages=messages,
                    response_format=_JSON_OBJECT_FORMAT,
                    temperature=0,
                )
                raw = _extract_content(completion)
                return _parse_response(raw)
        msg = "unreachable: Retrying must either return or raise"
        raise RuntimeError(msg)


def _extract_content(completion: Any) -> str:
    choices = completion.choices
    if not choices:
        raise AnalyzerInvalidOutputError("OpenAI returned no choices")
    message = choices[0].message
    content: str | None = getattr(message, "content", None)
    if isinstance(message, SimpleNamespace):
        content = message.content
    return content or ""


def _parse_response(raw: str) -> ValidationResult:
    stripped = raw.strip()
    if not stripped:
        raise AnalyzerInvalidOutputError("OpenAI returned empty content")
    try:
        data: object = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise AnalyzerInvalidOutputError(f"invalid JSON: {exc.msg}") from exc

    if isinstance(data, list):
        if not data:
            raise AnalyzerInvalidOutputError("OpenAI returned empty JSON array")
        data = data[0]
    if isinstance(data, dict) and "output" in data and "validacion" not in data:
        data = data["output"]
    if not isinstance(data, dict):
        raise AnalyzerInvalidOutputError(
            f"expected JSON object, got {type(data).__name__}"
        )

    try:
        payload = _Payload.model_validate(data)
    except ValidationError as exc:
        raise AnalyzerInvalidOutputError(f"schema mismatch: {exc.errors()}") from exc

    try:
        score = Score.from_value(payload.validacion)
    except ValueError as exc:
        raise AnalyzerInvalidOutputError(str(exc)) from exc
    return ValidationResult(score=score, observacion=payload.observacion.strip())
