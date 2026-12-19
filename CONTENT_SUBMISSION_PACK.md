# RecallDesk AI — Submission Content Pack

> Ready-to-publish copy created directly from the RecallDesk AI repository and the official Content Submission Guide.
> Note: Both `article.md` and the LinkedIn post below strictly omit the word "hackathon" as required by the disqualification rules.

---

## 1. Alternative Article Titles (Picked #1 for `article.md`)

1. **Why Stateless Support Bots Fail, and How Hindsight Fixed Mine** *(currently used in `article.md`)*
2. I Replaced Session History With Hindsight; Support Stopped Repeating Itself
3. How I Isolated Multi-Tenant Support Memory Using Hindsight Tags
4. What Broke When I Wired Hindsight and Groq Together
5. Building a Customer Support Desk That Survives Server Restarts

---

## 2. LinkedIn Social Post (Under 800 Characters, Karpathy Style)

> **Instructions:** Publish `article.md` on Medium, Dev.to, or Hashnode first, then post the text below on LinkedIn. Tag **Code.in** and paste your published article URL + `https://github.com/vectorize-io/hindsight` in the **first comment**.

```text
Most AI support bots get amnesia the moment a tab closes.

A customer shares their stack and bug on Monday. On Wednesday they say "same issue again" and the bot asks who they are.

I wired Hindsight agent memory into a Flask + Groq support desk (RecallDesk AI) so memory behaves like a database, not prompt stuffing:

- Strict isolation: retain() and recall() enforce tags_match="all_strict" per customer ID, so zero context leaks across tenants.
- Split LLM buckets: routing chat (gpt-oss-120b), retain extraction (gpt-oss-20b), and consolidation (qwen3.8-27b) fixed Groq 8k TPM collisions.
- Before vs after: stateless mode asks for details again; Hindsight recalls Rahul's email preference and Error 502 GST PDF bug across restarts.

#AIAgents #AI #Hindsight #AgentMemory #LLM
```

---

## 3. Reddit Post (Submit as a Link Post)

> **Where to submit:** One of `https://reddit.com/r/llmdevs`, `https://reddit.com/r/sideproject`, `https://reddit.com/r/aiagents`, or `https://reddit.com/r/aimemory`.
> Use **Link Post** pointing to your published Medium/Dev.to/Hashnode article URL, and add this comment:

- **Title:** `I built a customer support agent with Hindsight + Groq that remembers prior issues across server restarts`
- **Comment / Context:**
```text
Hey everyone — I wrote up what I learned building RecallDesk AI with Hindsight and Groq.

Instead of stuffing raw chat transcripts into a context window, every support turn runs recall() with strict per-customer tags (tags_match="all_strict"), generates a response + structured triage via Groq, and persists new facts with retain().

Happy to answer questions on the tag isolation setup, rate-limit bucket splitting across Groq models, or running Hindsight locally with pg0.
Repo: https://github.com/yuvarajpunnor-prog/recalldesk-ai
```

---

## 4. Demo Video Pack (2–5 Minutes)

### 5 High-Performing YouTube Titles
1. I Gave My Customer Support AI Real Persistent Memory (Hindsight + Groq)
2. Why AI Chatbots Forget Everything — And How I Fixed It With Hindsight
3. Building a Support Agent That Never Forgets Customer Issues (Live Demo)
4. Stateless AI vs Persistent Memory AI: Live Customer Support Test
5. How RecallDesk AI Remembers Customers Across Server Restarts

### Conversational Video Script (~3 Minutes)

- **0:00–0:30 — Hook & Problem:**
  "If you've ever contacted customer support and had to repeat your account details and the exact same bug three times, you know why stateless chatbots fail. Today I want to show you RecallDesk AI—a customer support workspace I built with Hindsight memory and Groq."
