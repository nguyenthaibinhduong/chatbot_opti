// Luồng trò chuyện: render tin nhắn, lịch sử SQLite, nút phản hồi, bản nháp chuyển hỗ trợ và gửi câu hỏi.
import {
  actionButton,
  createSparkleIcon,
  createStreamLineAppender,
  externalLink,
  makeEl,
  renderAnswerContent,
  safeLink,
} from "./dom.js";
import { renderDrawerTurn, syncDrawer } from "./inspector.js";
import { activeAssistant, apiFetch, el, getAccessToken, state, t } from "./state.js";

const isCompactViewport = () => window.matchMedia("(max-width: 1040px)").matches;
const activeKey = () => "opticare-active-" + state.status?.role;

let ensureChatView = () => {};

export function setChatViewHandler(fn) {
  ensureChatView = fn;
}

// Chỉ lưu session_id đang mở trong sessionStorage của tab; toàn bộ lịch sử nằm trong SQLite máy chủ.
function rememberSession(id, version) {
  state.sessionId = id;
  state.version = version;
  try {
    if (id) sessionStorage.setItem(activeKey(), id);
    else sessionStorage.removeItem(activeKey());
  } catch (_) {}
}

export function setHistoryBusy(busy) {
  state.historyBusy = busy;
  const disabled = busy || state.loading;
  el.accessBtn.disabled = disabled;
  el.sendButton.disabled = disabled;
  el.newChatBtn.disabled = disabled;
}

function historyError(key) {
  el.historyError.textContent = t(key);
  el.historyError.hidden = false;
}

function clearActiveConversation() {
  rememberSession(null, null);
  state.messages = [];
  state.selectedTurnIndex = null;
  el.followupStrip.hidden = true;
  renderMessages();
  renderDrawerTurn(null);
}

function buildSupportDraft(index) {
  const turns = state.messages.slice(0, index + 1);
  const last = turns.at(-1);
  const recent = turns.slice(Math.max(0, turns.length - 2));
  const observations = recent.filter((m) => m.role === "user").map((m) => m.content);
  const sources = new Set(recent.flatMap((m) => (m.meta?.citations || []).map((c) => c.url)));
  const lines = [
    t("handoffDevice"),
    ...observations.map((text) => "• " + text),
    "",
    t("handoffChecks"),
    last.content.split("\nArticle URL:")[0].replaceAll("**", ""),
  ];
  if (sources.size) lines.push("", t("handoffSources"), ...sources);

  const draft = makeEl("details", "handoff");
  draft.open = index === state.messages.length - 1;
  const text = document.createElement("textarea");
  text.rows = 6;
  text.setAttribute("aria-label", t("handoff"));
  text.value = last.draft ?? lines.join("\n");
  text.addEventListener("input", () => {
    last.draft = text.value;
  });
  const copy = actionButton(t("copySummary"), "text-action", async () => {
    try {
      await navigator.clipboard.writeText(text.value);
      copy.textContent = t("copied");
    } catch (_) {
      text.select();
      copy.textContent = t("copyManually");
    }
  });
  draft.append(makeEl("summary", "", t("handoff")), makeEl("p", "handoff-note", t("handoffHint")), text, copy);
  return draft;
}

function renderTurnActions(bubble, meta, index) {
  const isLast = index === state.messages.length - 1;
  if (isLast && meta.message_id) {
    const actions = makeEl("div", "chat-feedback");
    for (const value of ["resolved", "unresolved"]) {
      const button = actionButton(t(value), "btn btn-soft", () => saveFeedback(meta, value));
      button.setAttribute("aria-pressed", String(meta.feedback === value));
      actions.appendChild(button);
    }
    bubble.appendChild(actions);
  }
  if (meta.feedback === "unresolved") {
    bubble.appendChild(buildSupportDraft(index));
  }
}

function phaseLabel(phase, botLabel) {
  if (phase === "writing") return t("msgWriting", { name: botLabel });
  return t("msgSearching", { name: botLabel });
}

function createStreamingHead(botLabel, phase) {
  const head = makeEl("div", "msg-head");
  const status = makeEl("span", "gemini-status-text mini", phaseLabel(phase || "writing", botLabel));
  head.append(createSparkleIcon("gemini-sparkle mini"), makeEl("span", "msg-author", botLabel), status);
  return head;
}

