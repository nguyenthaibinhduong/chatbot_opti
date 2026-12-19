// Ngăn kiểm tra RAG (guardrails, độ trễ, tokens, top-5 nguồn) và hộp thoại xem trước bài viết.
import { actionButton, externalLink, makeEl, safeLink } from "./dom.js";
import { apiFetch, el, state, t } from "./state.js";

export function syncDrawer() {
  el.ragDrawer.hidden = !state.drawerOpen;
  el.viewChat.classList.toggle("drawer-open", state.drawerOpen);
  el.ragToggle.setAttribute("aria-expanded", String(state.drawerOpen));
}

export async function openArticleDialog(articleId) {
  el.dialogAid.textContent = `#${articleId}`;
  el.dialogTitle.textContent = t("articleLoading");
  el.dialogContent.textContent = "";
  el.dialogUrl.hidden = true;
  el.articleDialog.showModal();

  try {
    const res = await apiFetch(`/api/articles/${encodeURIComponent(articleId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    el.dialogAid.textContent = `#${data.article_id} · ${t("partsSuffix", { n: data.prepared_chunks || 0 })}`;
    el.dialogTitle.textContent = data.title || t("articleDefaultTitle");
    if (safeLink(data.url)) {
      el.dialogUrl.href = data.url;
      el.dialogUrl.hidden = false;
    }
    el.dialogContent.textContent = data.content || t("articleMissingBody");
  } catch (err) {
    el.dialogTitle.textContent = t("articleLoadErr");
    el.dialogContent.textContent = String(err);
  }
}

export function buildArticleCard(doc, isCited = false) {
  const card = makeEl("div", "source-item");
  const top = makeEl("div", "source-top");
  top.appendChild(makeEl("span", "source-id", `#${doc.article_id}`));
  if (isCited) top.appendChild(makeEl("span", "mini-pill pass", t("citedBadge")));

  const actions = makeEl("div", "source-actions");
  actions.appendChild(
    actionButton(t("previewBtn"), "text-action", () => openArticleDialog(doc.article_id))
  );
  if (safeLink(doc.url)) {
    actions.appendChild(externalLink(doc.url, "text-action", t("openLinkBtn")));
  }

  card.append(top, makeEl("div", "source-title", doc.title), actions);
  return card;
}

export function renderDrawerTurn(meta) {
  if (!meta) {
    el.turnEmpty.hidden = false;
    el.turnDetails.hidden = true;
    return;
  }
  el.turnEmpty.hidden = true;
  el.turnDetails.hidden = false;

  const gr = meta.guardrails;
  el.guardrailBadge.textContent = gr.passed ? t("guardrailPass") : t("guardrailCheck");
  el.guardrailBadge.className = `guardrail-badge ${gr.passed ? "pass" : "check"}`;

  const issues = new Set(gr.issues || []);
  const checks = [
    { label: t("checkMaxBullets", { n: gr.bullet_count }), ok: !issues.has("too_many_steps") && !issues.has("empty") },
    { label: t("checkMaxUrls", { n: gr.citation_count }), ok: !issues.has("too_many_sources") && !issues.has("duplicate_source") },
    { label: t("checkValidUrls"), ok: !issues.has("url_outside_source_line") && !issues.has("unknown_url") },
    { label: t("checkInTop5"), ok: !issues.has("citation_not_retrieved") },
  ];
  el.guardrailChecks.replaceChildren(
    ...checks.map((item) => {
      const li = makeEl("li", "check-item");
      li.append(
        makeEl("span", "", item.label),
        makeEl("span", `check-state ${item.ok ? "ok" : "fail"}`, item.ok ? t("checkOk") : t("checkFail"))
      );
      return li;
    })
  );

  el.metricLatency.textContent = `${meta.latency_ms} ms`;
  el.metricTokens.textContent = meta.tokens != null ? String(meta.tokens) : "—";
  el.metricModel.textContent =
    meta.mode === "diagnosis"
      ? t("diagnosisLabel")
      : `${meta.model} · ${meta.mode === "file_search_store" ? "Store" : "BM25"}`;

  const docs = meta.retrieved_docs || [];
  el.retrievedCount.textContent = String(docs.length);
  if (docs.length === 0) {
    el.retrievedList.replaceChildren(makeEl("p", "kb-meta-row", t("noRetrievedDocs")));
    return;
  }
  el.retrievedList.replaceChildren(...docs.map((doc) => buildArticleCard(doc, doc.cited)));
}