- **0:30–1:15 — First Conversation (`customer_001`):**
  "Let's select `customer_001`. First, the customer introduces themselves: *'My name is Rahul. I use your software for my small business. I prefer email support.'* Next, they report a bug: *'Our invoice PDF export keeps crashing with Error 502 whenever we generate monthly GST reports.'* On the right, you can watch the pipeline run `recall()`, Groq inference + structured triage, and `retain()` to store the facts in Hindsight."
- **1:15–2:15 — Before vs After Across a New Session / Restart:**
  "Now let's simulate Rahul coming back days later by clicking **New conversation**—the local chat window is completely empty. First, I'll switch the header toggle to **Stateless** and send *'I am having the same problem again.'* Notice how a normal bot has no idea who Rahul is or what error occurred. Now I'll switch back to **With memory** and send the exact same message. Immediately, Hindsight's **Retrieved memories** ledger pulls Rahul's name, email preference, and the Error 502 GST PDF export issue, Groq greets him by name, flags it as a **Recurring issue**, and escalates priority to high."
- **2:15–3:00 — `reflect()`, Vault, Analytics & Wrap-Up:**
  "We can also click **Brief** to run Hindsight `reflect()` for an executive summary, inspect every stored memory unit in the **Memory vault**, check real recall/retain latency in **Analytics**, and click **Export report** for a printable browser handoff report. The full code is open-source on GitHub—link in the description."

### YouTube Thumbnail Prompt (16:9 — Use in Google Nano Banana / Gemini)

```text
Create a high-contrast 16:9 YouTube thumbnail for a developer tech video. On the left, a clean, confident software engineer looking toward a glowing dark-mode support dashboard interface on the right. On the dashboard screen, show two contrasting chat cards side-by-side: a dimmed red card labeled "NO MEMORY" with a confused bot icon, and a crisp glowing blue/emerald card labeled "HINDSIGHT MEMORY" showing a customer profile card ("Rahul · Error 502 Recalled"). Big bold sans-serif text at the top reading "IT NEVER FORGETS" in crisp white with subtle dark shadow. Clean, high-contrast studio lighting, sharp focus, zero clutter, 16:9 aspect ratio.
```

---

## 5. Form Field #10 (`FEEDBACK`) Draft

```text
The problem statements, Hindsight documentation, and structured Content Submission Guide were clear and practical—especially emphasizing real business workflows and measurable before/after memory behavior. Offering $50 in Hindsight Cloud credits (MEMHACK1218) alongside the local pg0 option made it easy to build and test end-to-end. One area for improvement would be making the initial Hindsight Cloud key scope (Cloud vs Inference API) clearer in the onboarding UI so new builders don't accidentally generate an inference-only key first.
```

---

## 6. Final Submission Checklist

- [x] GitHub Repository ready: `https://github.com/yuvarajpunnor-prog/recalldesk-ai`
- [x] Technical Article written (`article.md`) with zero mentions of "hackathon" + all 3 required Vectorize/Hindsight links
- [x] LinkedIn Post, Reddit Post, Video Script, Thumbnail Prompt, and Feedback drafted above
- [ ] **You publish `article.md`** to Medium / Dev.to / Hashnode and copy its public URL
- [ ] **You publish the LinkedIn Post** (tag **Code.in**, put article URL in 1st comment) and copy the LinkedIn post URL
- [ ] **You publish the Reddit Link Post** on `r/llmdevs`, `r/sideproject`, `r/aiagents`, or `r/aimemory` and copy the Reddit URL
- [ ] **You record & upload the 2–5 min YouTube video** (public) and copy the YouTube URL
- [ ] **You complete the Mandatory Profile Review Form:** `https://forms.gle/oPr1ga2WYzjrmZzf9` (and download Band AI desktop: `https://www.band.ai`)
- [ ] **Provide your 4 personal fields** (`Email ID`, `Phone Number`, `Team Name`, `Team Members`) + your 4 published URLs (Article, LinkedIn, YouTube, Reddit) if you want me to fill and submit the form for you!
