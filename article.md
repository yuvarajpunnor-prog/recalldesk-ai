# Why Stateless Support Bots Fail, and How Hindsight Fixed Mine

Every customer support bot fails the exact same way on visit number two. A customer explains their setup on Monday, hits an edge-case error on Wednesday, types *"I am having the same problem again,"* and gets asked for their name, account tier, and error details all over again.

That failure is not a prompt engineering problem—it is an architecture problem. Session transcripts stuffed into a context window expire the moment a tab closes or a server restarts. When I built **RecallDesk AI**, I wanted a support system where the underlying memory layer survives restarts, isolates tenants strictly, and turns every new interaction into structured context for the next visit. Integrating [Hindsight by Vectorize](https://github.com/vectorize-io/hindsight) completely changed how the agent behaves across conversations—and surfaced three real engineering tradeoffs around multi-tenancy, token-per-minute limits, and LLM service tiers along the way.

## What RecallDesk AI Does and How It Hangs Together

RecallDesk AI is a Flask-based support workspace backed by Hindsight for long-term memory, Groq for low-latency inference and ticket triage, and SQLite for local session transcripts and operational metrics.

```text
Customer Message
       │
       ▼
  POST /api/chat (app.py)
       ├──► 1. Hindsight recall()   ──► Pulls customer-isolated facts & past issues
       ├──► 2. Groq Inference       ──► Drafts personalized reply + JSON triage
       ├──► 3. Hindsight retain()   ──► Persists new facts, issues & resolutions
       └──► 4. SQLite Storage       ──► Saves transcript, latency & analytics
```

Most teams bolt memory onto an agent by dumping raw conversation logs into a vector table and hoping cosine similarity returns the right paragraph. As explained in the [Vectorize agent memory guide](https://vectorize.io/what-is-agent-memory), raw chunk retrieval breaks down quickly on short, ambiguous follow-ups like *"same issue again"* or *"use my preferred channel."* Hindsight separates ingestion (`retain`), multi-strategy retrieval (`recall`), and synthesis (`reflect`) so the support agent pulls entities, preferences, and temporal context rather than noisy chat fragments.

## The Core Design Decision: Strict Per-Customer Isolation Inside One Bank

A multi-tenant support desk lives or dies on isolation. If `customer_001` shares his name, billing setup, and PDF export bug, `customer_002` must never see a single token of that history.

Instead of provisioning a separate memory bank for every newly created customer ID—which complicates connection management and cross-bank operations—I used a single configured `bank_id` and enforced strict tag isolation on every Hindsight operation in `services/memory_service.py`:

```python
def recall_customer_memories(
    self,
    customer_id: str,
    user_message: str,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    client = self._get_client()
    customer_tag = f"customer:{customer_id.strip()}"
    query = (
        f"Customer {customer_id} identity, name, business, communication preferences, "
        f"past technical problems, complaints, and successful solutions related to: {user_message}"
    )

    response = client.recall(
        bank_id=self.bank_id,
        query=query,
        max_tokens=max_tokens,
        budget="mid",
        tags=[customer_tag],
        tags_match="all_strict",
        include_entities=True,
    )
    ...
```

Two details in that call proved critical during testing:

1. **`tags_match="all_strict"` instead of `"any"`:** By default, looser tag matching can include untagged memories in a bank. Setting `tags_match="all_strict"` guarantees that `recall()` only returns memories carrying `customer:<customer_id>`. When I verified `customer_002` right after storing multiple sessions for `customer_001`, `recall()` returned `0` results.
2. **Query framing for vague user inputs:** When a returning user types *"I am having the same problem again,"* the literal string carries almost no semantic keywords. Framing the `recall()` query to ask for identity, communication preferences, past technical problems, and solutions alongside the user's message lets Hindsight's multi-strategy search retrieve both the customer profile and their prior bug reports.

On the write side (`retain()`), each turn gets a unique `document_id` (`recalldesk-<customer_id>-<turn_id>`) rather than reusing the customer ID:

```python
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
```

In the [Hindsight documentation](https://hindsight.vectorize.io/), passing the same `document_id` performs an upsert and replaces the previous document. Generating a per-turn `document_id` ensures support history accumulates chronologically instead of overwriting earlier tickets, while `retain_async=False` ensures the new memory is indexed before the HTTP response returns.

## Adding Structured Triage and `reflect()` Synthesis

Raw memory retrieval solves half the workflow; support teams also need fast classification and executive summaries. In `services/llm_service.py`, I combined response generation and ticket triage into a single structured JSON call on Groq (`openai/gpt-oss-120b` with fallback across `qwen/qwen3.8-27b` and `openai/gpt-oss-20b`), extracting `sentiment`, `priority`, `category`, `customer_name`, `preferred_channel`, `recurring_issue`, and `recommended_action`.

When Hindsight recalls a prior issue for a returning customer, Groq flags `recurring_issue: true`, raises priority, and surfaces a **Recurring issue** alert in the UI. Beyond turn-by-turn `recall()`, `services/memory_service.py` also exposes Hindsight's third primitive—`reflect()`—so an agent can synthesize a concise three-bullet customer brief on demand:

```python
def reflect_customer_brief(self, customer_id: str) -> dict[str, Any]:
    client = self._get_client()
    customer_tag = self._customer_tag(customer_id)
    response = client.reflect(
        bank_id=self.bank_id,
        query=(
            f"Summarize everything known about customer {customer_id}: identity, "
            "business context, communication preferences, recurring technical problems, "
            "and successful solutions in 3 concise bullet points."
        ),
        budget="low",
        tags=[customer_tag],
        tags_match="all_strict",
        include_facts=True,
        abstain=True,
    )
    ...
```

Setting `abstain=True` keeps the brief honest: if a brand-new customer has zero retained memories, Hindsight abstains cleanly instead of hallucinating filler.

## What Actually Broke in Production Testing (and How I Fixed It)

Running real traffic through the stack surfaced three bugs that unit mocks would never catch:

1. **Groq `service_tier="auto"` rejections on local Hindsight:** When running the local `hindsight-api` engine backed by Groq, Hindsight's default `service_tier="auto"` returned `HTTP 400: service_tier auto is not available for this org` on free-tier keys. Setting `HINDSIGHT_API_LLM_GROQ_SERVICE_TIER=on_demand` in `services/hindsight_runtime.py` fixed every extraction call cleanly.
2. **8,000 TPM bucket collisions across chat and `retain()`:** Initially, both Groq chat completions and Hindsight's background fact extraction shared `openai/gpt-oss-120b`. Sending two messages back-to-back exhausted the 8,000 tokens-per-minute bucket in seconds. Splitting workloads across separate Groq model buckets—`openai/gpt-oss-120b` for chat/triage, `openai/gpt-oss-20b` for `retain()` extraction, and `qwen/qwen3.8-27b` for consolidation—plus trimming retained assistant summaries to 450 characters and adding automatic `try again in Xs` backoff eliminated rate-limit failures.
3. **Windows SQLite file locks:** Python's `with sqlite3.connect(...)` context manager commits transactions on exit, **not** connection closure. On Windows, that left temporary test databases locked (`WinError 32`). Wrapping `_connect()` in a `@contextmanager` that explicitly closes every connection fixed it immediately.

## Before vs. After: Concrete Behavior Change

To make the memory difference testable side-by-side, RecallDesk AI includes a **With memory / Stateless** toggle in the chat header:

- **Turn 1 (Conversation 1, `customer_001`):**
  - *Customer:* `"My name is Rahul. I use your software for my small business. I prefer email support."`
  - *Turn 2:* `"Our invoice PDF export keeps crashing with Error 502 whenever we generate monthly GST reports."`
  - Hindsight `retain()` extracts entities, preferences, and the Error 502 GST report failure.
- **Process Restart + New Session (Conversation 2, `customer_001`):**
  - *Customer:* `"I am having the same problem again."`
  - **Stateless mode (`use_memory=false`):** Generic reply asking what software, error code, and contact method Rahul means.
  - **With Hindsight memory (`use_memory=true`):** `recall()` retrieves Rahul's identity, email preference, and the Error 502 GST PDF export context across the server restart. Groq greets Rahul by name, references the Error 502 GST report crash immediately, flags `recurring_issue: true`, and escalates priority to `high`.

## Lessons Learned

1. **Separate your inference and memory LLM buckets early.** Even generous free-tier LLM endpoints throttle quickly when chat, fact extraction, and consolidation compete for the same per-model token budget.
2. **Design multi-tenancy into your tags from line one.** Enforcing `tags_match="all_strict"` at the memory-service boundary makes cross-customer leaks structurally impossible.
3. **Expose memory visually in the product.** Displaying recalled facts, latency timings, and a stateless comparison toggle builds immediate trust with both support agents and end users.
4. **Always test persistence across an actual process kill.** Keeping conversation transcripts in SQLite while persisting semantic facts in Hindsight proved cleanly that zero local chat context was needed for full recall.

If you want to explore the implementation or adapt it for your own support workflows, check out the [RecallDesk AI repository](https://github.com/yuvarajpunnor-prog/recalldesk-ai) and explore [Hindsight on GitHub](https://github.com/vectorize-io/hindsight).
