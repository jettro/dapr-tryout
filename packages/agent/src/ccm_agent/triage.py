"""OpenAI-backed triage logic for the agent service."""

from __future__ import annotations

import json

from ccm_common.dapr_client import get_secret
from ccm_common.logging import get_logger
from ccm_common.models import CasePriority, IntakeEvent, TriageResult
from ccm_common.settings import get_settings
from openai import OpenAI
from pydantic import ValidationError

logger = get_logger("ccm.agent")

SYSTEM_PROMPT = """You are a triage agent for a case management system.
Given an incoming case (subject + body), classify and pre-process it.
Respond with a compact, professional analysis. Choose a priority based on
urgency and business impact. Suggest which internal team should handle it
(one of: support, billing, technical, legal, sales, operations). Provide a
short suggested reply the human handler can send to the reporter. Set
requires_human to true when the case needs human judgement (legal, refunds,
angry customers, ambiguity)."""

# JSON schema used with OpenAI structured outputs so we always get valid data.
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "category": {"type": "string"},
        "priority": {"type": "string", "enum": [p.value for p in CasePriority]},
        "summary": {"type": "string"},
        "suggested_team": {"type": "string"},
        "suggested_reply": {"type": "string"},
        "requires_human": {"type": "boolean"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "category",
        "priority",
        "summary",
        "suggested_team",
        "suggested_reply",
        "requires_human",
        "tags",
    ],
}


class TriageAgent:
    """Wraps the OpenAI client and turns a case into a :class:`TriageResult`."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client: OpenAI | None = None

    def _resolve_api_key(self) -> str:
        # Prefer an explicit env var; otherwise fall back to the Dapr secret store.
        if self.settings.openai_api_key:
            return self.settings.openai_api_key
        secret = get_secret(
            self.settings.openai_secret_name,
            self.settings.openai_secret_key,
            self.settings,
        )
        if not secret:
            raise RuntimeError(
                "OPENAI_API_KEY is not configured (env or Dapr secret store)."
            )
        return secret

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = OpenAI(api_key=self._resolve_api_key())
        return self._client

    def triage(self, event: IntakeEvent) -> TriageResult:
        user_content = (
            f"Channel: {event.channel}\n"
            f"Reporter: {event.reporter or 'unknown'}\n"
            f"Subject: {event.subject}\n\n"
            f"Body:\n{event.body or '(no body)'}"
        )
        logger.info("Triaging case %s with model %s", event.case_id, self.settings.openai_model)
        completion = self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "triage_result",
                    "strict": True,
                    "schema": _SCHEMA,
                },
            },
            temperature=0.2,
        )
        raw = completion.choices[0].message.content or "{}"
        try:
            return TriageResult.model_validate_json(raw)
        except ValidationError:
            # Best-effort coercion if the model returned slightly-off data.
            data = json.loads(raw)
            data.setdefault("tags", [])
            return TriageResult.model_validate(data)
