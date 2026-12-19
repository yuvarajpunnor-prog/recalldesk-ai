"use strict";

const state = {
  activeCustomerId: "customer_001",
  activeSessionId: "",
  activeView: "workspace",
  useMemory: true,
  customers: [],
  sessions: [],
  lastMessageCount: -1,
  isSending: false,
};

const els = {
  sidebar: document.getElementById("sidebar"),
  mobileMenuBtn: document.getElementById("mobileMenuBtn"),
  navItems: document.querySelectorAll(".nav-item"),
  views: {
    workspace: document.getElementById("view-workspace"),
    vault: document.getElementById("view-vault"),
    analytics: document.getElementById("view-analytics"),
    guide: document.getElementById("view-guide"),
  },
  globalBanner: document.getElementById("globalBanner"),
  globalBannerTitle: document.getElementById("globalBannerTitle"),
  globalBannerMessage: document.getElementById("globalBannerMessage"),
  closeBannerBtn: document.getElementById("closeBannerBtn"),

  newCustomerForm: document.getElementById("newCustomerForm"),
  newCustomerInput: document.getElementById("newCustomerInput"),
  customerList: document.getElementById("customerList"),
  customerCountBadge: document.getElementById("customerCountBadge"),

  testConnectionsBtn: document.getElementById("testConnectionsBtn"),
  hindsightStatusBadge: document.getElementById("hindsightStatusBadge"),
  groqStatusBadge: document.getElementById("groqStatusBadge"),
  dbStatusBadge: document.getElementById("dbStatusBadge"),

  activeCustomerAvatar: document.getElementById("activeCustomerAvatar"),
  activeCustomerTitle: document.getElementById("activeCustomerTitle"),
  activeCustomerTag: document.getElementById("activeCustomerTag"),
  sessionSelect: document.getElementById("sessionSelect"),
  newSessionBtn: document.getElementById("newSessionBtn"),
  exportReportBtn: document.getElementById("exportReportBtn"),
  modeMemoryBtn: document.getElementById("modeMemoryBtn"),
  modeStatelessBtn: document.getElementById("modeStatelessBtn"),
  reflectBtn: document.getElementById("reflectBtn"),
  reflectBox: document.getElementById("reflectBox"),

  chatMessages: document.getElementById("chatMessages"),
  pipelineIndicator: document.getElementById("pipelineIndicator"),
  chatErrorBox: document.getElementById("chatErrorBox"),
  chatForm: document.getElementById("chatForm"),
  messageInput: document.getElementById("messageInput"),
  sendBtn: document.getElementById("sendBtn"),
  demoChips: document.querySelectorAll(".demo-chip"),

  profileCustomerId: document.getElementById("profileCustomerId"),
  profileDisplayName: document.getElementById("profileDisplayName"),
  profileChannel: document.getElementById("profileChannel"),
  profileBusiness: document.getElementById("profileBusiness"),
  profileBankId: document.getElementById("profileBankId"),
  profileCounts: document.getElementById("profileCounts"),
  profileRecurringBadge: document.getElementById("profileRecurringBadge"),
  triageBadgeRow: document.getElementById("triageBadgeRow"),
  triageCategoryPill: document.getElementById("triageCategoryPill"),
  triagePriorityPill: document.getElementById("triagePriorityPill"),
  triageSentimentPill: document.getElementById("triageSentimentPill"),
  triageActionText: document.getElementById("triageActionText"),

  recalledCountBadge: document.getElementById("recalledCountBadge"),
  recalledMemoriesList: document.getElementById("recalledMemoriesList"),
  activityFeed: document.getElementById("activityFeed"),

  vaultCustomerId: document.getElementById("vaultCustomerId"),
  refreshVaultBtn: document.getElementById("refreshVaultBtn"),
  vaultErrorBox: document.getElementById("vaultErrorBox"),
  vaultMemoryList: document.getElementById("vaultMemoryList"),

  refreshAnalyticsBtn: document.getElementById("refreshAnalyticsBtn"),
  analyticsKpiGrid: document.getElementById("analyticsKpiGrid"),
  analyticsCategories: document.getElementById("analyticsCategories"),
  analyticsPriorities: document.getElementById("analyticsPriorities"),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSafeMarkdown(rawText) {
  const escaped = escapeHtml(rawText);
  const inlineFormatted = escaped
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

  const lines = inlineFormatted.split(/\r?\n/);
  let html = "";
  let inList = false;

  for (const line of lines) {
    const bulletMatch = line.match(/^\s*[-*]\s+(.*)$/);
    if (bulletMatch) {
      if (!inList) {
        html += "<ul>";
        inList = true;
      }
      html += `<li>${bulletMatch[1]}</li>`;
    } else {
      if (inList) {
        html += "</ul>";
        inList = false;
      }
      if (line.trim()) {
        html += `<p>${line}</p>`;
      }
    }
  }
  if (inList) html += "</ul>";
  return html || `<p>${inlineFormatted}</p>`;
}

function formatTime(isoString) {
  if (!isoString) return "";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function initialsFromId(customerId) {
  const clean = (customerId || "CU").replace(/[^A-Za-z0-9]/g, "");
  return clean.slice(0, 2).toUpperCase() || "CU";
}

function showBanner(title, message, isError = false) {
  els.globalBannerTitle.textContent = title;
  els.globalBannerMessage.textContent = message;
  els.globalBanner.classList.toggle("error", isError);
  els.globalBanner.classList.remove("hidden");
}

function hideBanner() {
  els.globalBanner.classList.add("hidden");
}

function showChatError(message) {
  els.chatErrorBox.textContent = message;
  els.chatErrorBox.classList.remove("hidden");
}

function clearChatError() {
  els.chatErrorBox.textContent = "";
  els.chatErrorBox.classList.add("hidden");
}

function setStatusText(el, kind, text) {
  el.className = `status-text ${kind}`;
  el.textContent = text;
}

async function fetchHealth(live = false) {
  try {
    const res = await fetch(`/api/health?live=${live ? "1" : "0"}`);
    const data = await res.json();

    els.profileBankId.textContent = data.hindsight?.bank_id || "Not set";

    if (!data.ready && data.missing_env?.length) {
      showBanner(
        "Setup Required (.env)",
        `Add these variables in your .env file to enable live AI & memory: ${data.missing_env.join(", ")}. See the Setup & Demo Guide tab.`,
        false
      );
    } else if (live && data.hindsight?.connected && data.groq?.connected) {
      hideBanner();
    }

    if (!data.hindsight?.configured) {
      setStatusText(els.hindsightStatusBadge, "warn", "Missing .env");
    } else if (data.hindsight.connected === true) {
      setStatusText(
        els.hindsightStatusBadge,
        "ok",
        `Connected (${data.hindsight.latency_ms ?? 0}ms)`
      );
    } else if (data.hindsight.connected === false) {
      setStatusText(els.hindsightStatusBadge, "err", "Error");
      showBanner("Hindsight error", data.hindsight.message, true);
    } else {
      setStatusText(els.hindsightStatusBadge, "pending", "Configured");
    }

    if (!data.groq?.configured) {
      setStatusText(els.groqStatusBadge, "warn", "Missing .env");
    } else if (data.groq.connected === true) {
      setStatusText(els.groqStatusBadge, "ok", `Ready (${data.groq.latency_ms ?? 0}ms)`);
    } else if (data.groq.connected === false) {
      setStatusText(els.groqStatusBadge, "err", "Error");
      showBanner("Groq API error", data.groq.message, true);
    } else {
      setStatusText(els.groqStatusBadge, "pending", "Configured");
    }
  } catch (err) {
    setStatusText(els.hindsightStatusBadge, "err", "Offline");
    setStatusText(els.groqStatusBadge, "err", "Offline");
  }
}

async function loadCustomers() {
  const res = await fetch("/api/customers");
  const data = await res.json();
  state.customers = data.customers || [];
  renderCustomers();
}

function renderCustomers() {
  els.customerCountBadge.textContent = String(state.customers.length);
  if (!state.customers.length) {
    els.customerList.innerHTML = `<div class="empty-state-sm">No customers yet.</div>`;
    return;
  }

  els.customerList.innerHTML = state.customers
    .map((cust) => {
      const isActive = cust.customer_id === state.activeCustomerId;
      const nameTag = cust.display_name ? ` · ${cust.display_name}` : "";
      return `
        <button
          type="button"
          class="customer-item ${isActive ? "active" : ""}"
          data-customer-id="${escapeHtml(cust.customer_id)}"
        >
          <span class="customer-item-id">${escapeHtml(cust.customer_id)}${escapeHtml(nameTag)}</span>
          <span class="customer-item-meta">${cust.message_count || 0} msgs</span>
        </button>
      `;
    })
    .join("");

  els.customerList.querySelectorAll(".customer-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectCustomer(btn.getAttribute("data-customer-id"));
      els.sidebar.classList.remove("open");
    });
  });
}

