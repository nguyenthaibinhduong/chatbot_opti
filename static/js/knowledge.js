// Quản lý Kho kiến thức: tìm kiếm/phân trang 399 bài OptiSigns, danh sách nguồn tự nạp và nạp URL/tệp/văn bản.
import { actionButton, makeEl, showFeedback } from "./dom.js";
import { CATALOG_PAGE_SIZE } from "./i18n.js";
import { buildArticleCard, openArticleDialog } from "./inspector.js";
import { apiFetch, apiJson, el, state, t } from "./state.js";
import { fetchStatus } from "./status.js";

export function switchUploadTab(tab) {
  state.uploadTab = tab;
  const tabs = [
    ["url", el.uploadTabUrl, el.uploadPanelUrl],
    ["file", el.uploadTabFile, el.uploadPanelFile],
    ["text", el.uploadTabText, el.uploadPanelText],
  ];
  for (const [key, tabEl, panelEl] of tabs) {
    const active = key === tab;
    tabEl.setAttribute("aria-selected", String(active));
    panelEl.hidden = !active;
  }
}

export function setSelectedFile(file) {
  state.selectedFile = file;
  el.dropzoneLabel.textContent = file
    ? t("dropzoneSelected", { name: file.name, kb: Math.round(file.size / 1024) })
    : t("dropzoneTitle");
}

export function updateCatalogCountLine() {
  if (!state.lastCatalogMeta) return;
  const { total, shown, offset = 0, query } = state.lastCatalogMeta;
  if (total === 0 || shown === 0) {
    el.kbCount.textContent = t("catalogEmpty");
    return;
  }
  const vars = { total, start: offset + 1, end: offset + shown };
  el.kbCount.textContent = query ? t("catalogFound", vars) : t("catalogTotal", vars);
}

function buildPageList(current, total) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = new Set([1, total, current - 1, current, current + 1]);
  if (current <= 3) [2, 3, 4].forEach((p) => pages.add(p));
  if (current >= total - 2) [total - 1, total - 2, total - 3].forEach((p) => pages.add(p));
  const sorted = [...pages].filter((p) => p >= 1 && p <= total).sort((a, b) => a - b);
  const result = [];
  for (let i = 0; i < sorted.length; i += 1) {
    if (i > 0 && sorted[i] - sorted[i - 1] > 1) result.push("ellipsis");
    result.push(sorted[i]);
  }
  return result;
}

export function renderCatalogPagination() {
  const meta = state.lastCatalogMeta;
  if (!meta || meta.totalPages <= 1) {
    el.kbPagination.hidden = true;
    el.kbPageNumbers.replaceChildren();
    return;
  }
  const { page, totalPages, query } = meta;
  el.kbPagination.hidden = false;
  el.kbPrev.disabled = page <= 1;
  el.kbNext.disabled = page >= totalPages;
  el.kbPrev.setAttribute("aria-label", t("prevPageAria"));
  el.kbNext.setAttribute("aria-label", t("nextPageAria"));

  const frag = document.createDocumentFragment();
  for (const entry of buildPageList(page, totalPages)) {
    if (entry === "ellipsis") {
      const span = makeEl("span", "kb-page-ellipsis", "…");
      span.setAttribute("aria-hidden", "true");
      frag.appendChild(span);
      continue;
    }
    const isActive = entry === page;
    const btn = makeEl("button", "kb-page-num" + (isActive ? " active" : ""), String(entry));
    btn.type = "button";
    btn.setAttribute("aria-label", t("pageLabel", { page: entry }));
    if (isActive) {
      btn.setAttribute("aria-current", "page");
    } else {
      btn.addEventListener("click", () => loadBaseArticles(query, entry));
    }
    frag.appendChild(btn);
  }
  el.kbPageNumbers.replaceChildren(frag);
}

