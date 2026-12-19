"""RecallDesk AI - Flask Backend Application.

Tagline: Customer Support That Never Forgets.
Integrates Hindsight Cloud (persistent customer memory via retain/recall),
Groq API (personalized AI responses & triage), and SQLite (conversation transcripts & analytics).
"""

from __future__ import annotations

import html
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
    """Fetch stored memories for a customer directly from Hindsight."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    memory_service.reload_env()

    try:
        hindsight_runtime.ensure_running()
        result = memory_service.list_customer_memories(clean_id, limit=50)
        return jsonify(result)
    except (MemoryServiceError, RuntimeError) as exc:
        return jsonify({"error": str(exc), "memories": [], "count": 0}), 503


@app.route("/api/customers/<customer_id>/reflect", methods=["POST"])
def api_reflect_customer(customer_id: str):
    """Synthesize a customer intelligence brief via Hindsight reflect()."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    memory_service.reload_env()

    try:
        hindsight_runtime.ensure_running()
        result = memory_service.reflect_customer_brief(clean_id)
        storage.log_activity(
            customer_id=clean_id,
            event_type="REFLECT",
            summary=f"Synthesized customer brief ({result['facts_used']} facts)",
            duration_ms=result["duration_ms"],
            status="ok",
        )
        return jsonify(result)
    except (MemoryServiceError, RuntimeError) as exc:
        storage.log_activity(
            customer_id=clean_id,
            event_type="REFLECT",
            summary=f"Hindsight reflect failed: {exc}",
            status="error",
        )
        return jsonify({"error": str(exc)}), 503