function buildMessageRow(msg, index, botLabel) {
  const row = makeEl("article", `msg-row ${msg.role}`);
  if (msg.error) row.classList.add("error");
  if (index === state.selectedTurnIndex) row.classList.add("selected");
  const bubble = makeEl("div", "msg-bubble");

  if (msg.pending && !msg.content) {
    row.dataset.pending = "true";
    bubble.setAttribute("aria-busy", "true");
    const loader = makeEl("div", "gemini-loader");
    loader.setAttribute("role", "status");
    const head = makeEl("div", "gemini-loader-head");
    head.append(
      createSparkleIcon("gemini-sparkle"),
      makeEl("span", "gemini-status-text", phaseLabel(msg.phase, botLabel))
    );
    const bars = makeEl("div", "gemini-bars");
    bars.setAttribute("aria-hidden", "true");
    for (const cls of ["gemini-bar", "gemini-bar mid", "gemini-bar short"]) {
      bars.appendChild(makeEl("div", cls));
    }
    loader.append(head, bars);
    bubble.appendChild(loader);
  } else if (msg.streaming) {
    bubble.setAttribute("aria-busy", "true");
    const body = renderAnswerContent(msg.content);
    const cursor = makeEl("span", "stream-cursor");
    cursor.setAttribute("aria-hidden", "true");
    bubble.append(createStreamingHead(botLabel, msg.phase), body, cursor);
  } else if (msg.role === "user") {
    const body = makeEl("div", "msg-body");
    body.appendChild(makeEl("p", "", msg.content));
    bubble.appendChild(body);
  } else {
    const head = makeEl("div", "msg-head");
    head.appendChild(makeEl("span", "msg-author", botLabel));
    if (msg.meta && !msg.error) {
      const pills = makeEl("div", "msg-meta-pills");
      const pillLabel = msg.meta.guardrails.passed ? t("msgPass") : t("msgCheck");
      pills.appendChild(makeEl("span", `mini-pill ${msg.meta.guardrails.passed ? "pass" : "check"}`, pillLabel));
      pills.appendChild(makeEl("span", "mini-pill", `${(msg.meta.latency_ms / 1000).toFixed(1)}s`));
      head.appendChild(pills);
    }
    bubble.append(head, renderAnswerContent(msg.content));

    if (msg.meta && !msg.error) {
      const bar = makeEl("div", "citations-bar");
      for (const cite of msg.meta.citations || []) {
        if (!cite.valid || !cite.in_retrieved || !safeLink(cite.url)) continue;
        bar.appendChild(externalLink(cite.url, "citation-chip", `${cite.title} ↗`));
      }
      bar.appendChild(
        actionButton(t("inspectRagBtn"), "inspect-link-btn", () => {
          state.selectedTurnIndex = index;
          state.drawerOpen = true;
          syncDrawer();
          renderMessages();
          renderDrawerTurn(msg.meta);
        })
      );
      bubble.appendChild(bar);
      renderTurnActions(bubble, msg.meta, index);
    }
  }

  row.appendChild(bubble);
  return row;
}

export function renderMessages() {
  el.welcomeState.hidden = state.messages.length > 0;
  const botLabel = activeAssistant().name;
  el.messages.replaceChildren(...state.messages.map((msg, i) => buildMessageRow(msg, i, botLabel)));
  el.messages.scrollTop = el.messages.scrollHeight;
}

export function renderHistory() {
  el.historyPanel.hidden = !state.status || (state.status.chat_locked && !getAccessToken());
  el.historyNote.textContent = t("historyNote", { days: state.status?.retention_days });
  el.historyMore.hidden = !state.hasMore;
  if (!state.conversations.length) {
    el.historyList.replaceChildren(makeEl("p", "history-empty", t("historyEmpty")));
    return;
  }
  el.historyList.replaceChildren(
    ...state.conversations.map((item) => {
      const row = makeEl("div", "history-item" + (state.sessionId === item.id ? " active" : ""));
      const open = actionButton("", "history-open", () => openSession(item.id));
      open.title = item.title;
      if (state.sessionId === item.id) open.setAttribute("aria-current", "true");
      const stamp = document.createElement("time");
      const date = new Date(item.updated_at * 1000);
      stamp.dateTime = date.toISOString();
      stamp.textContent = date.toLocaleString(state.lang, { dateStyle: "short", timeStyle: "short" });
      open.append(makeEl("span", "", item.title), stamp);

      const remove = actionButton("×", "history-delete", () => deleteSession(item));
      remove.title = t("deleteBtn") + " · " + item.title;
      remove.setAttribute("aria-label", remove.title);
      row.append(open, remove);
      return row;
    })
  );
}

export async function loadHistory(more = false) {
  if (!state.status || (state.status.chat_locked && !getAccessToken())) return;
  el.historyMore.disabled = true;
  try {
    const res = await apiFetch("/api/conversations?offset=" + (more ? state.conversations.length : 0));
    if (!res.ok) throw new Error();
    const page = await res.json();
    state.conversations = more ? state.conversations.concat(page.items) : page.items;
    state.hasMore = page.has_more;
    renderHistory();
  } catch (_) {
    historyError("historyError");
  } finally {
    el.historyMore.disabled = false;
  }
}