// Tăng bộ đếm catalogSeq để bỏ qua phản hồi cũ khi người dùng gõ tìm kiếm hoặc chuyển trang liên tục.
export async function loadBaseArticles(query, page = 1) {
  const safePage = Math.max(1, Number.isInteger(page) ? page : 1);
  const offset = (safePage - 1) * CATALOG_PAGE_SIZE;
  const seq = ++state.catalogSeq;
  state.lastCatalogQuery = query;
  state.catalogPage = safePage;
  el.kbCount.textContent = t("searchingText");
  try {
    const res = await apiFetch(
      `/api/articles?q=${encodeURIComponent(query)}&limit=${CATALOG_PAGE_SIZE}&offset=${offset}`
    );
    if (!res.ok) throw new Error("Failed to load articles");
    const data = await res.json();
    if (seq !== state.catalogSeq) return;
    const totalPages = Math.max(1, Math.ceil(data.total / CATALOG_PAGE_SIZE));
    if (data.total > 0 && safePage > totalPages) {
      loadBaseArticles(query, totalPages);
      return;
    }
    state.lastCatalogMeta = {
      total: data.total,
      shown: data.items.length,
      offset,
      page: safePage,
      totalPages,
      query,
    };
    updateCatalogCountLine();
    renderCatalogPagination();
    el.kbList.replaceChildren(...data.items.map((item) => buildArticleCard(item, false)));
    el.kbList.scrollTop = 0;
  } catch (_) {
    if (seq !== state.catalogSeq) return;
    state.lastCatalogMeta = null;
    el.kbPagination.hidden = true;
    el.kbCount.textContent = t("catalogErr");
  }
}

const refreshKnowledge = () => Promise.all([loadCustomSources(), fetchStatus()]);

async function runWithButton(button, feedback, busyKey, idleKey, errKey, action) {
  button.disabled = true;
  button.textContent = t(busyKey);
  try {
    await action();
  } catch (err) {
    showFeedback(feedback, err.message || t(errKey), true);
  } finally {
    button.disabled = false;
    button.textContent = t(idleKey);
  }
}