async function selectCustomer(customerId, sessionId = "") {
  state.activeCustomerId = customerId;
  state.activeSessionId = sessionId;
  clearChatError();

  els.activeCustomerTitle.textContent = customerId;
  els.activeCustomerAvatar.textContent = initialsFromId(customerId);
  els.activeCustomerTag.textContent = `tag: customer:${customerId}`;
  els.profileCustomerId.textContent = customerId;
  els.vaultCustomerId.textContent = customerId;
  els.exportReportBtn.href = `/api/customers/${encodeURIComponent(customerId)}/export`;
  els.reflectBox.classList.add("hidden");
  els.reflectBox.textContent = "";

  renderCustomers();

  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  const res = await fetch(`/api/customers/${encodeURIComponent(customerId)}/history${query}`);
  const data = await res.json();
  if (!res.ok) {
    showChatError(data.error || "Failed to load customer history.");
    return;
  }

  state.sessions = data.sessions || [];
  state.activeSessionId = data.active_session_id || "";
  state.lastMessageCount = (data.messages || []).length;

  renderSessions();
  renderProfile(data.customer, data.latest_triage || {});
  renderMessages(data.messages || []);
  renderRecalledMemories(data.latest_recalled_memories || []);
  renderActivityFeed(data.activity_logs || []);

  if (state.activeView === "vault") loadVaultMemories();
  if (state.activeView === "analytics") loadAnalytics();
}