async function restoreSession(id) {
  try {
    const res = await apiFetch("/api/conversations/" + id);
    if (res.status === 404) {
      if (state.sessionId === id || !state.sessionId) clearActiveConversation();
      await loadHistory();
      return;
    }
    if (!res.ok) throw new Error();
    const saved = await res.json();
    state.messages = saved.messages;
    rememberSession(saved.id, saved.version);
    state.selectedTurnIndex = state.messages.length - 1;
    el.followupStrip.hidden = el.historyError.hidden = true;
    renderHistory();
    renderMessages();
    renderDrawerTurn(state.messages.at(-1)?.meta);
    if (isCompactViewport()) el.historyPanel.open = false;
  } catch (_) {
    historyError("historyError");
  }
}

export async function enterWorkspace() {
  setHistoryBusy(true);
  state.conversations = [];
  state.hasMore = false;
  el.historyError.hidden = true;
  clearActiveConversation();
  renderHistory();
  try {
    if (el.historyPanel.hidden) return;
    await loadHistory();
    let id;
    try {
      id = sessionStorage.getItem(activeKey());
    } catch (_) {}
    if (id && /^[a-f0-9]{32}$/.test(id)) await restoreSession(id);
  } finally {
    setHistoryBusy(false);
  }
}

async function openSession(id) {
  if (state.loading || state.historyBusy) return;
  setHistoryBusy(true);
  try {
    el.chatInput.value = "";
    await restoreSession(id);
  } finally {
    setHistoryBusy(false);
  }
}

async function deleteSession(item) {
  if (state.loading || state.historyBusy || !confirm(t("historyDelete", { title: item.title }))) return;
  setHistoryBusy(true);
  try {
    const res = await apiFetch("/api/conversations/" + item.id, { method: "DELETE" });
    if (!res.ok && res.status !== 404) throw new Error();
    if (item.id === state.sessionId) clearActiveConversation();
    await loadHistory();
  } catch (_) {
    historyError("historyError");
  } finally {
    setHistoryBusy(false);
  }
}

async function saveFeedback(meta, feedback) {
  if (state.loading || state.historyBusy || !state.sessionId) return;
  setHistoryBusy(true);
  try {
    const res = await apiFetch("/api/conversations/" + state.sessionId + "/feedback", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_id: meta.message_id, feedback }),
    });
    if (!res.ok) throw new Error();
    meta.feedback = feedback;
    renderMessages();
  } catch (_) {
    historyError("feedbackError");
  } finally {
    setHistoryBusy(false);
  }
}

function updateFollowupSuggestion(question) {
  const isScheduleQ1 =
    /weekdays|9\s*am.*5\s*pm|playlist.*logo/i.test(question) &&
    !state.messages.some((m) => m.role === "user" && /default content/i.test(m.content));
  el.followupStrip.hidden = !isScheduleQ1;
}

function parseSseBuffer(buffer, onEvent) {
  const frames = buffer.split(/\r?\n\r?\n/);
  const remainder = frames.pop() ?? "";
  for (const frame of frames) {
    let eventName = "message";
    const dataLines = [];
    for (const line of frame.split(/\r?\n/)) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) continue;
    let payload = {};
    try {
      payload = JSON.parse(dataLines.join("\n"));
    } catch (_) {
      continue;
    }
    onEvent(eventName, payload);
  }
  return remainder;
}

const isNearBottom = () =>
  el.messages.scrollHeight - el.messages.scrollTop - el.messages.clientHeight < 120;

