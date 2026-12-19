// Điểm khởi chạy frontend: điều hướng tab, áp dụng bản dịch VI/EN và gắn toàn bộ sự kiện giao diện.
import {
  enterWorkspace,
  loadHistory,
  renderHistory,
  renderMessages,
  resetConversation,
  sendQuestion,
  setChatViewHandler,
  setHistoryBusy,
} from "./chat.js";
import { applyStoredScheme, initDialogBackdropFallback, showFeedback, toggleTheme } from "./dom.js";
import { LANG_STORAGE_KEY } from "./i18n.js";
import { renderDrawerTurn, syncDrawer } from "./inspector.js";
import {
  loadBaseArticles,
  loadCustomSources,
  renderCatalogPagination,
  setSelectedFile,
  submitFileIngest,
  submitTextIngest,
  submitUrlIngest,
  switchUploadTab,
  updateCatalogCountLine,
} from "./knowledge.js";
import { apiFetch, el, getAccessToken, setAccessToken, state, t } from "./state.js";
import {
  fetchStatus,
  openAssistantDialog,
  renderAssistant,
  renderSetupBannerText,
  renderStatus,
  saveAssistant,
  updateAssistantMetaLine,
  updateKbStoreBadge,
  updateStatusPillLabel,
} from "./status.js";

function switchView(target) {
  state.view = target;
  const isChat = target === "chat";
  el.viewChat.hidden = !isChat;
  el.viewKb.hidden = isChat;
  el.navChat.setAttribute("aria-current", isChat ? "page" : "false");
  el.navKb.setAttribute("aria-current", !isChat ? "page" : "false");
  el.ragToggle.hidden = !isChat;
  if (!isChat) {
    loadCustomSources();
    if (el.kbList.children.length === 0) loadBaseArticles("");
  }
}

function applyTranslations() {
  document.documentElement.lang = state.lang;
  el.langViBtn.setAttribute("aria-pressed", String(state.lang === "vi"));
  el.langEnBtn.setAttribute("aria-pressed", String(state.lang === "en"));

  for (const node of document.querySelectorAll("[data-i18n]")) {
    const key = node.dataset.i18n;
    if (key === "setupText") renderSetupBannerText();
    else node.textContent = t(key);
  }
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
  for (const node of document.querySelectorAll("[data-i18n-aria-label]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
  }

  if (el.demoNo01Btn) el.demoNo01Btn.dataset.question = t("demoNo01Question");
  el.followupSc02.dataset.question = t("followupQuestion");
  const diagBtn = document.querySelector(".diagnosis-demo");
  if (diagBtn) diagBtn.dataset.question = t("diagnosisExample");

  renderHistory();
  renderAssistant(state.assistant, state.assistantIsCustom);
  updateAssistantMetaLine();
  updateKbStoreBadge();
  updateStatusPillLabel();
  setSelectedFile(state.selectedFile);
  updateCatalogCountLine();
  renderCatalogPagination();
  renderMessages();

  if (state.selectedTurnIndex !== null && state.messages[state.selectedTurnIndex]?.meta) {
    renderDrawerTurn(state.messages[state.selectedTurnIndex].meta);
  }
  if (state.view === "kb") loadCustomSources();
}

function setLanguage(lang, { persist = true } = {}) {
  if (lang !== "vi" && lang !== "en") return;
  state.lang = lang;
  if (persist) {
    try {
      localStorage.setItem(LANG_STORAGE_KEY, lang);
    } catch (_) {}
  }
  applyTranslations();
}

setChatViewHandler(() => switchView("chat"));
initDialogBackdropFallback();

window.addEventListener("storage", (event) => {
  if (event.key === "color-scheme") applyStoredScheme(event.newValue);
  else if (event.key === LANG_STORAGE_KEY && (event.newValue === "en" || event.newValue === "vi")) {
    setLanguage(event.newValue, { persist: false });
  }
});

el.themeToggle.addEventListener("click", toggleTheme);
el.langViBtn.addEventListener("click", () => setLanguage("vi"));
el.langEnBtn.addEventListener("click", () => setLanguage("en"));

el.navChat.addEventListener("click", () => switchView("chat"));
el.navKb.addEventListener("click", () => switchView("kb"));
el.kbBackChatBtn.addEventListener("click", () => switchView("chat"));
el.gotoUploadBtn.addEventListener("click", () => switchView("kb"));

el.ragToggle.addEventListener("click", () => {
  state.drawerOpen = !state.drawerOpen;
  syncDrawer();
});
el.ragCloseBtn.addEventListener("click", () => {
  state.drawerOpen = false;
  syncDrawer();
});

el.accessBtn.addEventListener("click", () => {
  if (getAccessToken()) {
    setAccessToken("");
    window.location.reload();
  } else {
    el.accessDialog.showModal();
  }
});
el.accessClose.addEventListener("click", () => el.accessDialog.close());
el.accessDialog.addEventListener("close", () => {
  el.accessForm.reset();
  el.accessFeedback.hidden = true;
});
el.accessForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const token = el.accessToken.value.trim();
  const submit = el.accessForm.querySelector("button");
  submit.disabled = true;
  try {
    const res = await apiFetch("/api/status", { headers: { Authorization: "Bearer " + token } });
    if (!res.ok) throw new Error(t("accessError"));
    const status = await res.json();
    if (!el.accessDialog.open) return;
    setAccessToken(token);
    renderStatus(status);
    el.accessDialog.close();
    await enterWorkspace();
    if (state.view === "kb") await loadCustomSources();
  } catch (_) {
    showFeedback(el.accessFeedback, t("accessError"), true);
  } finally {
    submit.disabled = false;
  }
});

