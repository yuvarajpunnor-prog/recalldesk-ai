"""RecallDesk AI - Flask Backend Application.

Tagline: Customer Support That Never Forgets.
Integrates Hindsight Cloud (persistent customer memory via retain/recall),
Groq API (personalized AI responses & triage), and SQLite (conversation transcripts & analytics).
"""

from __future__ import annotations

import os
import re
import uuid
from typing import Any

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request

from services.hindsight_runtime import HindsightRuntime
from services.llm_service import LLMService, LLMServiceError
from services.memory_service import MemoryService, MemoryServiceError
from services.storage_service import StorageService, utc_now_iso

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)

app = Flask(__name__)

DB_PATH = os.path.join(BASE_DIR, "recalldesk.db")
storage = StorageService(DB_PATH)
hindsight_runtime = HindsightRuntime()
memory_service = MemoryService()
llm_service = LLMService()

CUSTOMER_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{2,64}$")


def validate_customer_id(raw_id: Any) -> str:
    """Validate and normalize a customer ID string."""
    customer_id = str(raw_id or "").strip()
    if not customer_id:
        raise ValueError("Customer ID is required.")
    if not CUSTOMER_ID_PATTERN.match(customer_id):
        raise ValueError(
            "Customer ID must be 2-64 characters using only letters, numbers, '.', '_', or '-'."
        )
    return customer_id


@app.route("/", methods=["GET"])
def index() -> str:
    """Serve the RecallDesk AI dashboard."""
    return render_template("index.html")


@app.route("/favicon.ico", methods=["GET"])
def favicon() -> Response:
    """Serve a crisp flat RecallDesk SVG icon to prevent 404 console noise."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#ededed" stroke-width="1.6" stroke-linecap="round">'
        '<rect x="3" y="3" width="18" height="18" rx="4" fill="#141415"/>'
        '<path d="M8 9h8M8 13h5M8 17h3"/></svg>'
    )
    return Response(svg, mimetype="image/svg+xml")


@app.route("/api/health", methods=["GET"])
def api_health():
    """Return environment configuration status and optional live API connectivity checks."""
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    memory_service.reload_env()
    hindsight_runtime.ensure_running()
    llm_service.reload_env()

    live = request.args.get("live", "0").lower() in ("1", "true", "yes")
    missing_hindsight = memory_service.missing_env_vars()
    missing_groq = llm_service.missing_env_vars()
    missing_all = missing_groq + missing_hindsight

    if live:
        hindsight_runtime.ensure_running()
        hindsight_status = memory_service.check_connection()
        groq_status = llm_service.check_connection()
    else:
        hindsight_status = {
            "configured": len(missing_hindsight) == 0,
            "connected": None,
            "bank_id": memory_service.bank_id,
            "base_url": memory_service.base_url,
            "missing": missing_hindsight,
            "message": (
                "Configured (click Verify Live to test)"
                if not missing_hindsight
                else "Missing: " + ", ".join(missing_hindsight)
            ),
        }
        groq_status = {
            "configured": len(missing_groq) == 0,
            "connected": None,
            "model": llm_service.model,
            "missing": missing_groq,
            "message": (
                f"Configured ({llm_service.model})"
                if not missing_groq
                else "Missing: " + ", ".join(missing_groq)
            ),
        }

    return jsonify(
        {
            "app": "RecallDesk AI",
            "tagline": "Customer Support That Never Forgets.",
            "ready": len(missing_all) == 0,
            "missing_env": missing_all,
            "hindsight": hindsight_status,
            "groq": groq_status,
            "database": {"connected": True, "path": "recalldesk.db"},
        }
    )


@app.route("/api/customers", methods=["GET"])
def api_list_customers():
    """List all customers stored in local SQLite directory."""
    return jsonify({"customers": storage.list_customers()})


@app.route("/api/customers", methods=["POST"])
def api_create_customer():
    """Create or select a customer ID."""
    payload = request.get_json(silent=True) or {}
    try:
        customer_id = validate_customer_id(payload.get("customer_id"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    label = str(payload.get("label", "") or "").strip()[:80]
    customer = storage.ensure_customer(customer_id, label=label)
    session = storage.get_or_create_latest_session(customer_id)
    return jsonify({"customer": customer, "active_session": session}), 201


@app.route("/api/customers/<customer_id>/history", methods=["GET"])
def api_customer_history(customer_id: str):
    """Return customer profile, conversation sessions, active messages, and activity logs."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    customer = storage.ensure_customer(clean_id)
    sessions = storage.list_sessions(clean_id)
    requested_session_id = request.args.get("session_id", "").strip()

    if requested_session_id and any(s["session_id"] == requested_session_id for s in sessions):
        active_session_id = requested_session_id
    elif sessions:
        active_session_id = sessions[0]["session_id"]
    else:
        created = storage.create_session(clean_id)
        sessions = [created]
        active_session_id = created["session_id"]

    messages = storage.get_session_messages(active_session_id)
    activity_logs = storage.list_activity_logs(customer_id=clean_id, limit=25)

    latest_recalled: list[dict[str, Any]] = []
    latest_triage: dict[str, Any] = {}
    for msg in reversed(messages):
        if msg["role"] == "assistant":
            if not latest_recalled and msg.get("recalled_memories"):
                latest_recalled = msg["recalled_memories"]
            if not latest_triage and msg.get("triage"):
                latest_triage = msg["triage"]
            if latest_recalled and latest_triage:
                break

    return jsonify(
        {
            "customer": customer,
            "sessions": sessions,
            "active_session_id": active_session_id,
            "messages": messages,
            "latest_recalled_memories": latest_recalled,
            "latest_triage": latest_triage,
            "activity_logs": activity_logs,
        }
    )