@app.route("/api/customers/<customer_id>/export", methods=["GET"])
def api_export_customer_report(customer_id: str):
    """Export a support handoff report (printable HTML by default, or txt/json/md)."""
    try:
        clean_id = validate_customer_id(customer_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    fmt = request.args.get("format", "html").strip().lower()
    download = request.args.get("download", "0").lower() in ("1", "true", "yes")

    customer = storage.get_customer_summary(clean_id)
    sessions = storage.list_sessions(clean_id)
    sessions_with_msgs = [
        {**sess, "messages": storage.get_session_messages(sess["session_id"])}
        for sess in sessions
    ]

    hindsight_memories: list[dict[str, Any]] = []
    hindsight_note = ""
    try:
        hindsight_runtime.ensure_running()
        hindsight_memories = memory_service.list_customer_memories(clean_id, limit=50).get(
            "memories", []
        )
    except (MemoryServiceError, RuntimeError) as exc:
        hindsight_note = f"Hindsight unavailable during export: {exc}"

    if fmt == "json":
        return jsonify(
            {
                "customer": customer,
                "hindsight_memories": hindsight_memories,
                "hindsight_note": hindsight_note,
                "sessions": sessions_with_msgs,
            }
        )

    if fmt in ("txt", "md"):
        ext = "txt" if fmt == "txt" else "md"
        mime = "text/plain" if fmt == "txt" else "text/markdown"
        lines = [
            f"RecallDesk AI - Support Handoff Report ({clean_id})",
            "=" * 56,
            f"Customer ID: {clean_id}",
            f"Name: {customer.get('display_name') or 'Not recorded'}",
            f"Preferred Channel: {customer.get('preferred_channel') or 'Not recorded'}",
            f"Business Context: {customer.get('business_context') or 'Not recorded'}",
            f"Category / Priority / Sentiment: "
            f"{customer.get('last_category') or '-'} / {customer.get('last_priority') or '-'} / {customer.get('last_sentiment') or '-'}",
            f"Conversations: {customer.get('session_count', 0)} | Total Messages: {customer.get('message_count', 0)}",
            "",
            "Persisted Hindsight Memories:",
        ]
        if hindsight_note:
            lines.append(f"  {hindsight_note}")
        elif hindsight_memories:
            for idx, mem in enumerate(hindsight_memories, start=1):
                lines.append(f"  {idx}. [{mem.get('type', 'memory')}] {mem.get('text', '')}")
        else:
            lines.append("  No Hindsight memories stored yet.")
        lines.append("")
        lines.append("Conversation Transcripts:")
        for sess in sessions_with_msgs:
            lines.append(f"--- {sess['title']} ({sess['session_id']}) ---")
            for msg in sess["messages"]:
                speaker = "Customer" if msg["role"] == "user" else "RecallDesk AI"
                lines.append(f"[{msg['created_at']}] {speaker}: {msg['content']}")
            lines.append("")
        return Response(
            "\n".join(lines),
            mimetype=mime,
            headers={
                "Content-Disposition": f'attachment; filename="recalldesk-{clean_id}-handoff.{ext}"'
            },
        )

    # Default: clean, printable HTML report that opens directly in the browser (never VS Code)
    esc = html.escape
    mem_items_html = (
        f'<p class="muted">{esc(hindsight_note)}</p>'
        if hindsight_note
        else (
            "".join(
                f'<li><span class="badge">{esc(m.get("type", "memory"))}</span> {esc(m.get("text", ""))}</li>'
                for m in hindsight_memories
            )
            if hindsight_memories
            else '<p class="muted">No Hindsight memories stored yet for this customer.</p>'
        )
    )
    if hindsight_memories and not hindsight_note:
        mem_items_html = f"<ul>{mem_items_html}</ul>"

    sessions_html_parts: list[str] = []
    for sess in sessions_with_msgs:
        msgs_html = "".join(
            f'<div class="msg {esc(m["role"])}">'
            f'<div class="msg-head"><strong>{"Customer" if m["role"] == "user" else "RecallDesk AI"}</strong>'
            f'<span>{esc(m["created_at"])}</span></div>'
            f'<div class="msg-body">{esc(m["content"])}</div></div>'
            for m in sess["messages"]
        )
        sessions_html_parts.append(
            f'<section class="session"><h3>{esc(sess["title"])} <code>{esc(sess["session_id"])}</code></h3>'
            f'{msgs_html or "<p class=muted>No messages in this session.</p>"}</section>'
        )

    report_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>RecallDesk AI Handoff Report — {esc(clean_id)}</title>
  <style>
    body {{ font-family: "Segoe UI", system-ui, sans-serif; background: #141415; color: #ededed; margin: 0; padding: 32px 20px; line-height: 1.55; }}
    .wrap {{ max-width: 860px; margin: 0 auto; background: #19191b; border: 1px solid rgba(237,237,237,0.1); border-radius: 14px; padding: 28px; }}
    .top {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; border-bottom: 1px solid rgba(237,237,237,0.1); padding-bottom: 16px; margin-bottom: 20px; }}
    h1 {{ margin: 0; font-size: 20px; font-weight: 600; }}
    .actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .btn {{ background: #232325; color: #ededed; border: 1px solid rgba(237,237,237,0.16); border-radius: 8px; padding: 7px 12px; font-size: 13px; text-decoration: none; cursor: pointer; }}
    .btn.primary {{ background: #ededed; color: #141415; border-color: transparent; font-weight: 500; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-bottom: 22px; }}
    .stat {{ background: #0f0f10; border: 1px solid rgba(237,237,237,0.08); border-radius: 8px; padding: 10px 12px; }}
    .stat small {{ display: block; color: #85858b; font-size: 11.5px; }}
    h2 {{ font-size: 15px; margin: 22px 0 10px; color: #ededed; }}
    h3 {{ font-size: 14px; margin: 16px 0 8px; color: #a1a1a6; }}
    ul {{ padding-left: 18px; margin: 0; }}
    li {{ margin-bottom: 8px; }}
    .badge {{ display: inline-block; font-size: 11px; padding: 1px 6px; border-radius: 4px; background: #232325; border: 1px solid rgba(237,237,237,0.12); color: #a1a1a6; margin-right: 6px; }}
    .msg {{ background: #0f0f10; border: 1px solid rgba(237,237,237,0.08); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; }}
    .msg-head {{ display: flex; justify-content: space-between; font-size: 12px; color: #85858b; margin-bottom: 4px; }}
    .msg-body {{ white-space: pre-wrap; }}
    .muted {{ color: #85858b; }}
    @media print {{ body {{ background: #fff; color: #111; }} .wrap {{ border: none; background: #fff; }} .actions {{ display: none; }} .stat, .msg {{ background: #f9f9fb; border-color: #ddd; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <h1>RecallDesk AI — Support Handoff Report</h1>
        <div class="muted">Customer ID: <code>{esc(clean_id)}</code></div>
      </div>
      <div class="actions">
        <button class="btn primary" onclick="window.print()">Print / Save PDF</button>
        <a class="btn" href="/api/customers/{esc(clean_id)}/export?format=txt">Download .txt</a>
        <a class="btn" href="/api/customers/{esc(clean_id)}/export?format=html&download=1">Download .html</a>
      </div>
    </div>
    <div class="grid">
      <div class="stat"><small>Name</small><strong>{esc(customer.get("display_name") or "-")}</strong></div>
      <div class="stat"><small>Preferred Channel</small><strong>{esc(customer.get("preferred_channel") or "-")}</strong></div>
      <div class="stat"><small>Business Context</small><strong>{esc(customer.get("business_context") or "-")}</strong></div>
      <div class="stat"><small>Category / Priority</small><strong>{esc(customer.get("last_category") or "-")} / {esc(customer.get("last_priority") or "-")}</strong></div>
      <div class="stat"><small>Conversations / Messages</small><strong>{customer.get("session_count", 0)} / {customer.get("message_count", 0)}</strong></div>
    </div>
    <h2>Persisted Hindsight Memories</h2>
    {mem_items_html}
    <h2>Conversation Transcripts</h2>
    {"".join(sessions_html_parts) or '<p class="muted">No conversations recorded yet.</p>'}
  </div>
</body>
</html>"""

    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="recalldesk-{clean_id}-handoff.html"'
    return Response(report_html, mimetype="text/html", headers=headers)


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

    use_memory = bool(payload.get("use_memory", True))
    recent_messages = storage.get_session_messages(session_id) if use_memory else []

    if use_memory:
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
    else:
        recall_result = {"memories": [], "count": 0, "duration_ms": 0}
        recalled_memories = []
        storage.log_activity(
            customer_id=customer_id,
            event_type="STATELESS",
            summary="Comparison mode: skipped Hindsight recall & session history",
            duration_ms=0,
            status="ok",
        )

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
    if use_memory:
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
    else:
        retain_result = {"success": False, "stateless": True, "duration_ms": 0}

    # 4. Save transcripts & learned customer profile insights in SQLite
    if use_memory:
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
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