function renderSessions() {
  els.sessionSelect.innerHTML = state.sessions
    .map(
      (s) => `
      <option value="${escapeHtml(s.session_id)}" ${
        s.session_id === state.activeSessionId ? "selected" : ""
      }>
        ${escapeHtml(s.title)} (${s.message_count || 0})
      </option>
    `
    )
    .join("");
}

function renderProfile(customer, triage = {}) {
  if (!customer) return;
  els.profileCustomerId.textContent = customer.customer_id || state.activeCustomerId;
  els.profileDisplayName.textContent = customer.display_name || triage.customer_name || "-";
  els.profileChannel.textContent = customer.preferred_channel || triage.preferred_channel || "-";
  els.profileBusiness.textContent = customer.business_context || triage.business_context || "-";
  const sessCount = customer.session_count ?? state.sessions.length ?? 0;
  const msgCount = customer.message_count ?? 0;
  els.profileCounts.textContent = `${sessCount} / ${msgCount}`;

  els.profileRecurringBadge.style.display = triage.recurring_issue ? "inline-flex" : "none";

  const cat = triage.category || customer.last_category;
  const prio = triage.priority || customer.last_priority;
  const sent = triage.sentiment || customer.last_sentiment;

  if (cat || prio || sent) {
    els.triageBadgeRow.classList.remove("hidden");
    els.triageCategoryPill.textContent = cat || "General support";
    els.triagePriorityPill.textContent = `Priority: ${prio || "medium"}`;
    els.triagePriorityPill.className = `triage-tag ${prio || ""}`;
    els.triageSentimentPill.textContent = `Sentiment: ${sent || "neutral"}`;
    els.triageSentimentPill.className = `triage-tag ${sent || ""}`;
  } else {
    els.triageBadgeRow.classList.add("hidden");
  }

  if (triage.recommended_action) {
    els.triageActionText.textContent = `Next action: ${triage.recommended_action}`;
    els.triageActionText.classList.remove("hidden");
  } else {
    els.triageActionText.classList.add("hidden");
  }
}