function buildCustomSourceCard(item, hasStore) {
  const card = makeEl("div", "source-item");
  const top = makeEl("div", "source-top");
  const meta = makeEl(
    "span",
    "source-id",
    `${(item.source_type || "custom").toUpperCase()} · ${t("partsSuffix", { n: item.prepared_chunks || 1 })}`
  );
  const badge = makeEl(
    "span",
    `mini-pill ${item.synced_to_store ? "pass" : ""}`,
    item.synced_to_store ? t("badgeSynced") : t("badgeLocal")
  );
  top.append(meta, badge);
  card.append(top, makeEl("div", "source-title", item.title));
  if (item.url) card.appendChild(makeEl("div", "source-url-sub", item.url));

  const actions = makeEl("div", "source-actions");
  actions.appendChild(actionButton(t("previewBtn"), "text-action", () => openArticleDialog(item.id)));

  if (hasStore && !item.synced_to_store) {
    const syncBtn = actionButton(t("syncNowBtn"), "text-action", async () => {
      syncBtn.disabled = true;
      syncBtn.textContent = t("syncingBtn");
      try {
        await apiJson(`/api/knowledge/custom/${encodeURIComponent(item.id)}/sync`, { method: "POST" });
        await refreshKnowledge();
      } catch (err) {
        syncBtn.textContent = t("syncErrBtn");
        alert(err.message);
      }
    });
    actions.appendChild(syncBtn);
  }

  const delBtn = actionButton(t("deleteBtn"), "btn btn-danger-ghost", async () => {
    if (!confirm(t("confirmDelete", { title: item.title }))) return;
    delBtn.disabled = true;
    try {
      await apiJson(`/api/knowledge/custom/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      await refreshKnowledge();
    } catch (err) {
      delBtn.disabled = false;
      alert(err.message);
    }
  });
  actions.appendChild(delBtn);
  card.appendChild(actions);
  return card;
}

export async function loadCustomSources() {
  if (state.status?.role !== "admin") return;
  try {
    const data = await apiJson("/api/knowledge/custom");
    const items = data.items || [];
    const hasStore = Boolean(data.has_store);
    el.customCountPill.textContent = String(items.length);
    if (items.length === 0) {
      el.customSourcesList.replaceChildren(makeEl("p", "kb-meta-row", t("customEmpty")));
      return;
    }
    el.customSourcesList.replaceChildren(...items.map((item) => buildCustomSourceCard(item, hasStore)));
  } catch (_) {
    el.customSourcesList.replaceChildren();
  }
}

export async function submitUrlIngest(event) {
  event.preventDefault();
  const urls = el.ingestUrlsInput.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  if (!urls.length) return;
  await runWithButton(el.urlIngestBtn, el.urlFeedback, "urlSubmittingBtn", "urlSubmitBtn", "urlFetchErr", async () => {
    const data = await apiJson("/api/knowledge/urls", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls, sync_to_store: el.urlSyncStore.checked }),
    });
    const failed = (data.results || []).filter((r) => !r.ok || r.item?.sync_warning);
    if (failed.length === 0) {
      showFeedback(el.urlFeedback, t("urlAddedAll", { count: data.added_count }));
      el.ingestUrlsInput.value = "";
    } else {
      const errMsg = failed.map((f) => `${f.url}: ${f.error || t("syncWarning")}`).join("; ");
      showFeedback(el.urlFeedback, t("urlAddedPartial", { ok: data.added_count, total: urls.length, err: errMsg }), true);
    }
    await refreshKnowledge();
  });
}

// Dùng chung luồng nạp tệp và văn bản vì cả hai cùng gửi về POST /api/knowledge/text.
async function ingestTextSource({ button, feedback, busyKey, idleKey, successKey, errKey, buildPayload, onSuccess }) {
  await runWithButton(button, feedback, busyKey, idleKey, errKey, async () => {
    const data = await apiJson("/api/knowledge/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(await buildPayload()),
    });
    if (data.item.sync_warning) {
      showFeedback(feedback, t("syncWarning"), true);
    } else {
      showFeedback(feedback, t(successKey, { title: data.item.title, chunks: data.item.prepared_chunks }));
    }
    onSuccess();
    await refreshKnowledge();
  });
}

export async function submitFileIngest(event) {
  event.preventDefault();
  if (!state.selectedFile) {
    showFeedback(el.fileFeedback, t("fileMissingErr"), true);
    return;
  }
  await ingestTextSource({
    button: el.fileIngestBtn,
    feedback: el.fileFeedback,
    busyKey: "fileSubmittingBtn",
    idleKey: "fileSubmitBtn",
    successKey: "fileSuccess",
    errKey: "fileErr",
    buildPayload: async () => {
      if (state.selectedFile.size > 480000) throw new Error(t("tooLong"));
      const content = await state.selectedFile.text();
      if (Array.from(content).length > 120000) throw new Error(t("tooLong"));
      return {
        title: state.selectedFile.name,
        content,
        url: el.fileSourceUrl.value.trim(),
        source_type: "file",
        sync_to_store: el.fileSyncStore.checked,
      };
    },
    onSuccess: () => {
      setSelectedFile(null);
      el.ingestFileInput.value = "";
      el.fileSourceUrl.value = "";
    },
  });
}

export async function submitTextIngest(event) {
  event.preventDefault();
  await ingestTextSource({
    button: el.textIngestBtn,
    feedback: el.textFeedback,
    busyKey: "textSubmittingBtn",
    idleKey: "textSubmitBtn",
    successKey: "textSuccess",
    errKey: "textErr",
    buildPayload: () => ({
      title: el.textTitleInput.value.trim(),
      url: el.textUrlInput.value.trim(),
      content: el.textContentInput.value.trim(),
      source_type: "text",
      sync_to_store: el.textSyncStore.checked,
    }),
    onSuccess: () => {
      el.textTitleInput.value = "";
      el.textUrlInput.value = "";
      el.textContentInput.value = "";
    },
  });
}