export async function sendQuestion(rawQuestion) {
  const question = rawQuestion.trim();
  if (!question || state.loading || state.historyBusy) return;
  if (state.status?.chat_locked && !getAccessToken()) {
    el.chatInput.value = question;
    el.accessDialog.showModal();
    return;
  }
  if (state.view !== "chat") ensureChatView();

  state.loading = true;
  if (isCompactViewport()) el.historyPanel.open = false;
  el.newChatBtn.disabled = el.accessBtn.disabled = el.sendButton.disabled = true;
  el.historyError.hidden = true;
  el.chatInput.value = "";

  state.messages.push({ role: "user", content: question });
  const pendingIdx = state.messages.length;
  const pendingMsg = { role: "assistant", content: "", pending: true, phase: "searching" };
  state.messages.push(pendingMsg);
  renderMessages();

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 45000);
  let streamBody = null;
  let lineAppender = null;
  let doneData = null;
  let streamError = null;

  const updatePendingPhase = (phase) => {
    pendingMsg.phase = phase || "searching";
    const row = el.messages.children[pendingIdx];
    const statusNode = row?.querySelector(".gemini-status-text");
    if (statusNode) statusNode.textContent = phaseLabel(pendingMsg.phase, activeAssistant().name);
  };

  const ensureStreamDom = () => {
    const row = el.messages.children[pendingIdx];
    if (!row) return false;
    if (streamBody && streamBody.isConnected && row.contains(streamBody)) return true;
    const existingBody = row.querySelector(".msg-body");
    if (existingBody && !pendingMsg.pending) {
      streamBody = existingBody;
      lineAppender = createStreamLineAppender(streamBody, true);
      return true;
    }
    const bubble = row.querySelector(".msg-bubble");
    if (!bubble) return false;
    delete row.dataset.pending;
    bubble.setAttribute("aria-busy", "true");
    streamBody = makeEl("div", "msg-body");
    const cursor = makeEl("span", "stream-cursor");
    cursor.setAttribute("aria-hidden", "true");
    bubble.replaceChildren(createStreamingHead(activeAssistant().name, pendingMsg.phase), streamBody, cursor);
    lineAppender = createStreamLineAppender(streamBody, true);
    return true;
  };

  const handleSseEvent = (eventName, payload) => {
    if (eventName === "status") {
      updatePendingPhase(payload.phase);
      return;
    }
    if (eventName === "delta") {
      const line = typeof payload.text === "string" ? payload.text : "";
      const stickBottom = isNearBottom();
      const firstLine = pendingMsg.pending;
      pendingMsg.pending = false;
      pendingMsg.streaming = true;
      pendingMsg.content = pendingMsg.content ? `${pendingMsg.content}\n${line}` : line;
      if (firstLine || !streamBody || !streamBody.isConnected) {
        if (ensureStreamDom() && lineAppender) lineAppender.appendLine(line);
      } else if (lineAppender) {
        lineAppender.appendLine(line);
      }
      if (stickBottom) el.messages.scrollTop = el.messages.scrollHeight;
      return;
    }
    if (eventName === "done") {
      doneData = payload;
      return;
    }
    if (eventName === "error") {
      streamError = new Error(payload.detail || t("apiCallErr"));
    }
  };

  try {
    const res = await apiFetch("/api/chat/stream", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      signal: controller.signal,
      body: JSON.stringify({
        question,
        session_id: state.sessionId,
        version: state.version,
        mode: state.selectedMode,
        model: state.selectedModel,
        lang: state.lang,
      }),
    });
    if (res.status === 409 || res.status === 404) {
      await loadHistory();
      el.chatInput.value = question;
      throw new Error(t("conversationChanged"));
    }
    if (res.status === 429 && res.headers.has("Retry-After")) {
      throw new Error(t("rateLimit", { seconds: res.headers.get("Retry-After") }));
    }
    if (!res.ok) {
      const rawText = await res.text();
      let errData = null;
      try {
        errData = rawText ? JSON.parse(rawText) : {};
      } catch (_) {}
      throw new Error((errData && errData.detail) || rawText || `HTTP ${res.status}`);
    }
    if (!res.body) throw new Error(t("invalidServerResp"));

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      buffer = parseSseBuffer(buffer, handleSseEvent);
      if (streamError) break;
    }
    buffer += decoder.decode();
    if (!streamError && buffer.trim()) parseSseBuffer(buffer + "\n\n", handleSseEvent);

    if (streamError) throw streamError;
    if (!doneData) throw new Error(t("invalidServerResp"));

    state.messages[pendingIdx] = { role: "assistant", content: doneData.answer, meta: doneData };
    rememberSession(doneData.session_id, doneData.version);
    state.selectedTurnIndex = pendingIdx;
    renderMessages();
    renderDrawerTurn(doneData);
    updateFollowupSuggestion(question);
    await loadHistory();
  } catch (err) {
    const msg = err?.name === "AbortError" ? t("timeoutErr") : err?.message || t("apiCallErr");
    state.messages[pendingIdx] = { role: "assistant", content: msg, error: true };
    renderMessages();
  } finally {
    clearTimeout(timeoutId);
    state.loading = false;
    el.newChatBtn.disabled = el.accessBtn.disabled = el.sendButton.disabled = false;
    el.chatInput.focus();
  }
}

export function resetConversation() {
  if (state.loading || state.historyBusy) return;
  el.chatInput.value = "";
  el.historyError.hidden = true;
  clearActiveConversation();
  renderHistory();
  el.chatInput.focus();
}