function renderMessages(messages) {
  if (!messages.length) {
    els.chatMessages.innerHTML = `
      <div class="empty-chat-welcome">
        <h3>Ready for <code>${escapeHtml(state.activeCustomerId)}</code></h3>
        <p>
          Send a support message below. RecallDesk AI will first call Hindsight
          <code>recall()</code> for this customer, generate a personalized reply &amp; triage via Groq,
          and store new context with Hindsight <code>retain()</code>.
        </p>
      </div>
    `;
    return;
  }

  els.chatMessages.innerHTML = messages
    .map((msg) => {
      const isAssistant = msg.role === "assistant";
      const recalledCount = (msg.recalled_memories || []).length;
      const retainedOk = msg.retain_status && msg.retain_status.success;
      const bodyHtml = isAssistant ? renderSafeMarkdown(msg.content) : escapeHtml(msg.content);

      const isStateless = msg.retain_status && msg.retain_status.stateless;
      const statusNote = isStateless
        ? "Stateless baseline (memory off)"
        : `${recalledCount} recalled${retainedOk ? " · retained" : ""}`;
      const actionsBar = isAssistant
        ? `<div class="message-actions">
            <span class="message-memory-note">${statusNote}</span>
            <button type="button" class="copy-btn" data-copy="${escapeHtml(msg.content)}">Copy</button>
           </div>`
        : "";

      return `
        <article class="message-bubble ${isAssistant ? "assistant" : "user"}">
          <div class="message-meta">
            <strong>${isAssistant ? "RecallDesk AI" : escapeHtml(state.activeCustomerId)}</strong>
            <span>${formatTime(msg.created_at)}</span>
          </div>
          <div class="message-body">${bodyHtml}</div>
          ${actionsBar}
        </article>
      `;
    })
    .join("");

  els.chatMessages.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.getAttribute("data-copy") || "");
        btn.textContent = "Copied";
        setTimeout(() => {
          btn.textContent = "Copy";
        }, 1200);
      } catch (_) {}
    });
  });

  els.chatMessages.scrollTop = els.chatMessages.scrollHeight;
}

function renderRecalledMemories(memories) {
  const list = memories || [];
  els.recalledCountBadge.textContent = String(list.length);

  if (!list.length) {
    els.recalledMemoriesList.innerHTML = `
      <div class="empty-state-sm">
        No memories recalled yet. Send a message to run <code>recall()</code>
      </div>
    `;
    return;
  }

  els.recalledMemoriesList.innerHTML = list
    .map((mem) => {
      const when = mem.occurred_start || mem.mentioned_at || "";
      return `
        <div class="memory-item">
          <div class="memory-item-top">
            <span class="memory-type-label">${escapeHtml(mem.type || "memory")}</span>
            <span class="memory-time">${escapeHtml(when ? formatTime(when) : "Hindsight")}</span>
          </div>
          <p class="memory-text">${escapeHtml(mem.text || "")}</p>
        </div>
      `;
    })
    .join("");
}

function renderActivityFeed(logs) {
  if (!logs || !logs.length) {
    els.activityFeed.innerHTML = `<div class="empty-state-sm">No memory activity recorded yet.</div>`;
    return;
  }

  els.activityFeed.innerHTML = logs
    .map((log) => {
      const badgeClass = log.status === "error" ? "error" : log.event_type;
      return `
        <div class="activity-item">
          <span class="activity-badge ${escapeHtml(badgeClass)}">${escapeHtml(log.event_type)}</span>
          <span class="activity-summary">${escapeHtml(log.summary)}</span>
          <span class="activity-ms">${log.duration_ms ? `${log.duration_ms}ms` : ""}</span>
        </div>
      `;
    })
    .join("");
}

