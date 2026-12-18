"""Groq LLM integration for RecallDesk AI customer support responses and ticket triage."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import groq
from groq import Groq


class LLMServiceError(RuntimeError):
    """Raised when Groq configuration or API calls fail."""


class LLMService:
    """Generates personalized support replies and real-time triage using Groq."""

    DEFAULT_MODEL = "openai/gpt-oss-120b"
    FALLBACK_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")

    def __init__(self) -> None:
        self.api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.model = os.getenv("GROQ_MODEL", self.DEFAULT_MODEL).strip() or self.DEFAULT_MODEL
        self._client: Groq | None = None

    def reload_env(self) -> None:
        """Refresh configuration from environment variables."""
        self.api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.model = os.getenv("GROQ_MODEL", self.DEFAULT_MODEL).strip() or self.DEFAULT_MODEL
        self._client = None

    def missing_env_vars(self) -> list[str]:
        """Return missing Groq environment variables."""
        return [] if self.api_key else ["GROQ_API_KEY"]

    def _get_client(self) -> Groq:
        if not self.api_key:
            raise LLMServiceError(
                "Groq API is not configured. Missing GROQ_API_KEY in your .env file."
            )
        if self._client is None:
            self._client = Groq(api_key=self.api_key)
        return self._client

    def check_connection(self) -> dict[str, Any]:
        """Verify Groq configuration and available models."""
        if not self.api_key:
            return {
                "configured": False,
                "connected": False,
                "model": self.model,
                "missing": ["GROQ_API_KEY"],
                "message": "Missing: GROQ_API_KEY",
            }
        try:
            client = self._get_client()
            start = time.perf_counter()
            model_list = client.models.list()
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            available_ids = {m.id for m in (getattr(model_list, "data", None) or [])}
            active_model = self.model
            if available_ids and active_model not in available_ids:
                for candidate in self.FALLBACK_MODELS:
                    if candidate in available_ids:
                        active_model = candidate
                        break
            return {
                "configured": True,
                "connected": True,
                "model": active_model,
                "latency_ms": elapsed_ms,
                "message": f"Connected ({active_model})",
            }
        except groq.AuthenticationError:
            return {
                "configured": True,
                "connected": False,
                "model": self.model,
                "message": "Groq rejected GROQ_API_KEY (401 Unauthorized).",
            }
        except groq.RateLimitError:
            return {
                "configured": True,
                "connected": True,
                "model": self.model,
                "message": "Groq key valid, currently rate-limited (429).",
            }
        except Exception as exc:
            return {
                "configured": True,
                "connected": False,
                "model": self.model,
                "message": f"Groq connection error: {exc}",
            }

    @staticmethod
    def _normalize_triage(raw_triage: Any) -> dict[str, Any]:
        """Normalize structured triage fields returned by Groq."""
        data = raw_triage if isinstance(raw_triage, dict) else {}
        sentiment = str(data.get("sentiment", "neutral") or "neutral").strip().lower()
        if sentiment not in ("positive", "neutral", "frustrated", "urgent"):
            sentiment = "neutral"

        priority = str(data.get("priority", "medium") or "medium").strip().lower()
        if priority not in ("low", "medium", "high", "critical"):
            priority = "medium"

        return {
            "sentiment": sentiment,
            "priority": priority,
            "category": str(data.get("category", "General Support") or "General Support").strip()[:60],
            "customer_name": str(data.get("customer_name", "") or "").strip()[:80],
            "preferred_channel": str(data.get("preferred_channel", "") or "").strip()[:40],
            "business_context": str(data.get("business_context", "") or "").strip()[:100],
            "recurring_issue": bool(data.get("recurring_issue", False)),
            "recommended_action": str(data.get("recommended_action", "") or "").strip()[:160],
        }

    def _candidate_models(self) -> list[str]:
        models = [self.model]
        for candidate in self.FALLBACK_MODELS:
            if candidate not in models:
                models.append(candidate)
        return models

    def _call_groq_with_fallback(
        self, client: Groq, messages: list[dict[str, str]], use_json: bool
    ) -> tuple[Any, str]:
        """Invoke Groq chat completions, falling back to supported models if needed."""
        last_exc: Exception | None = None
        for model_name in self._candidate_models():
            try:
                kwargs: dict[str, Any] = {
                    "model": model_name,
                    "messages": messages,
                    "temperature": 0.35,
                    "max_tokens": 1500,
                }
                if use_json:
                    kwargs["response_format"] = {"type": "json_object"}
                completion = client.chat.completions.create(**kwargs)
                return completion, model_name
            except (groq.NotFoundError, groq.BadRequestError) as exc:
                last_exc = exc
                continue
        if last_exc is not None:
            raise last_exc
        raise LLMServiceError("No Groq models succeeded.")

    def generate_support_reply(
        self,
        customer_id: str,
        user_message: str,
        recalled_memories: list[dict[str, Any]],
        recent_messages: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Generate a personalized support reply and structured triage grounded in Hindsight memories."""
        client = self._get_client()

        if recalled_memories:
            memory_lines = []
            for idx, mem in enumerate(recalled_memories, start=1):
                mem_type = mem.get("type", "memory")
                text = mem.get("text", "").strip()
                when = mem.get("occurred_start") or mem.get("mentioned_at") or ""
                when_suffix = f" (recorded: {when})" if when else ""
                if text:
                    memory_lines.append(f"{idx}. [{mem_type}] {text}{when_suffix}")
            memories_block = "\n".join(memory_lines)
        else:
            memories_block = "No prior memories found in Hindsight for this customer yet."

        system_prompt = (
            "You are RecallDesk AI, an intelligent, empathetic, enterprise-grade customer support agent.\n"
            "Tagline: Customer Support That Never Forgets.\n\n"
            f"Active Customer ID: {customer_id}\n\n"
            "RETRIEVED HINDSIGHT MEMORIES FOR THIS CUSTOMER:\n"
            f"{memories_block}\n\n"
            "INSTRUCTIONS:\n"
            "1. Use the retrieved Hindsight memories naturally to personalize your reply "
            "(greet the customer by name if known, respect their preferred support channel, "
            "reference their business or past technical issues, and recall solutions that worked previously).\n"
            "2. If the customer says they are having 'the same problem again' or refers to a past issue:\n"
            "   - If the past issue/solution is in the retrieved memories, reference it directly and offer actionable steps.\n"
            "   - If only partial context is stored (e.g. name and preference without the exact bug), "
            "acknowledge what you DO remember and ask for the specific issue details.\n"
            "3. NEVER invent past issues, account details, or memories not present in the retrieved memories or current chat.\n"
            "4. Return ONLY a valid JSON object with this exact schema:\n"
            "{\n"
            '  "reply": "Your clear, helpful, markdown-formatted customer support response",\n'
            '  "triage": {\n'
            '    "sentiment": "positive | neutral | frustrated | urgent",\n'
            '    "priority": "low | medium | high | critical",\n'
            '    "category": "Technical Issue | Billing & Invoices | Account & Access | Preferences & Onboarding | Feature Request | General Support",\n'
            '    "customer_name": "Customer name if explicitly stated or recalled, else empty string",\n'
            '    "preferred_channel": "e.g. Email, Phone, Chat if stated or recalled, else empty string",\n'
            '    "business_context": "e.g. Small Business if stated or recalled, else empty string",\n'
            '    "recurring_issue": true or false,\n'
            '    "recommended_action": "One short next-step recommendation for the support team"\n'
            "  }\n"
            "}"
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for msg in (recent_messages or [])[-8:]:
            role = msg.get("role")
            content = msg.get("content", "")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_message})

        start = time.perf_counter()
        used_model = self.model
        try:
            try:
                completion, used_model = self._call_groq_with_fallback(client, messages, use_json=True)
            except groq.BadRequestError:
                # Fallback to plain text if JSON validation fails on an edge prompt
                completion, used_model = self._call_groq_with_fallback(client, messages, use_json=False)
        except groq.AuthenticationError as exc:
            raise LLMServiceError(
                "Groq rejected your API key (401 Unauthorized). Check GROQ_API_KEY in .env."
            ) from exc
        except groq.RateLimitError as exc:
            raise LLMServiceError(
                "Groq API rate limit reached (429). Please wait a few seconds and try again."
            ) from exc
        except groq.APIConnectionError as exc:
            raise LLMServiceError(
                f"Could not reach Groq API. Check your internet connection ({exc})."
            ) from exc
        except groq.APIStatusError as exc:
            raise LLMServiceError(
                f"Groq API returned status {exc.status_code}: {exc.message}"
            ) from exc
        except Exception as exc:
            raise LLMServiceError(f"Unexpected Groq error: {exc}") from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        raw_content = (completion.choices[0].message.content or "").strip()

        reply_text = raw_content
        triage = self._normalize_triage({})
        try:
            parsed = json.loads(raw_content)
            if isinstance(parsed, dict) and parsed.get("reply"):
                reply_text = str(parsed["reply"]).strip()
                triage = self._normalize_triage(parsed.get("triage"))
        except json.JSONDecodeError:
            pass

        usage = getattr(completion, "usage", None)
        return {
            "reply": reply_text,
            "triage": triage,
            "model": used_model,
            "duration_ms": elapsed_ms,
            "usage": {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
                "total_tokens": getattr(usage, "total_tokens", 0) if usage else 0,
            },
        }
