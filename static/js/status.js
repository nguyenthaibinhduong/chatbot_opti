// Cập nhật trạng thái máy chủ, quyền truy cập (guest/reader/admin), chọn model và hồ sơ trợ lý.
import { activeAssistant, apiFetch, el, state, t } from "./state.js";

export function renderSetupBannerText() {
  const span = el.setupBanner.querySelector("span");
  if (!span) return;
  const code = document.createElement("code");
  code.textContent = ".env";
  span.replaceChildren(
    document.createTextNode(t("setupHintPrefix")),
    code,
    document.createTextNode(t("setupHintSuffix"))
  );
}

export function updateAssistantMetaLine() {
  const base = state.status ? state.status.local_articles || state.status.catalog_count || 0 : 399;
  const custom = state.status ? state.status.custom_count || 0 : 0;
  el.assistantMetaLine.textContent = t("statSummary", { base, custom });
}

export function updateKbStoreBadge() {
  el.kbStoreBadge.textContent = state.status?.has_store ? t("kbBadgeStore") : t("kbBadgeBm25");
}

export function renderAssistant(asst, isCustom = state.assistantIsCustom) {
  if (asst) state.assistant = asst;
  state.assistantIsCustom = Boolean(isCustom);
  const display = activeAssistant();
  el.headerName.textContent = display.name;
  el.profileName.textContent = display.name;
  el.profileTagline.textContent = display.tagline;
  el.profileDescription.textContent = display.description;
  el.welcomeGreeting.textContent = display.greeting;
  document.title = display.name;
}

export function updateStatusPillLabel() {
  if (!state.status) {
    el.statusLabel.textContent = t("statusLoading");
    return;
  }
  if (state.status.chat_locked && state.status.role === "guest") {
    el.statusPill.dataset.state = "unconfigured";
    el.statusLabel.textContent = t("locked");
    return;
  }
  const activeModel = state.selectedModel || state.status.model;
  if (!state.status.has_api_key) {
    el.statusPill.dataset.state = "unconfigured";
    el.statusLabel.textContent = t("statusMissingKey");
  } else if (state.status.active_mode === "file_search_store") {
    el.statusPill.dataset.state = "live";
    el.statusLabel.textContent = t("statusReadyStore");
  } else if (state.status.active_mode === "local_bm25_gemini") {
    el.statusPill.dataset.state = "bm25";
    el.statusLabel.textContent = t("statusReady", { model: activeModel });
  } else {
    el.statusPill.dataset.state = "unconfigured";
    el.statusLabel.textContent = t("statusEmptyDocs");
  }
}

export function renderStatus(status) {
  state.status = status;
  el.accessBtn.dataset.i18n = status.role === "guest" ? "signIn" : "signOut";
  el.accessBtn.textContent = t(el.accessBtn.dataset.i18n);
  for (const node of document.querySelectorAll("[data-admin]")) {
    node.hidden = status.role !== "admin";
  }
  el.setupBanner.hidden = status.has_api_key;
  if (status.assistant) {
    renderAssistant(status.assistant, Boolean(status.assistant_is_custom));
  }

  const baseCount = status.local_articles || status.catalog_count || 0;
  const customCount = status.custom_count || 0;
  el.navKbCount.textContent = customCount > 0 ? `${baseCount}+${customCount}` : String(baseCount);
  el.kbCountPill.textContent = String(status.catalog_count || baseCount);
  updateAssistantMetaLine();

  const hasStore = Boolean(status.has_store);
  el.urlSyncWrap.hidden = !hasStore;
  el.fileSyncWrap.hidden = !hasStore;
  el.textSyncWrap.hidden = !hasStore;
  updateKbStoreBadge();

  const models = status.available_models || [status.model];
  if (!state.selectedModel || !models.includes(state.selectedModel)) {
    state.selectedModel = status.model;
  }
  el.modelSelect.replaceChildren(
    ...models.map((m) => {
      const opt = document.createElement("option");
      opt.value = opt.textContent = m;
      return opt;
    })
  );
  el.modelSelect.value = state.selectedModel;

  const modes = status.available_modes || [];
  if (modes.length > 1) {
    el.modeField.hidden = false;
    if (!modes.includes(state.selectedMode)) state.selectedMode = "auto";
    el.modeSelect.value = state.selectedMode;
  } else {
    el.modeField.hidden = true;
    state.selectedMode = "auto";
  }

  updateStatusPillLabel();
}

export async function fetchStatus() {
  try {
    const res = await apiFetch("/api/status");
    if (!res.ok) return;
    renderStatus(await res.json());
  } catch (_) {
    el.statusPill.dataset.state = "unconfigured";
    el.statusLabel.textContent = t("statusOffline");
  }
}

export function openAssistantDialog() {
  const a = activeAssistant();
  el.asstName.value = a.name || "";
  el.asstTagline.value = a.tagline || "";
  el.asstDescription.value = a.description || "";
  el.asstGreeting.value = a.greeting || "";
  el.assistantDialog.showModal();
}

export async function saveAssistant(payload) {
  const res = await apiFetch("/api/assistant", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const updated = await res.json();
  renderAssistant(updated, Boolean(updated.is_custom));
  return updated;
}