function setPipelineStage(activeStage) {
  const stages = ["recall", "groq", "retain"];
  const activeIdx = stages.indexOf(activeStage);
  els.pipelineIndicator.querySelectorAll(".pipeline-step").forEach((stepEl) => {
    const stepName = stepEl.getAttribute("data-step");
    const idx = stages.indexOf(stepName);
    stepEl.classList.remove("active", "done");
    if (idx < activeIdx) stepEl.classList.add("done");
    if (idx === activeIdx) stepEl.classList.add("active");
  });
}

async function sendMessage(event) {
  if (event) event.preventDefault();
  if (state.isSending) return;

  const text = els.messageInput.value.trim();
  if (!text) return;

  clearChatError();
  state.isSending = true;
  els.sendBtn.disabled = true;
  els.messageInput.value = "";

  const existingEmpty = els.chatMessages.querySelector(".empty-chat-welcome");
  if (existingEmpty) existingEmpty.remove();

  els.chatMessages.insertAdjacentHTML(
    "beforeend",
    `
      <article class="message-bubble user">
        <div class="message-meta">
          <strong>${escapeHtml(state.activeCustomerId)}</strong>
          <span>Sending...</span>
        </div>
        <div class="message-body">${escapeHtml(text)}</div>
      </article>
    `
  );
  els.chatMessages.scrollTop = els.chatMessages.scrollHeight;

  els.pipelineIndicator.classList.remove("hidden");
  setPipelineStage("recall");

  const stageTimer1 = setTimeout(() => {
    if (state.isSending) setPipelineStage("groq");
  }, 550);
  const stageTimer2 = setTimeout(() => {
    if (state.isSending) setPipelineStage("retain");
  }, 1400);

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        customer_id: state.activeCustomerId,
        session_id: state.activeSessionId,
        message: text,
        use_memory: state.useMemory,
      }),
    });
    const data = await res.json();

    clearTimeout(stageTimer1);
    clearTimeout(stageTimer2);

    if (!res.ok) {
      showChatError(data.error || "Request failed.");
      await selectCustomer(state.activeCustomerId, state.activeSessionId);
      return;
    }

    if (data.retain_warning) {
      showBanner("Hindsight Retain Warning", data.retain_warning, true);
    }

    await loadCustomers();
    await selectCustomer(state.activeCustomerId, data.session_id);
    renderProfile(data.customer, data.triage || {});
    renderRecalledMemories(data.recalled_memories || []);
    renderActivityFeed(data.activity_logs || []);
  } catch (err) {
    clearTimeout(stageTimer1);
    clearTimeout(stageTimer2);
    showChatError(`Network error while contacting RecallDesk AI backend: ${err.message}`);
  } finally {
    state.isSending = false;
    els.sendBtn.disabled = false;
    els.pipelineIndicator.classList.add("hidden");
    els.messageInput.focus();
  }
}

async function loadVaultMemories() {
  els.vaultCustomerId.textContent = state.activeCustomerId;
  els.vaultErrorBox.classList.add("hidden");
  els.vaultMemoryList.innerHTML = `<div class="empty-state-sm">Loading persisted memories from Hindsight Cloud...</div>`;

  try {
    const res = await fetch(`/api/customers/${encodeURIComponent(state.activeCustomerId)}/memories`);
    const data = await res.json();
    if (!res.ok) {
      els.vaultErrorBox.textContent = data.error || "Could not load memories from Hindsight Cloud.";
      els.vaultErrorBox.classList.remove("hidden");
      els.vaultMemoryList.innerHTML = "";
      return;
    }

    const memories = data.memories || [];
    if (!memories.length) {
      els.vaultMemoryList.innerHTML = `
        <div class="empty-state-sm">
          No memories stored in Hindsight Cloud yet for <code>${escapeHtml(state.activeCustomerId)}</code>.
        </div>
      `;
      return;
    }

    els.vaultMemoryList.innerHTML = memories
      .map(
        (m) => `
        <div class="memory-item">
          <div class="memory-item-top">
            <span class="memory-type-label">${escapeHtml(m.type || "memory")}</span>
            <span class="memory-time">${escapeHtml(m.mentioned_at || m.occurred_start || "")}</span>
          </div>
          <p class="memory-text">${escapeHtml(m.text || "")}</p>
        </div>
      `
      )
      .join("");
  } catch (err) {
    els.vaultErrorBox.textContent = `Network error: ${err.message}`;
    els.vaultErrorBox.classList.remove("hidden");
    els.vaultMemoryList.innerHTML = "";
  }
}