@app.route("/api/customers/<customer_id>/sessions", methods=["POST"])
def api_new_session(customer_id: str):
    """Start a fresh conversation session for an existing or new customer."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "") or "").strip()[:80]
    session = storage.create_session(clean_id, title=title)
    sessions = storage.list_sessions(clean_id)
    return jsonify({"session": session, "sessions": sessions}), 201


@app.route("/api/customers/<customer_id>/memories", methods=["GET"])
def api_list_customer_memories(customer_id: str):
    """Fetch stored memories for a customer directly from Hindsight Cloud."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    memory_service.reload_env()
    hindsight_runtime.ensure_running()

    try:
        result = memory_service.list_customer_memories(clean_id, limit=50)
        return jsonify(result)
    except MemoryServiceError as exc:
        return jsonify({"error": str(exc), "memories": [], "count": 0}), 503


@app.route("/api/customers/<customer_id>/export", methods=["GET"])
def api_export_customer_report(customer_id: str):
    """Export a clean Markdown support handoff report for a customer."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    customer = storage.get_customer_summary(clean_id)
    sessions = storage.list_sessions(clean_id)

    hindsight_memories: list[dict[str, Any]] = []
    hindsight_note = ""
    try:
        hindsight_runtime.ensure_running()
        hindsight_memories = memory_service.list_customer_memories(clean_id, limit=50).get(
            "memories", []
        )
    except MemoryServiceError as exc:
        hindsight_note = f"_Hindsight Cloud unavailable during export: {exc}_"

    lines = [
        f"# RecallDesk AI — Support Handoff Report (`{clean_id}`)",
        "",
        "## Customer Profile",
        f"- **Customer ID:** `{clean_id}`",
        f"- **Name:** {customer.get('display_name') or 'Not yet recorded'}",
        f"- **Preferred Channel:** {customer.get('preferred_channel') or 'Not yet recorded'}",
        f"- **Business Context:** {customer.get('business_context') or 'Not yet recorded'}",
        f"- **Latest Category / Priority / Sentiment:** "
        f"{customer.get('last_category') or '-'} / {customer.get('last_priority') or '-'} / {customer.get('last_sentiment') or '-'}",
        f"- **Conversations:** {customer.get('session_count', 0)} | **Total Messages:** {customer.get('message_count', 0)}",
        "",
        "## Hindsight Cloud Persisted Memories",
    ]

    if hindsight_note:
        lines.append(hindsight_note)
    elif hindsight_memories:
        for idx, mem in enumerate(hindsight_memories, start=1):
            lines.append(f"{idx}. **[{mem.get('type', 'memory')}]** {mem.get('text', '')}")
    else:
        lines.append("_No Hindsight memories stored yet for this customer._")

    lines.append("")
    lines.append("## Conversation Transcripts")
    for sess in sessions:
        lines.append(f"### {sess['title']} (`{sess['session_id']}`)")
        for msg in storage.get_session_messages(sess["session_id"]):
            speaker = "Customer" if msg["role"] == "user" else "RecallDesk AI"
            lines.append(f"- **{speaker}** ({msg['created_at']}): {msg['content']}")
        lines.append("")

    report_md = "\n".join(lines)
    return Response(
        report_md,
        mimetype="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="recalldesk-{clean_id}-handoff.md"'
        },
    )


@app.route("/api/analytics", methods=["GET"])
def api_analytics():
    """Return live memory and support operations metrics."""
    return jsonify({"analytics": storage.get_analytics_summary()})


@app.route("/api/activity", methods=["GET"])
def api_activity_logs():
    """Return recent memory/LLM activity logs."""
    customer_id = request.args.get("customer_id", "").strip() or None
    logs = storage.list_activity_logs(customer_id=customer_id, limit=30)
    return jsonify({"activity_logs": logs})


@app.route("/api/chat", methods=["POST"])
def api_chat():
    """Execute the full RecallDesk AI pipeline."""
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    memory_service.reload_env()
    hindsight_runtime.ensure_running()
    llm_service.reload_env()

    payload = request.get_json(silent=True) or {}
    try:
        customer_id = validate_customer_id(payload.get("customer_id"))
    except ValueError as exc:
        return jsonify({"error": str(exc), "step": "validation"}), 400

    user_message = str(payload.get("message", "") or "").strip()
    if not user_message:
        return jsonify({"error": "Please enter a support message.", "step": "validation"}), 400
    if len(user_message) > 4000:
        return jsonify(
            {"error": "Message is too long (maximum 4000 characters).", "step": "validation"}
        ), 400

    missing_hindsight = memory_service.missing_env_vars()
    missing_groq = llm_service.missing_env_vars()
    if missing_hindsight or missing_groq:
        missing = missing_groq + missing_hindsight
        return (
            jsonify(
                {
                    "error": (
                        "RecallDesk AI is missing required API credentials in .env: "
                        + ", ".join(missing)
                        + ". Copy .env.example to .env, add your keys, and try again."
                    ),
                    "step": "configuration",
                    "missing_env": missing,
                }
            ),
            400,
        )

    storage.ensure_customer(customer_id)
    requested_session_id = str(payload.get("session_id", "") or "").strip()
    sessions = storage.list_sessions(customer_id)
    if requested_session_id and any(s["session_id"] == requested_session_id for s in sessions):
        session_id = requested_session_id
    elif sessions:
        session_id = sessions[0]["session_id"]
    else:
        session_id = storage.create_session(customer_id)["session_id"]

    recent_messages = storage.get_session_messages(session_id)

    # 1. Ensure local Hindsight engine is running (no-op if using remote Cloud URL)
    hindsight_runtime.ensure_running()

    # 2. Retrieve relevant memories from Hindsight BEFORE generating response
    try:
        recall_result = memory_service.recall_customer_memories(customer_id, user_message)
        storage.log_activity(
            customer_id=customer_id,
            event_type="RECALL",
            summary=f"Recalled {recall_result['count']} memory item(s) from Hindsight",
            details={
                "customer_tag": recall_result["customer_tag"],
                "bank_id": recall_result["bank_id"],
                "count": recall_result["count"],
            },
            duration_ms=recall_result["duration_ms"],
            status="ok",
        )
    except MemoryServiceError as exc:
        storage.log_activity(
            customer_id=customer_id,
            event_type="RECALL",
            summary=f"Hindsight recall failed: {exc}",
            status="error",
        )
        return jsonify({"error": str(exc), "step": "hindsight_recall"}), 503

    recalled_memories = recall_result["memories"]

    # 2. Generate personalized reply + triage via Groq with retrieved memories
    try:
        llm_result = llm_service.generate_support_reply(
            customer_id=customer_id,
            user_message=user_message,
            recalled_memories=recalled_memories,
            recent_messages=recent_messages,
        )
        storage.log_activity(
            customer_id=customer_id,
            event_type="GROQ",
            summary=f"Generated response via {llm_result['model']} ({llm_result['usage'].get('total_tokens', 0)} tokens)",
            details={"model": llm_result["model"], "usage": llm_result["usage"]},
            duration_ms=llm_result["duration_ms"],
            status="ok",
        )
    except LLMServiceError as exc:
        storage.log_activity(
            customer_id=customer_id,
            event_type="GROQ",
            summary=f"Groq generation failed: {exc}",
            status="error",
        )
        return jsonify({"error": str(exc), "step": "groq_generation"}), 502

    assistant_reply = llm_result["reply"]
    triage = llm_result.get("triage", {})
    turn_id = uuid.uuid4().hex[:12]
    timestamp_iso = utc_now_iso()

    # 3. Store useful new information from the conversation in Hindsight using retain()
    retain_error: str | None = None
    try:
        retain_result = memory_service.retain_customer_interaction(
            customer_id=customer_id,
            user_message=user_message,
            assistant_reply=assistant_reply,
            session_id=session_id,
            turn_id=turn_id,
            timestamp_iso=timestamp_iso,
            triage=triage,
        )
        storage.log_activity(
            customer_id=customer_id,
            event_type="RETAIN",
            summary=f"Retained conversation turn in Hindsight ({retain_result['items_count']} item(s))",
            details={
                "document_id": retain_result["document_id"],
                "tags": retain_result["tags"],
                "bank_id": retain_result["bank_id"],
            },
            duration_ms=retain_result["duration_ms"],
            status="ok",
        )
    except MemoryServiceError as exc:
        retain_error = str(exc)
        retain_result = {"success": False, "error": retain_error, "duration_ms": 0}
        storage.log_activity(
            customer_id=customer_id,
            event_type="RETAIN",
            summary=f"Hindsight retain failed: {exc}",
            status="error",
        )

    # 4. Save transcripts & learned customer profile insights in SQLite
    storage.update_customer_insights(customer_id, triage)
    user_msg_record = storage.add_message(
        session_id=session_id,
        customer_id=customer_id,
        role="user",
        content=user_message,
    )
    assistant_msg_record = storage.add_message(
        session_id=session_id,
        customer_id=customer_id,
        role="assistant",
        content=assistant_reply,
        recalled_memories=recalled_memories,
        retain_status=retain_result,
        triage=triage,
    )

    customer_summary = storage.get_customer_summary(customer_id)
    activity_logs = storage.list_activity_logs(customer_id=customer_id, limit=25)

    return jsonify(
        {
            "customer": customer_summary,
            "session_id": session_id,
            "user_message": user_msg_record,
            "assistant_message": assistant_msg_record,
            "reply": assistant_reply,
            "triage": triage,
            "recalled_memories": recalled_memories,
            "retain_result": retain_result,
            "retain_warning": retain_error,
            "timings": {
                "recall_ms": recall_result["duration_ms"],
                "groq_ms": llm_result["duration_ms"],
                "retain_ms": retain_result.get("duration_ms", 0),
            },
            "activity_logs": activity_logs,
        }
    )


if __name__ == "__main__":
    hindsight_runtime.ensure_running()
    port = int(os.getenv("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False)
