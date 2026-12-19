"""Hindsight Cloud memory integration using the official hindsight-client SDK."""

from __future__ import annotations

import os
import re
import time
from typing import Any

from hindsight_client import Hindsight
from hindsight_client_api import exceptions as hindsight_exceptions


class MemoryServiceError(RuntimeError):
    """Raised when Hindsight configuration or API calls fail."""


class MemoryService:
    """Handles persistent customer memory operations via Hindsight retain() and recall()."""

    def __init__(self) -> None:
        self.api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
        self.base_url = (
            os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
            or "https://api.hindsight.vectorize.io"
        )
        self.bank_id = os.getenv("HINDSIGHT_BANK_ID", "").strip()
        self._client: Hindsight | None = None

    def close(self) -> None:
        """Close underlying Hindsight client session if initialized."""
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def reload_env(self) -> None:
        """Refresh configuration from environment variables when values change."""
        new_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
        new_url = (
            os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
            or "https://api.hindsight.vectorize.io"
        )
        new_bank = os.getenv("HINDSIGHT_BANK_ID", "").strip()
        if (new_key, new_url, new_bank) != (self.api_key, self.base_url, self.bank_id):
            self.close()
            self.api_key = new_key
            self.base_url = new_url
            self.bank_id = new_bank

    def missing_env_vars(self) -> list[str]:
        """Return any required Hindsight environment variables that are unset."""
        missing: list[str] = []
        is_local = "127.0.0.1" in self.base_url or "localhost" in self.base_url
        if not is_local and not self.api_key:
            missing.append("HINDSIGHT_API_KEY")
        if not self.base_url:
            missing.append("HINDSIGHT_BASE_URL")
        if not self.bank_id:
            missing.append("HINDSIGHT_BANK_ID")
        return missing

    def _get_client(self) -> Hindsight:
        missing = self.missing_env_vars()
        if missing:
            raise MemoryServiceError(
                "Hindsight is not configured. Missing environment variable(s): "
                + ", ".join(missing)
                + ". Add them to your .env file and restart RecallDesk AI."
            )
        if self._client is None:
            self._client = Hindsight(
                base_url=self.base_url,
                api_key=self.api_key or None,
                timeout=60.0,
            )
        return self._client

    @staticmethod
    def _customer_tag(customer_id: str) -> str:
        return f"customer:{customer_id.strip()}"

    @staticmethod
    def _serialize_recall_item(item: Any) -> dict[str, Any]:
        """Convert a Hindsight RecallResult object into a JSON-serializable dict."""
        scores = getattr(item, "scores", None)
        if scores is not None and hasattr(scores, "model_dump"):
            scores = scores.model_dump()
        elif not isinstance(scores, dict):
            scores = {}

        entities = getattr(item, "entities", None) or []
        serialized_entities: list[str] = []
        for ent in entities:
            if isinstance(ent, str):
                serialized_entities.append(ent)
            elif hasattr(ent, "name"):
                serialized_entities.append(str(ent.name))
            elif isinstance(ent, dict) and "name" in ent:
                serialized_entities.append(str(ent["name"]))

        return {
            "id": str(getattr(item, "id", "") or ""),
            "text": str(getattr(item, "text", "") or ""),
            "type": str(getattr(item, "type", "memory") or "memory"),
            "context": str(getattr(item, "context", "") or ""),
            "occurred_start": str(getattr(item, "occurred_start", "") or ""),
            "mentioned_at": str(getattr(item, "mentioned_at", "") or ""),
            "document_id": str(getattr(item, "document_id", "") or ""),
            "tags": list(getattr(item, "tags", None) or []),
            "metadata": dict(getattr(item, "metadata", None) or {}),
            "entities": serialized_entities,
            "scores": scores,
        }

    def _format_hindsight_exception(self, exc: Exception) -> str:
        """Translate Hindsight SDK exceptions into clear, actionable messages."""
        detail = str(exc)
        if isinstance(exc, hindsight_exceptions.UnauthorizedException):
            return (
                "Hindsight Cloud rejected your API key (401 Unauthorized). "
                "Verify HINDSIGHT_API_KEY in .env."
            )
        if isinstance(exc, hindsight_exceptions.ForbiddenException):
            if "scoped to the inference API" in detail:
                return (
                    "Your HINDSIGHT_API_KEY is scoped to the Inference API only and cannot access "
                    "Hindsight Cloud memory (retain/recall). Create a Hindsight Cloud API key in "
                    "https://ui.hindsight.vectorize.io/ and update HINDSIGHT_API_KEY in .env."
                )
            return (
                "Hindsight Cloud denied access (403 Forbidden). "
                "Check that your HINDSIGHT_API_KEY has permission for HINDSIGHT_BANK_ID."
            )
        if isinstance(exc, hindsight_exceptions.NotFoundException):
            return (
                f"Hindsight memory bank '{self.bank_id}' was not found (404). "
                "Verify HINDSIGHT_BANK_ID in .env or create the bank in Hindsight Cloud."
            )
        if isinstance(exc, hindsight_exceptions.ApiException):
            status = getattr(exc, "status", "unknown")
            if status == 402 or "Insufficient credits" in detail:
                return (
                    "Hindsight Cloud returned 402 (Insufficient credits). "
                    "Claim free starter credits or check billing in https://ui.hindsight.vectorize.io/, "
                    "or switch HINDSIGHT_BASE_URL in .env to a local Hindsight API server."
                )
            return f"Hindsight API error ({status}): {exc.reason or exc}"
        return f"Hindsight connection error: {exc}"

    def check_connection(self) -> dict[str, Any]:
        """Verify Hindsight configuration and live connectivity to the configured bank."""
        missing = self.missing_env_vars()
        if missing:
            return {
                "configured": False,
                "connected": False,
                "bank_id": self.bank_id,
                "base_url": self.base_url,
                "missing": missing,
                "message": "Missing: " + ", ".join(missing),
            }
        try:
            client = self._get_client()
            start = time.perf_counter()
            try:
                client.get_bank_config(bank_id=self.bank_id)
            except hindsight_exceptions.NotFoundException:
                client.create_bank(
                    bank_id=self.bank_id,
                    name="RecallDesk AI Support Memory",
                    mission=(
                        "Remember customer identities, communication preferences, "
                        "technical problems, complaints, and successful solutions."
                    ),
                )
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            is_local = "127.0.0.1" in self.base_url or "localhost" in self.base_url
            return {
                "configured": True,
                "connected": True,
                "bank_id": self.bank_id,
                "base_url": self.base_url,
                "latency_ms": elapsed_ms,
                "message": (
                    "Connected (Local Hindsight + pg0)"
                    if is_local
                    else "Connected to Hindsight Cloud"
                ),
            }
        except Exception as exc:
            return {
                "configured": True,
                "connected": False,
                "bank_id": self.bank_id,
                "base_url": self.base_url,
                "message": self._format_hindsight_exception(exc),
            }

    def recall_customer_memories(
        self,
        customer_id: str,
        user_message: str,
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        """Retrieve relevant memories for a specific customer ID using Hindsight recall()."""
        client = self._get_client()
        customer_tag = self._customer_tag(customer_id)
        query = (
            f"Customer {customer_id} identity, name, business, communication preferences, "
            f"past technical problems, complaints, and successful solutions related to: {user_message}"
        )

        start = time.perf_counter()
        try:
            response = client.recall(
                bank_id=self.bank_id,
                query=query,
                max_tokens=max_tokens,
                budget="mid",
                tags=[customer_tag],
                tags_match="all_strict",
                include_entities=True,
            )
        except Exception as exc:
            raise MemoryServiceError(self._format_hindsight_exception(exc)) from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        raw_results = getattr(response, "results", None) or []
        memories = [self._serialize_recall_item(item) for item in raw_results]

        return {
            "memories": memories,
            "count": len(memories),
            "duration_ms": elapsed_ms,
            "bank_id": self.bank_id,
            "customer_tag": customer_tag,
        }

    def reflect_customer_brief(self, customer_id: str) -> dict[str, Any]:
        """Synthesize an executive support brief across all memories for a customer via reflect()."""
        client = self._get_client()
        customer_tag = self._customer_tag(customer_id)
        query = (
            f"Summarize everything known about customer {customer_id}: identity, business context, "
            "communication preferences, recurring technical problems, and successful solutions in 3 concise bullet points."
        )
        start = time.perf_counter()
        try:
            response = client.reflect(
                bank_id=self.bank_id,
                query=query,
                budget="low",
                tags=[customer_tag],
                tags_match="all_strict",
                include_facts=True,
                abstain=True,
            )
        except Exception as exc:
            raise MemoryServiceError(self._format_hindsight_exception(exc)) from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        brief_text = str(getattr(response, "text", "") or "").strip()
        abstained = bool(getattr(response, "abstained", False))
        based_on = getattr(response, "based_on", None)
        facts_count = len(based_on) if isinstance(based_on, list) else 0
        if abstained or not brief_text:
            brief_text = "No stored Hindsight memories yet to synthesize a brief for this customer."

        return {
            "brief": brief_text,
            "abstained": abstained,
            "facts_used": facts_count,
            "duration_ms": elapsed_ms,
            "bank_id": self.bank_id,
            "customer_tag": customer_tag,
        }

    def retain_customer_interaction(
        self,
        customer_id: str,
        user_message: str,
        assistant_reply: str,
        session_id: str,
        turn_id: str,
        timestamp_iso: str,
        triage: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store useful information from a support conversation using Hindsight retain()."""
        client = self._get_client()
        customer_tag = self._customer_tag(customer_id)
        triage_info = triage or {}
        triage_lines = []
        if triage_info.get("category"):
            triage_lines.append(f"Category: {triage_info['category']}")
        if triage_info.get("priority"):
            triage_lines.append(f"Priority: {triage_info['priority']}")
        if triage_info.get("sentiment"):
            triage_lines.append(f"Sentiment: {triage_info['sentiment']}")
        triage_block = ("\n" + "\n".join(triage_lines)) if triage_lines else ""

        # Keep retained interaction concise and high-signal for fast, reliable fact extraction
        concise_reply = assistant_reply.strip()
        if len(concise_reply) > 450:
            concise_reply = concise_reply[:450].rsplit(" ", 1)[0] + "..."

        content = (
            f"Customer ID: {customer_id}\n"
            f"Support Session: {session_id}\n"
            f"Timestamp: {timestamp_iso}"
            f"{triage_block}\n"
            f"Customer Message: {user_message}\n"
            f"Support Agent Summary: {concise_reply}"
        )

        start = time.perf_counter()
        last_exc: Exception | None = None
        response = None
        for attempt in range(2):
            try:
                response = client.retain(
                    bank_id=self.bank_id,
                    content=content,
                    timestamp=timestamp_iso,
                    context=f"RecallDesk AI customer support interaction for {customer_id}",
                    document_id=f"recalldesk-{customer_id}-{turn_id}",
                    metadata={
                        "customer_id": customer_id,
                        "session_id": session_id,
                        "turn_id": turn_id,
                        "category": str(triage_info.get("category", "")),
                        "priority": str(triage_info.get("priority", "")),
                        "source": "recalldesk_ai",
                    },
                    tags=[customer_tag, "channel:support"],
                    retain_async=False,
                )
                break
            except Exception as exc:
                last_exc = exc
                raw_text = f"{exc} {getattr(exc, 'body', '')}".lower()
                if attempt == 0 and ("rate_limit" in raw_text or "quota" in raw_text or "429" in raw_text):
                    match = re.search(r"try again in\s+([0-9.]+)s", raw_text)
                    wait_sec = min(float(match.group(1)) + 1.5, 26.0) if match else 15.0
                    time.sleep(wait_sec)
                    continue
                raise MemoryServiceError(self._format_hindsight_exception(exc)) from exc
        if response is None and last_exc is not None:
            raise MemoryServiceError(self._format_hindsight_exception(last_exc)) from last_exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return {
            "success": bool(getattr(response, "success", True)),
            "bank_id": str(getattr(response, "bank_id", self.bank_id) or self.bank_id),
            "items_count": int(getattr(response, "items_count", 1) or 1),
            "document_id": f"recalldesk-{customer_id}-{turn_id}",
            "tags": [customer_tag, "channel:support"],
            "duration_ms": elapsed_ms,
        }

    def list_customer_memories(self, customer_id: str, limit: int = 50) -> dict[str, Any]:
        """List stored memory units for a customer from Hindsight Cloud."""
        client = self._get_client()
        customer_tag = self._customer_tag(customer_id)
        start = time.perf_counter()
        try:
            response = client.list_memories(
                bank_id=self.bank_id,
                tags=[customer_tag],
                tags_match="all_strict",
                limit=limit,
            )
        except Exception as exc:
            raise MemoryServiceError(self._format_hindsight_exception(exc)) from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        items = getattr(response, "items", None)
        if items is None:
            items = getattr(response, "results", None) or []

        memories: list[dict[str, Any]] = []
        for item in items:
            memories.append(
                {
                    "id": str(getattr(item, "id", "") or ""),
                    "text": str(getattr(item, "text", "") or ""),
                    "type": str(
                        getattr(item, "fact_type", None) or getattr(item, "type", "memory") or "memory"
                    ),
                    "context": str(getattr(item, "context", "") or ""),
                    "occurred_start": str(getattr(item, "occurred_start", "") or ""),
                    "mentioned_at": str(getattr(item, "mentioned_at", "") or ""),
                    "document_id": str(getattr(item, "document_id", "") or ""),
                    "tags": list(getattr(item, "tags", None) or []),
                    "metadata": dict(getattr(item, "metadata", None) or {}),
                }
            )

        return {
            "memories": memories,
            "count": len(memories),
            "duration_ms": elapsed_ms,
            "bank_id": self.bank_id,
            "customer_tag": customer_tag,
        }

    def reflect_customer_brief(self, customer_id: str) -> dict[str, Any]:
        """Synthesize an executive support brief across all memories for a customer via reflect()."""
        client = self._get_client()
        customer_tag = self._customer_tag(customer_id)
        query = (
            f"Summarize everything known about customer {customer_id}: identity, business context, "
            "communication preferences, recurring technical problems, and successful solutions in 3 concise bullet points."
        )
        start = time.perf_counter()
        try:
            response = client.reflect(
                bank_id=self.bank_id,
                query=query,
                budget="low",
                tags=[customer_tag],
                tags_match="all_strict",
                include_facts=True,
                abstain=True,
            )
        except Exception as exc:
            raise MemoryServiceError(self._format_hindsight_exception(exc)) from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        brief_text = str(getattr(response, "text", "") or "").strip()
        abstained = bool(getattr(response, "abstained", False))
        based_on = getattr(response, "based_on", None)
        facts_count = len(based_on) if isinstance(based_on, list) else 0
        if abstained or not brief_text:
            brief_text = "No stored Hindsight memories yet to synthesize a brief for this customer."

        return {
            "brief": brief_text,
            "abstained": abstained,
            "facts_used": facts_count,
            "duration_ms": elapsed_ms,
            "bank_id": self.bank_id,
            "customer_tag": customer_tag,
        }