function renderDistribution(targetEl, countsMap) {
  const entries = Object.entries(countsMap || {});
  if (!entries.length) {
    targetEl.innerHTML = `<div class="empty-state-sm">No interactions recorded yet.</div>`;
    return;
  }
  const maxVal = Math.max(...entries.map(([, v]) => v), 1);
  targetEl.innerHTML = entries
    .sort((a, b) => b[1] - a[1])
    .map(([label, count]) => {
      const pct = Math.round((count / maxVal) * 100);
      return `
        <div>
          <div class="dist-row-head">
            <span>${escapeHtml(label)}</span>
            <strong>${count}</strong>
          </div>
          <div class="dist-track"><div class="dist-fill" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");
}

async function loadAnalytics() {
  const res = await fetch("/api/analytics");
  const data = await res.json();
  const a = data.analytics || {};

  const kpis = [
    { label: "Customers Tracked", value: a.total_customers ?? 0, sub: `${a.total_sessions ?? 0} total conversations` },
    { label: "Hindsight Recalls", value: a.recall_calls ?? 0, sub: `Avg ${a.avg_recall_ms ?? 0}ms latency` },
    { label: "Hindsight Retains", value: a.retain_calls ?? 0, sub: `Avg ${a.avg_retain_ms ?? 0}ms latency` },
    { label: "Memory-Assisted Replies", value: `${a.memory_hit_rate_pct ?? 0}%`, sub: `${a.total_memories_recalled ?? 0} memories recalled` },
    { label: "Recurring Issues Caught", value: a.recurring_issues_detected ?? 0, sub: "Proactively linked via Hindsight" },
    { label: "Avg Groq Inference", value: `${a.avg_groq_ms ?? 0}ms`, sub: `${a.total_replies ?? 0} replies generated` },
  ];

  els.analyticsKpiGrid.innerHTML = kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label">${escapeHtml(k.label)}</div>
        <div class="kpi-value">${escapeHtml(k.value)}</div>
        <div class="kpi-sub">${escapeHtml(k.sub)}</div>
      </div>
    `
    )
    .join("");

  renderDistribution(els.analyticsCategories, a.categories);
  renderDistribution(els.analyticsPriorities, a.priorities);
}

function switchView(viewName) {
  state.activeView = viewName;
  els.navItems.forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
  });
  Object.entries(els.views).forEach(([key, section]) => {
    section.classList.toggle("hidden", key !== viewName);
    section.classList.toggle("active", key === viewName);
  });
  if (viewName === "vault") loadVaultMemories();
  if (viewName === "analytics") loadAnalytics();
}

// Event Listeners
els.navItems.forEach((btn) => {
  btn.addEventListener("click", () => {
    switchView(btn.getAttribute("data-view"));
    els.sidebar.classList.remove("open");
  });
});

els.mobileMenuBtn.addEventListener("click", () => {
  els.sidebar.classList.toggle("open");
});

els.closeBannerBtn.addEventListener("click", hideBanner);

els.testConnectionsBtn.addEventListener("click", () => {
  setStatusText(els.hindsightStatusBadge, "pending", "Testing");
  setStatusText(els.groqStatusBadge, "pending", "Testing");
  fetchHealth(true);
});