el.historyMore.addEventListener("click", () => {
  if (!state.loading && !state.historyBusy) loadHistory(true);
});
el.newChatBtn.addEventListener("click", () => {
  switchView("chat");
  resetConversation();
});

async function applyAssistantUpdate(payload) {
  try {
    await saveAssistant(payload);
    el.assistantDialog.close();
    renderMessages();
  } catch (err) {
    alert(t("saveErrPrefix") + err.message);
  }
}

el.editAssistantBtn.addEventListener("click", openAssistantDialog);
el.assistantDialogClose.addEventListener("click", () => el.assistantDialog.close());
el.assistantForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await applyAssistantUpdate({
    name: el.asstName.value,
    tagline: el.asstTagline.value,
    description: el.asstDescription.value,
    greeting: el.asstGreeting.value,
  });
});
el.asstResetBtn.addEventListener("click", () => applyAssistantUpdate({ reset: true }));

el.modelSelect.addEventListener("change", () => {
  state.selectedModel = el.modelSelect.value;
  updateStatusPillLabel();
});
el.modeSelect.addEventListener("change", () => {
  state.selectedMode = el.modeSelect.value;
});

for (const btn of document.querySelectorAll(".demo-card")) {
  btn.addEventListener("click", () => sendQuestion(btn.dataset.question || ""));
}
el.followupSc02.addEventListener("click", () => {
  el.followupStrip.hidden = true;
  sendQuestion(el.followupSc02.dataset.question || "");
});

el.chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    if (event.isComposing || event.keyCode === 229) return;
    el.chatForm.requestSubmit();
  }
});
el.chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuestion(el.chatInput.value);
});

el.uploadTabUrl.addEventListener("click", () => switchUploadTab("url"));
el.uploadTabFile.addEventListener("click", () => switchUploadTab("file"));
el.uploadTabText.addEventListener("click", () => switchUploadTab("text"));
el.urlIngestForm.addEventListener("submit", submitUrlIngest);
el.fileIngestForm.addEventListener("submit", submitFileIngest);
el.textIngestForm.addEventListener("submit", submitTextIngest);

el.ingestFileInput.addEventListener("change", () => setSelectedFile(el.ingestFileInput.files?.[0] || null));
el.fileDropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  el.fileDropzone.classList.add("dragover");
});
el.fileDropzone.addEventListener("dragleave", () => el.fileDropzone.classList.remove("dragover"));
el.fileDropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  el.fileDropzone.classList.remove("dragover");
  const f = event.dataTransfer?.files?.[0];
  if (f) setSelectedFile(f);
});

el.kbSearch.addEventListener("input", () => {
  clearTimeout(state.kbTimer);
  state.kbTimer = setTimeout(() => loadBaseArticles(el.kbSearch.value.trim(), 1), 200);
});
el.kbPrev.addEventListener("click", () => {
  if (state.catalogPage > 1) loadBaseArticles(state.lastCatalogQuery, state.catalogPage - 1);
});
el.kbNext.addEventListener("click", () => {
  const totalPages = state.lastCatalogMeta ? state.lastCatalogMeta.totalPages : 1;
  if (state.catalogPage < totalPages) loadBaseArticles(state.lastCatalogQuery, state.catalogPage + 1);
});

el.dialogClose.addEventListener("click", () => el.articleDialog.close());

syncDrawer();
applyTranslations();
if (window.matchMedia("(max-width: 1040px)").matches) el.historyPanel.open = false;
setHistoryBusy(true);
fetchStatus().then(enterWorkspace);