els.newCustomerForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = els.newCustomerInput.value.trim();
  if (!id) return;

  const res = await fetch("/api/customers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ customer_id: id }),
  });
  const data = await res.json();
  if (!res.ok) {
    showChatError(data.error || "Invalid customer ID.");
    return;
  }
  els.newCustomerInput.value = "";
  await loadCustomers();
  await selectCustomer(data.customer.customer_id);
});

els.sessionSelect.addEventListener("change", () => {
  selectCustomer(state.activeCustomerId, els.sessionSelect.value);
});

els.newSessionBtn.addEventListener("click", async () => {
  const res = await fetch(
    `/api/customers/${encodeURIComponent(state.activeCustomerId)}/sessions`,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) }
  );
  const data = await res.json();
  if (res.ok && data.session) {
    await selectCustomer(state.activeCustomerId, data.session.session_id);
  }
});

els.demoChips.forEach((chip) => {
  chip.addEventListener("click", async () => {
    const targetCustomer = chip.getAttribute("data-customer");
    const promptText = chip.getAttribute("data-prompt");
    if (targetCustomer && state.activeCustomerId !== targetCustomer) {
      await selectCustomer(targetCustomer);
    }
    els.messageInput.value = promptText;
    els.messageInput.focus();
  });
});

els.chatForm.addEventListener("submit", sendMessage);

els.messageInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

els.refreshVaultBtn.addEventListener("click", loadVaultMemories);
els.refreshAnalyticsBtn.addEventListener("click", loadAnalytics);

els.modeMemoryBtn.addEventListener("click", () => {
  state.useMemory = true;
  els.modeMemoryBtn.classList.add("active");
  els.modeStatelessBtn.classList.remove("active");
});

els.modeStatelessBtn.addEventListener("click", () => {
  state.useMemory = false;
  els.modeStatelessBtn.classList.add("active");
  els.modeMemoryBtn.classList.remove("active");
});

els.reflectBtn.addEventListener("click", async () => {
  els.reflectBtn.disabled = true;
  els.reflectBox.classList.remove("hidden");
  els.reflectBox.textContent = "Synthesizing brief via Hindsight reflect()...";
  try {
    const res = await fetch(
      `/api/customers/${encodeURIComponent(state.activeCustomerId)}/reflect`,
      { method: "POST" }
    );
    const data = await res.json();
    if (!res.ok) {
      els.reflectBox.textContent = data.error || "Could not synthesize brief.";
    } else {
      els.reflectBox.textContent = data.brief;
      await selectCustomer(state.activeCustomerId, state.activeSessionId);
      els.reflectBox.classList.remove("hidden");
      els.reflectBox.textContent = data.brief;
    }
  } catch (err) {
    els.reflectBox.textContent = `Network error: ${err.message}`;
  } finally {
    els.reflectBtn.disabled = false;
  }
});

async function syncActiveCustomerQuietly() {
  if (state.isSending || document.hidden) return;
  try {
    await loadCustomers();
    if (state.activeView !== "workspace") return;
    const query = state.activeSessionId
      ? `?session_id=${encodeURIComponent(state.activeSessionId)}`
      : "";
    const res = await fetch(
      `/api/customers/${encodeURIComponent(state.activeCustomerId)}/history${query}`
    );
    if (!res.ok) return;
    const data = await res.json();
    const msgs = data.messages || [];
    if (msgs.length !== state.lastMessageCount) {
      state.lastMessageCount = msgs.length;
      state.sessions = data.sessions || [];
      renderSessions();
      renderProfile(data.customer, data.latest_triage || {});
      renderMessages(msgs);
      renderRecalledMemories(data.latest_recalled_memories || []);
      renderActivityFeed(data.activity_logs || []);
    }
  } catch (_) {}
}

// Boot Application
(async function init() {
  await fetchHealth(false);
  await loadCustomers();
  await selectCustomer("customer_001");
  fetchHealth(true);
  setInterval(syncActiveCustomerQuietly, 30000);
})();
