"use strict";

(() => {
  const LANG_STORAGE_KEY = "opticare-lang";

  const DEFAULT_ASSISTANT_I18N = {
    vi: {
      name: "Trợ lý OptiCare AI",
      tagline: "OptiSigns Support",
      description: "Hướng dẫn nhanh OptiSigns & tài liệu nội bộ kèm nguồn trích dẫn.",
      greeting: "Xin chào! Bạn cần hỗ trợ tính năng hay tài liệu nào?",
    },
    en: {
      name: "OptiCare AI",
      tagline: "OptiSigns Support",
      description: "Quick answers for OptiSigns guides and uploaded docs with citations.",
      greeting: "Hi! How can I help you with OptiSigns or your docs today?",
    },
  };

  const I18N = {
    vi: {
      navAriaLabel: "Điều hướng chính",
      navChat: "Trò chuyện",
      navKb: "Kho kiến thức",
      langSwitchAria: "Chọn ngôn ngữ",
      themeAriaLabel: "Đổi giao diện Sáng hoặc Tối",
      chatSectionAria: "Trò chuyện",
      sidebarAria: "Trợ lý",
      kbSectionAria: "Kho kiến thức",
      welcomeAria: "Gợi ý bắt đầu",
      messagesAria: "Hội thoại",
      ragDrawerAria: "Chi tiết RAG",
      uploadTablistAria: "Loại nguồn",
      statusLoading: "Đang tải...",
      statusOffline: "Mất kết nối",
      statusMissingKey: "Thiếu API key",
      statusEmptyDocs: "Chưa có tài liệu",
      statusReadyStore: "Sẵn sàng · Store",
      statusReady: "Sẵn sàng · {model}",
      ragToggle: "RAG",
      newChat: "Mới",
      editAssistant: "Chỉnh sửa",
      addSourceBtn: "+ Thêm nguồn",
      statSummary: "{base} chuẩn · {custom} tự nạp",
      setupTitle: "Thiếu GEMINI_API_KEY.",
      setupHintPrefix: "Thêm khóa vào ",
      setupHintSuffix: " rồi khởi động lại server.",
      demoYt01Tag: "YT01 · EN",
      demoYt01Title: "Thêm video YouTube",
      demoYt02Tag: "YT02 · VI",
      demoYt02Title: "Thêm YouTube Shorts",
      demoSc01Tag: "SC01 · Schedule",
      demoSc01Title: "Lịch phát 9 AM – 5 PM",
      demoNo01Tag: "NO01 · Scope",
      demoNo01Title: "Câu hỏi ngoài phạm vi",
      demoNo01Question: "Bạn có thể chỉ mình cách nấu cơm bằng nồi cơm điện không?",
      followupLabel: "Hỏi tiếp:",
      followupChip: "Nếu đặt Default Content = None thì thứ Bảy hiện gì?",
      followupQuestion: "Với lịch vừa nói, nếu đặt Default Content thành None thì thứ Bảy sẽ hiện gì?",
      chatInputLabel: "Câu hỏi",
      chatPlaceholder: "Nhập câu hỏi...",
      sendBtn: "Gửi",
      ragHeading: "Chi tiết RAG",
      closeBtn: "Đóng",
      modelLabel: "Model",
      sourceModeLabel: "Chế độ",
      ragEmpty: "Gửi câu hỏi để xem thông số truy xuất.",
      guardrailHeading: "Guardrail",
      guardrailPass: "PASS",
      guardrailCheck: "CHECK",
      checkMaxBullets: "Tối đa 5 ý ({n}/5)",
      checkMaxUrls: "Tối đa 3 URL ({n}/3)",
      checkValidUrls: "URL hợp lệ",
      checkInTop5: "Khớp Top-5",
      checkOk: "Đạt",
      checkFail: "Lỗi",
      latencyLabel: "Độ trễ",
      tokensLabel: "Tokens",
      modeTileLabel: "Chế độ",
      top5Heading: "Top-5 nguồn",
      noRetrievedDocs: "Không có tài liệu truy xuất.",
      msgSearching: "{name} đang tìm tài liệu...",
      msgPass: "Đạt chuẩn",
      msgCheck: "Kiểm tra",
      inspectRagBtn: "RAG →",
      timeoutErr: "Quá 35s chờ phản hồi. Vui lòng thử lại.",
      invalidServerResp: "Phản hồi máy chủ không hợp lệ.",
      apiCallErr: "Không thể gọi Gemini API.",
      kbTitle: "Kho kiến thức",
      kbBadgeStore: "File Search + BM25",
      kbBadgeBm25: "Local BM25",
      backChatBtn: "Quay lại Chat",
      uploadHeading: "Nạp kiến thức",
      tabUrl: "Link URL",
      tabFile: "Tệp",
      tabText: "Văn bản",
      urlsLabel: "URL công khai (mỗi dòng 1 link)",
      syncCheckbox: "Đồng bộ File Search Store",
      urlSubmitBtn: "Nạp link",
      urlSubmittingBtn: "Đang nạp...",
      urlAddedAll: "Đã nạp {count} link.",
      urlAddedPartial: "Nạp {ok}/{total}. Lỗi: {err}",
      urlFetchErr: "Không tải được URL.",
      dropzoneTitle: "Chọn hoặc kéo thả tệp (.md, .txt, .html)",
      dropzoneSelected: "{name} ({kb} KB)",
      fileMissingErr: "Chọn một tệp trước.",
      fileSubmitBtn: "Nạp tệp",
      fileSubmittingBtn: "Đang nạp...",
      fileSuccess: "Đã học: {title} ({chunks} phần)",
      fileErr: "Không nạp được tệp.",
      refUrlOptional: "Link nguồn (tùy chọn)",
      textTitleLabel: "Tiêu đề",
      textTitlePlaceholder: "Ví dụ: Chính sách bảo hành",
      textContentLabel: "Nội dung",
      textContentPlaceholder: "Nhập hoặc dán nội dung...",
      textSubmitBtn: "Lưu tài liệu",
      textSubmittingBtn: "Đang lưu...",
      textSuccess: "Đã lưu: {title} ({chunks} phần)",
      textErr: "Không lưu được.",
      customHeading: "Nguồn tự nạp",
      customEmpty: "Chưa có nguồn tự nạp.",
      partsSuffix: "{n} phần",
      badgeSynced: "Đã đồng bộ",
      badgeLocal: "Đã học",
      previewBtn: "Xem",
      openLinkBtn: "Mở link ↗",
      syncNowBtn: "Đồng bộ",
      syncingBtn: "Đang đồng bộ...",
      syncErrBtn: "Lỗi đồng bộ",
      deleteBtn: "Xóa",
      citedBadge: "Đã trích dẫn",
      catalogHeading: "Tài liệu OptiSigns",
      searchLabel: "Tìm tài liệu",
      searchPlaceholder: "Tìm tiêu đề hoặc ID...",
      loadingText: "Đang tải...",
      searchingText: "Đang tìm...",
      catalogErr: "Không tải được danh mục.",
      catalogFound: "Tìm thấy {total} bài (hiện {shown})",
      catalogTotal: "{total} bài chuẩn (hiện {shown})",
      assistantModalTitle: "Hồ sơ trợ lý",
      asstNameLabel: "Tên",
      asstTaglineLabel: "Nhãn ngắn",
      asstDescLabel: "Mô tả",
      asstGreetingLabel: "Lời chào",
      resetBtn: "Mặc định",
      saveBtn: "Lưu",
      saveErrPrefix: "Không lưu được: ",
      openSourceBtn: "Nguồn ↗",
      articleLoading: "Đang tải...",
      articleMissingBody: "(Không có nội dung cục bộ.)",
      articleLoadErr: "Không tải được bài viết",
      articleDefaultTitle: "Tài liệu",
    },
    en: {
      navAriaLabel: "Primary navigation",
      navChat: "Chat",
      navKb: "Knowledge",
      langSwitchAria: "Select language",
      themeAriaLabel: "Toggle Light or Dark mode",
      chatSectionAria: "Chat workspace",
      sidebarAria: "Assistant profile",
      kbSectionAria: "Knowledge base",
      welcomeAria: "Quick start",
      messagesAria: "Messages",
      ragDrawerAria: "RAG details",
      uploadTablistAria: "Upload source type",
      statusLoading: "Loading...",
      statusOffline: "Offline",
      statusMissingKey: "Missing API key",
      statusEmptyDocs: "No documents",
      statusReadyStore: "Ready · Store",
      statusReady: "Ready · {model}",
      ragToggle: "RAG",
      newChat: "New",
      editAssistant: "Edit",
      addSourceBtn: "+ Add source",
      statSummary: "{base} docs · {custom} custom",
      setupTitle: "Missing GEMINI_API_KEY.",
      setupHintPrefix: "Add key to ",
      setupHintSuffix: " and restart server.",
      demoYt01Tag: "YT01 · Video",
      demoYt01Title: "Add a YouTube video",
      demoYt02Tag: "YT02 · Cross-lang",
      demoYt02Title: "Add YouTube Shorts (VI)",
      demoSc01Tag: "SC01 · Schedule",
      demoSc01Title: "Weekday 9 AM – 5 PM schedule",
      demoNo01Tag: "NO01 · Scope",
      demoNo01Title: "Out-of-scope refusal",
      demoNo01Question: "Can you teach me how to cook rice with a rice cooker?",
      followupLabel: "Follow-up:",
      followupChip: "What shows on Saturday if Default Content is None?",
      followupQuestion: "In that schedule, if Default Content is set to None, what plays on Saturday?",
      chatInputLabel: "Question",
      chatPlaceholder: "Ask anything...",
      sendBtn: "Send",
      ragHeading: "RAG Details",
      closeBtn: "Close",
      modelLabel: "Model",
      sourceModeLabel: "Mode",
      ragEmpty: "Send a question to inspect RAG details.",
      guardrailHeading: "Guardrails",
      guardrailPass: "PASS",
      guardrailCheck: "CHECK",
      checkMaxBullets: "Max 5 points ({n}/5)",
      checkMaxUrls: "Max 3 URLs ({n}/3)",
      checkValidUrls: "Valid URLs",
      checkInTop5: "Cited in Top-5",
      checkOk: "Pass",
      checkFail: "Fail",
      latencyLabel: "Latency",
      tokensLabel: "Tokens",
      modeTileLabel: "Mode",
      top5Heading: "Top-5 Sources",
      noRetrievedDocs: "No documents retrieved.",
      msgSearching: "{name} is searching docs...",
      msgPass: "Verified",
      msgCheck: "Review",
      inspectRagBtn: "RAG →",
      timeoutErr: "Request timed out (35s). Please retry.",
      invalidServerResp: "Invalid server response.",
      apiCallErr: "Failed to call Gemini API.",
      kbTitle: "Knowledge Base",
      kbBadgeStore: "File Search + BM25",
      kbBadgeBm25: "Local BM25",
      backChatBtn: "Back to Chat",
      uploadHeading: "Add Knowledge",
      tabUrl: "URLs",
      tabFile: "File",
      tabText: "Text",
      urlsLabel: "Public URLs (one per line)",
      syncCheckbox: "Sync to File Search Store",
      urlSubmitBtn: "Learn URLs",
      urlSubmittingBtn: "Learning...",
      urlAddedAll: "Learned {count} URL(s).",
      urlAddedPartial: "Learned {ok}/{total}. Errors: {err}",
      urlFetchErr: "Failed to fetch URL.",
      dropzoneTitle: "Choose or drop file (.md, .txt, .html)",
      dropzoneSelected: "{name} ({kb} KB)",
      fileMissingErr: "Choose a file first.",
      fileSubmitBtn: "Upload file",
      fileSubmittingBtn: "Uploading...",
      fileSuccess: "Learned: {title} ({chunks} parts)",
      fileErr: "Failed to upload file.",
      refUrlOptional: "Source URL (optional)",
      textTitleLabel: "Title",
      textTitlePlaceholder: "e.g., Warranty Policy",
      textContentLabel: "Content",
      textContentPlaceholder: "Write or paste content...",
      textSubmitBtn: "Save document",
      textSubmittingBtn: "Saving...",
      textSuccess: "Saved: {title} ({chunks} parts)",
      textErr: "Failed to save document.",
      customHeading: "Custom Sources",
      customEmpty: "No custom sources yet.",
      partsSuffix: "{n} parts",
      badgeSynced: "Synced",
      badgeLocal: "Learned",
      previewBtn: "Preview",
      openLinkBtn: "Open URL ↗",
      syncNowBtn: "Sync",
      syncingBtn: "Syncing...",
      syncErrBtn: "Sync error",
      deleteBtn: "Delete",
      citedBadge: "Cited",
      catalogHeading: "OptiSigns Docs",
      searchLabel: "Search docs",
      searchPlaceholder: "Search title or ID...",
      loadingText: "Loading...",
      searchingText: "Searching...",
      catalogErr: "Failed to load catalog.",
      catalogFound: "Found {total} docs (showing {shown})",
      catalogTotal: "{total} standard docs (showing {shown})",
      assistantModalTitle: "Assistant Profile",
      asstNameLabel: "Name",
      asstTaglineLabel: "Tagline",
      asstDescLabel: "Description",
      asstGreetingLabel: "Greeting",
      resetBtn: "Reset",
      saveBtn: "Save",
      saveErrPrefix: "Save failed: ",
      openSourceBtn: "Source ↗",
      articleLoading: "Loading...",
      articleMissingBody: "(No local preview available.)",
      articleLoadErr: "Failed to load article",
      articleDefaultTitle: "Document",
    },
  };

  function initialLang() {
    try {
      const saved = localStorage.getItem(LANG_STORAGE_KEY);
      if (saved === "en" || saved === "vi") return saved;
    } catch (_) {}
    return "vi";
  }

  const state = {
    lang: initialLang(),
    view: "chat",
    uploadTab: "url",
    status: null,
    assistant: null,
    assistantIsCustom: false,
    selectedMode: "auto",
    selectedModel: null,
    drawerOpen: false,
    messages: [],
    history: [],
    selectedTurnIndex: null,
    loading: false,
    kbTimer: null,
    selectedFile: null,
    lastCatalogQuery: "",
    lastCatalogMeta: null,
  };

  const el = {
    headerName: document.getElementById("header-assistant-name"),
    navChat: document.getElementById("nav-chat"),
    navKb: document.getElementById("nav-kb"),
    navKbCount: document.getElementById("nav-kb-count"),
    statusPill: document.getElementById("status-pill"),
    statusLabel: document.getElementById("status-label"),
    langViBtn: document.getElementById("lang-vi"),
    langEnBtn: document.getElementById("lang-en"),
    ragToggle: document.getElementById("rag-toggle"),
    ragCloseBtn: document.getElementById("rag-close-btn"),
    ragDrawer: document.getElementById("rag-drawer"),
    newChatBtn: document.getElementById("new-chat-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    viewChat: document.getElementById("view-chat"),
    viewKb: document.getElementById("view-kb"),
    profileName: document.getElementById("profile-name"),
    profileTagline: document.getElementById("profile-tagline"),
    profileDescription: document.getElementById("profile-description"),
    assistantMetaLine: document.getElementById("assistant-meta-line"),
    editAssistantBtn: document.getElementById("edit-assistant-btn"),
    gotoUploadBtn: document.getElementById("goto-upload-btn"),
    setupBanner: document.getElementById("setup-banner"),
    welcomeState: document.getElementById("welcome-state"),
    welcomeGreeting: document.getElementById("welcome-greeting"),
    demoNo01Btn: document.querySelector('.demo-card[data-demo-key="no01"]'),
    messages: document.getElementById("messages"),
    followupStrip: document.getElementById("followup-strip"),
    followupSc02: document.getElementById("followup-sc02"),
    chatForm: document.getElementById("chat-form"),
    chatInput: document.getElementById("chat-input"),
    sendButton: document.getElementById("send-button"),
    modelSelect: document.getElementById("model-select"),
    modeSelect: document.getElementById("mode-select"),
    modeField: document.getElementById("mode-field"),
    turnEmpty: document.getElementById("turn-empty"),
    turnDetails: document.getElementById("turn-details"),
    guardrailBadge: document.getElementById("guardrail-badge"),
    guardrailChecks: document.getElementById("guardrail-checks"),
    metricLatency: document.getElementById("metric-latency"),
    metricTokens: document.getElementById("metric-tokens"),
    metricModel: document.getElementById("metric-model"),
    retrievedCount: document.getElementById("retrieved-count"),
    retrievedList: document.getElementById("retrieved-list"),
    kbStoreBadge: document.getElementById("kb-store-badge"),
    kbBackChatBtn: document.getElementById("kb-back-chat-btn"),
    uploadTabUrl: document.getElementById("upload-tab-url"),
    uploadTabFile: document.getElementById("upload-tab-file"),
    uploadTabText: document.getElementById("upload-tab-text"),
    uploadPanelUrl: document.getElementById("upload-panel-url"),
    uploadPanelFile: document.getElementById("upload-panel-file"),
    uploadPanelText: document.getElementById("upload-panel-text"),
    urlIngestForm: document.getElementById("url-ingest-form"),
    ingestUrlsInput: document.getElementById("ingest-urls-input"),
    urlSyncWrap: document.getElementById("url-sync-wrap"),
    urlSyncStore: document.getElementById("url-sync-store"),
    urlIngestBtn: document.getElementById("url-ingest-btn"),
    urlFeedback: document.getElementById("url-feedback"),
    fileIngestForm: document.getElementById("file-ingest-form"),
    fileDropzone: document.getElementById("file-dropzone"),
    dropzoneLabel: document.getElementById("dropzone-label"),
    ingestFileInput: document.getElementById("ingest-file-input"),
    fileSourceUrl: document.getElementById("file-source-url"),
    fileSyncWrap: document.getElementById("file-sync-wrap"),
    fileSyncStore: document.getElementById("file-sync-store"),
    fileIngestBtn: document.getElementById("file-ingest-btn"),
    fileFeedback: document.getElementById("file-feedback"),
    textIngestForm: document.getElementById("text-ingest-form"),
    textTitleInput: document.getElementById("text-title-input"),
    textUrlInput: document.getElementById("text-url-input"),
    textContentInput: document.getElementById("text-content-input"),
    textSyncWrap: document.getElementById("text-sync-wrap"),
    textSyncStore: document.getElementById("text-sync-store"),
    textIngestBtn: document.getElementById("text-ingest-btn"),
    textFeedback: document.getElementById("text-feedback"),
    customCountPill: document.getElementById("custom-count-pill"),
    customSourcesList: document.getElementById("custom-sources-list"),
    kbCountPill: document.getElementById("kb-count-pill"),
    kbSearch: document.getElementById("kb-search"),
    kbCount: document.getElementById("kb-count"),
    kbList: document.getElementById("kb-list"),
    assistantDialog: document.getElementById("assistant-dialog"),
    assistantDialogClose: document.getElementById("assistant-dialog-close"),
    assistantForm: document.getElementById("assistant-form"),
    asstName: document.getElementById("asst-name"),
    asstTagline: document.getElementById("asst-tagline"),
    asstDescription: document.getElementById("asst-description"),
    asstGreeting: document.getElementById("asst-greeting"),
    asstResetBtn: document.getElementById("asst-reset-btn"),
    articleDialog: document.getElementById("article-dialog"),
    dialogAid: document.getElementById("dialog-aid"),
    dialogTitle: document.getElementById("dialog-title"),
    dialogUrl: document.getElementById("dialog-url"),
    dialogContent: document.getElementById("dialog-content"),
    dialogClose: document.getElementById("dialog-close"),
  };

  function t(key, vars = {}) {
    const dict = I18N[state.lang] || I18N.vi;
    let str = dict[key] ?? I18N.vi[key] ?? key;
    for (const [k, v] of Object.entries(vars)) {
      str = str.replaceAll(`{${k}}`, String(v));
    }
    return str;
  }

  function activeAssistant() {
    if (state.assistantIsCustom && state.assistant) {
      return state.assistant;
    }
    return DEFAULT_ASSISTANT_I18N[state.lang] || state.assistant || DEFAULT_ASSISTANT_I18N.vi;
  }

  // --- Theme toggle (Modern Web Guidance two-state spec) ---
  function colorSchemeMeta() {
    return document.querySelector('meta[name="color-scheme"]');
  }

  function systemScheme() {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function renderedScheme() {
    const content = colorSchemeMeta()?.content;
    if (content === "light" || content === "dark") return content;
    return systemScheme();
  }

  function applyStoredScheme(value) {
    const meta = colorSchemeMeta();
    if (!meta) return;
    meta.content = value === "light" || value === "dark" ? value : "light dark";
  }

  function toggleTheme() {
    const target = renderedScheme() === "dark" ? "light" : "dark";
    const sys = systemScheme();
    try {
      if (target === sys) {
        localStorage.removeItem("color-scheme");
        applyStoredScheme(null);
      } else {
        localStorage.setItem("color-scheme", target);
        applyStoredScheme(target);
      }
    } catch (_) {
      applyStoredScheme(target === sys ? null : target);
    }
  }

  window.addEventListener("storage", (event) => {
    if (event.key === "color-scheme") {
      applyStoredScheme(event.newValue);
    } else if (event.key === LANG_STORAGE_KEY && (event.newValue === "en" || event.newValue === "vi")) {
      setLanguage(event.newValue, { persist: false });
    }
  });

  // Safari fallback for <dialog closedby="any">
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = outside(e, dialog);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && outside(e, dialog)) dialog.close();
      });
    }
  }

  // --- Localization ---
  function renderSetupBannerText() {
    const span = el.setupBanner.querySelector("span");
    if (!span) return;
    span.textContent = "";
    span.appendChild(document.createTextNode(t("setupHintPrefix")));
    const code = document.createElement("code");
    code.textContent = ".env";
    span.appendChild(code);
    span.appendChild(document.createTextNode(t("setupHintSuffix")));
  }

  function updateAssistantMetaLine() {
    const base = state.status ? state.status.local_articles || state.status.catalog_count || 0 : 399;
    const custom = state.status ? state.status.custom_count || 0 : 0;
    el.assistantMetaLine.textContent = t("statSummary", { base, custom });
  }

  function updateKbStoreBadge() {
    const hasStore = Boolean(state.status && state.status.has_store);
    el.kbStoreBadge.textContent = hasStore ? t("kbBadgeStore") : t("kbBadgeBm25");
  }

  function updateCatalogCountLine() {
    if (!state.lastCatalogMeta) return;
    const { total, shown, query } = state.lastCatalogMeta;
    el.kbCount.textContent = query
      ? t("catalogFound", { total, shown })
      : t("catalogTotal", { total, shown });
  }

  function renderAssistant(asst, isCustom = state.assistantIsCustom) {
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

  function applyTranslations() {
    document.documentElement.lang = state.lang;
    el.langViBtn.setAttribute("aria-pressed", String(state.lang === "vi"));
    el.langEnBtn.setAttribute("aria-pressed", String(state.lang === "en"));

    for (const node of document.querySelectorAll("[data-i18n]")) {
      const key = node.dataset.i18n;
      if (key === "setupText") {
        renderSetupBannerText();
      } else {
        node.textContent = t(key);
      }
    }
    for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
      node.placeholder = t(node.dataset.i18nPlaceholder);
    }
    for (const node of document.querySelectorAll("[data-i18n-aria-label]")) {
      node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
    }

    if (el.demoNo01Btn) {
      el.demoNo01Btn.dataset.question = t("demoNo01Question");
    }
    el.followupSc02.dataset.question = t("followupQuestion");

    renderAssistant(state.assistant, state.assistantIsCustom);
    updateAssistantMetaLine();
    updateKbStoreBadge();
    updateStatusPillLabel();
    setSelectedFile(state.selectedFile);
    updateCatalogCountLine();
    renderMessages();

    if (state.selectedTurnIndex !== null && state.messages[state.selectedTurnIndex]?.meta) {
      renderDrawerTurn(state.messages[state.selectedTurnIndex].meta);
    }
    if (state.view === "kb") {
      loadCustomSources();
    }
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

  // --- Navigation & Drawers ---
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
      if (el.kbList.children.length === 0) {
        loadBaseArticles("");
      }
    }
  }

  function syncDrawer() {
    el.ragDrawer.hidden = !state.drawerOpen;
    el.viewChat.classList.toggle("drawer-open", state.drawerOpen);
    el.ragToggle.setAttribute("aria-expanded", String(state.drawerOpen));
  }

  function switchUploadTab(tab) {
    state.uploadTab = tab;
    const map = [
      ["url", el.uploadTabUrl, el.uploadPanelUrl],
      ["file", el.uploadTabFile, el.uploadPanelFile],
      ["text", el.uploadTabText, el.uploadPanelText],
    ];
    for (const [key, tabEl, panelEl] of map) {
      const active = key === tab;
      tabEl.setAttribute("aria-selected", String(active));
      panelEl.hidden = !active;
    }
  }

  // --- Assistant Dialog ---
  function openAssistantDialog() {
    const a = activeAssistant();
    el.asstName.value = a.name || "";
    el.asstTagline.value = a.tagline || "";
    el.asstDescription.value = a.description || "";
    el.asstGreeting.value = a.greeting || "";
    el.assistantDialog.showModal();
  }

  async function saveAssistant(payload) {
    const res = await fetch("/api/assistant", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const updated = await res.json();
    renderAssistant(updated, Boolean(updated.is_custom));
    return updated;
  }

  // --- Status Rendering ---
  function updateStatusPillLabel() {
    if (!state.status) {
      el.statusLabel.textContent = t("statusLoading");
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

  function renderStatus(status) {
    state.status = status;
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
    el.modelSelect.innerHTML = "";
    for (const m of models) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      el.modelSelect.appendChild(opt);
    }
    el.modelSelect.value = state.selectedModel;

    const modes = status.available_modes || [];
    if (modes.length > 1) {
      el.modeField.hidden = false;
      if (state.selectedMode === "auto" || !modes.includes(state.selectedMode)) {
        state.selectedMode = status.active_mode;
      }
      el.modeSelect.value = state.selectedMode;
    } else {
      el.modeField.hidden = true;
      state.selectedMode = "auto";
    }

    updateStatusPillLabel();
  }

  async function fetchStatus() {
    try {
      const res = await fetch("/api/status");
      if (!res.ok) return;
      renderStatus(await res.json());
    } catch (_) {
      el.statusPill.dataset.state = "unconfigured";
      el.statusLabel.textContent = t("statusOffline");
    }
  }

  // --- Safe DOM Formatting for Chat ---
  function appendInlineSegments(parent, text) {
    const pattern = /(`[^`]+`|\*\*[^*]+\*\*)/g;
    let lastIndex = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("`")) {
        const code = document.createElement("code");
        code.textContent = token.slice(1, -1);
        parent.appendChild(code);
      } else {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      }
      lastIndex = pattern.lastIndex;
    }
    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  function renderAnswerContent(text) {
    const container = document.createElement("div");
    container.className = "msg-body";

    const lines = text.split(/\r?\n/);
    let listEl = null;
    let listTag = null;

    const flushList = () => {
      if (listEl) {
        container.appendChild(listEl);
        listEl = null;
        listTag = null;
      }
    };

    for (const rawLine of lines) {
      const trimmed = rawLine.trim();
      if (!trimmed) {
        flushList();
        continue;
      }
      if (trimmed.startsWith("Article URL:")) continue;

      const bulletMatch = trimmed.match(/^[-*+•]\s+(.*)$/);
      const numMatch = trimmed.match(/^[0-9]+[.)]\s+(.*)$/);
      if (bulletMatch || numMatch) {
        const wantTag = numMatch ? "ol" : "ul";
        if (!listEl || listTag !== wantTag) {
          flushList();
          listEl = document.createElement(wantTag);
          listTag = wantTag;
        }
        const li = document.createElement("li");
        appendInlineSegments(li, (bulletMatch || numMatch)[1]);
        listEl.appendChild(li);
        continue;
      }

      flushList();
      const p = document.createElement("p");
      appendInlineSegments(p, trimmed);
      container.appendChild(p);
    }
    flushList();

    if (container.children.length === 0) {
      const p = document.createElement("p");
      p.textContent = text;
      container.appendChild(p);
    }
    return container;
  }

  function renderMessages() {
    const hasMessages = state.messages.length > 0;
    el.welcomeState.hidden = hasMessages;
    el.messages.innerHTML = "";
    const botLabel = activeAssistant().name;

    state.messages.forEach((msg, index) => {
      const row = document.createElement("article");
      row.className = `msg-row ${msg.role}`;
      if (msg.error) row.classList.add("error");
      if (index === state.selectedTurnIndex) row.classList.add("selected");

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";

      if (msg.pending) {
        const head = document.createElement("div");
        head.className = "msg-head";
        const author = document.createElement("span");
        author.className = "msg-author";
        author.textContent = t("msgSearching", { name: botLabel });
        head.appendChild(author);
        bubble.appendChild(head);

        const skel = document.createElement("div");
        skel.className = "skeleton-stack";
        for (const cls of ["skeleton-line", "skeleton-line", "skeleton-line short"]) {
          const bar = document.createElement("div");
          bar.className = cls;
          skel.appendChild(bar);
        }
        bubble.appendChild(skel);
      } else if (msg.role === "user") {
        const body = document.createElement("div");
        body.className = "msg-body";
        const p = document.createElement("p");
        p.textContent = msg.content;
        body.appendChild(p);
        bubble.appendChild(body);
      } else {
        const head = document.createElement("div");
        head.className = "msg-head";
        const author = document.createElement("span");
        author.className = "msg-author";
        author.textContent = botLabel;
        head.appendChild(author);

        if (msg.meta && !msg.error) {
          const pills = document.createElement("div");
          pills.className = "msg-meta-pills";
          const gr = document.createElement("span");
          gr.className = `mini-pill ${msg.meta.guardrails.passed ? "pass" : "check"}`;
          gr.textContent = msg.meta.guardrails.passed ? t("msgPass") : t("msgCheck");
          pills.appendChild(gr);

          const lat = document.createElement("span");
          lat.className = "mini-pill";
          lat.textContent = `${(msg.meta.latency_ms / 1000).toFixed(1)}s`;
          pills.appendChild(lat);
          head.appendChild(pills);
        }
        bubble.appendChild(head);
        bubble.appendChild(renderAnswerContent(msg.content));

        if (msg.meta && !msg.error) {
          const bar = document.createElement("div");
          bar.className = "citations-bar";

          for (const cite of msg.meta.citations || []) {
            const link = document.createElement("a");
            link.className = "citation-chip";
            link.href = cite.url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = `${cite.title} ↗`;
            bar.appendChild(link);
          }

          const inspectBtn = document.createElement("button");
          inspectBtn.type = "button";
          inspectBtn.className = "inspect-link-btn";
          inspectBtn.textContent = t("inspectRagBtn");
          inspectBtn.addEventListener("click", () => {
            state.selectedTurnIndex = index;
            state.drawerOpen = true;
            syncDrawer();
            renderMessages();
            renderDrawerTurn(msg.meta);
          });
          bar.appendChild(inspectBtn);
          bubble.appendChild(bar);
        }
      }

      row.appendChild(bubble);
      el.messages.appendChild(row);
    });

    el.messages.scrollTop = el.messages.scrollHeight;
  }

  function renderDrawerTurn(meta) {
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
    el.guardrailChecks.innerHTML = "";
    for (const item of checks) {
      const li = document.createElement("li");
      li.className = "check-item";
      const lbl = document.createElement("span");
      lbl.textContent = item.label;
      const st = document.createElement("span");
      st.className = `check-state ${item.ok ? "ok" : "fail"}`;
      st.textContent = item.ok ? t("checkOk") : t("checkFail");
      li.append(lbl, st);
      el.guardrailChecks.appendChild(li);
    }

    el.metricLatency.textContent = `${meta.latency_ms} ms`;
    el.metricTokens.textContent = meta.tokens != null ? String(meta.tokens) : "—";
    el.metricModel.textContent = `${meta.model} · ${meta.mode === "file_search_store" ? "Store" : "BM25"}`;

    const docs = meta.retrieved_docs || [];
    el.retrievedCount.textContent = String(docs.length);
    el.retrievedList.innerHTML = "";
    if (docs.length === 0) {
      const p = document.createElement("p");
      p.className = "kb-meta-row";
      p.textContent = t("noRetrievedDocs");
      el.retrievedList.appendChild(p);
      return;
    }
    for (const doc of docs) {
      el.retrievedList.appendChild(buildArticleCard(doc, doc.cited));
    }
  }

  function buildArticleCard(doc, isCited = false) {
    const card = document.createElement("div");
    card.className = "source-item";

    const top = document.createElement("div");
    top.className = "source-top";
    const idEl = document.createElement("span");
    idEl.className = "source-id";
    idEl.textContent = `#${doc.article_id}`;
    top.appendChild(idEl);

    if (isCited) {
      const pill = document.createElement("span");
      pill.className = "mini-pill pass";
      pill.textContent = t("citedBadge");
      top.appendChild(pill);
    }
    card.appendChild(top);

    const title = document.createElement("div");
    title.className = "source-title";
    title.textContent = doc.title;
    card.appendChild(title);

    const actions = document.createElement("div");
    actions.className = "source-actions";
    const previewBtn = document.createElement("button");
    previewBtn.type = "button";
    previewBtn.className = "text-action";
    previewBtn.textContent = t("previewBtn");
    previewBtn.addEventListener("click", () => openArticleDialog(doc.article_id));
    actions.appendChild(previewBtn);

    if (doc.url) {
      const ext = document.createElement("a");
      ext.className = "text-action";
      ext.href = doc.url;
      ext.target = "_blank";
      ext.rel = "noopener noreferrer";
      ext.textContent = t("openLinkBtn");
      actions.appendChild(ext);
    }
    card.appendChild(actions);
    return card;
  }

  async function openArticleDialog(articleId) {
    el.dialogAid.textContent = `#${articleId}`;
    el.dialogTitle.textContent = t("articleLoading");
    el.dialogContent.textContent = "";
    el.dialogUrl.hidden = true;
    el.articleDialog.showModal();

    try {
      const res = await fetch(`/api/articles/${encodeURIComponent(articleId)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      el.dialogAid.textContent = `#${data.article_id} · ${t("partsSuffix", { n: data.prepared_chunks || 0 })}`;
      el.dialogTitle.textContent = data.title || t("articleDefaultTitle");
      if (data.url) {
        el.dialogUrl.href = data.url;
        el.dialogUrl.hidden = false;
      }
      el.dialogContent.textContent = data.content || t("articleMissingBody");
    } catch (err) {
      el.dialogTitle.textContent = t("articleLoadErr");
      el.dialogContent.textContent = String(err);
    }
  }

  // --- Knowledge Base Management ---
  function showFeedback(node, message, isError = false) {
    node.hidden = false;
    node.textContent = message;
    node.classList.toggle("error", isError);
  }

  async function loadCustomSources() {
    try {
      const res = await fetch("/api/knowledge/custom");
      const data = await res.json();
      const items = data.items || [];
      const hasStore = Boolean(data.has_store);
      el.customCountPill.textContent = String(items.length);
      el.customSourcesList.innerHTML = "";

      if (items.length === 0) {
        const empty = document.createElement("p");
        empty.className = "kb-meta-row";
        empty.textContent = t("customEmpty");
        el.customSourcesList.appendChild(empty);
        return;
      }

      for (const item of items) {
        const card = document.createElement("div");
        card.className = "source-item";

        const top = document.createElement("div");
        top.className = "source-top";
        const meta = document.createElement("span");
        meta.className = "source-id";
        meta.textContent = `${(item.source_type || "custom").toUpperCase()} · ${t("partsSuffix", { n: item.prepared_chunks || 1 })}`;
        const badge = document.createElement("span");
        badge.className = `mini-pill ${item.synced_to_store ? "pass" : ""}`;
        badge.textContent = item.synced_to_store ? t("badgeSynced") : t("badgeLocal");
        top.append(meta, badge);
        card.appendChild(top);

        const title = document.createElement("div");
        title.className = "source-title";
        title.textContent = item.title;
        card.appendChild(title);

        if (item.url) {
          const urlSub = document.createElement("div");
          urlSub.className = "source-url-sub";
          urlSub.textContent = item.url;
          card.appendChild(urlSub);
        }

        const actions = document.createElement("div");
        actions.className = "source-actions";

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "text-action";
        viewBtn.textContent = t("previewBtn");
        viewBtn.addEventListener("click", () => openArticleDialog(item.id));
        actions.appendChild(viewBtn);

        if (hasStore && !item.synced_to_store) {
          const syncBtn = document.createElement("button");
          syncBtn.type = "button";
          syncBtn.className = "text-action";
          syncBtn.textContent = t("syncNowBtn");
          syncBtn.addEventListener("click", async () => {
            syncBtn.disabled = true;
            syncBtn.textContent = t("syncingBtn");
            try {
              const r = await fetch(`/api/knowledge/custom/${encodeURIComponent(item.id)}/sync`, { method: "POST" });
              if (!r.ok) {
                const err = await r.json().catch(() => ({}));
                throw new Error(err.detail || `HTTP ${r.status}`);
              }
              await loadCustomSources();
            } catch (err) {
              syncBtn.textContent = t("syncErrBtn");
              alert(err.message);
            }
          });
          actions.appendChild(syncBtn);
        }

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-danger-ghost";
        delBtn.textContent = t("deleteBtn");
        delBtn.addEventListener("click", async () => {
          delBtn.disabled = true;
          await fetch(`/api/knowledge/custom/${encodeURIComponent(item.id)}`, { method: "DELETE" });
          await Promise.all([loadCustomSources(), fetchStatus()]);
        });
        actions.appendChild(delBtn);

        card.appendChild(actions);
        el.customSourcesList.appendChild(card);
      }
    } catch (_) {
      el.customSourcesList.innerHTML = "";
    }
  }

  async function loadBaseArticles(query) {
    state.lastCatalogQuery = query;
    el.kbCount.textContent = t("searchingText");
    try {
      const res = await fetch(`/api/articles?q=${encodeURIComponent(query)}&limit=30`);
      const data = await res.json();
      state.lastCatalogMeta = { total: data.total, shown: data.items.length, query };
      updateCatalogCountLine();
      el.kbList.innerHTML = "";
      for (const item of data.items) {
        el.kbList.appendChild(buildArticleCard(item, false));
      }
    } catch (_) {
      state.lastCatalogMeta = null;
      el.kbCount.textContent = t("catalogErr");
    }
  }

  // --- Chat Submission ---
  function updateFollowupSuggestion(question) {
    const isScheduleQ1 =
      /weekdays|9\s*am.*5\s*pm|playlist.*logo/i.test(question) &&
      !state.messages.some(
        (m) => m.role === "user" && /default content/i.test(m.content)
      );
    el.followupStrip.hidden = !isScheduleQ1;
  }

  async function sendQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || state.loading) return;
    if (state.view !== "chat") switchView("chat");

    state.loading = true;
    el.sendButton.disabled = true;
    el.chatInput.value = "";

    state.messages.push({ role: "user", content: question });
    const pendingIdx = state.messages.length;
    state.messages.push({ role: "assistant", content: "", pending: true });
    renderMessages();

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 35000);

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          question,
          history: state.history.slice(-8),
          mode: state.selectedMode,
          model: state.selectedModel,
        }),
      });
      const rawText = await res.text();
      let data = null;
      try {
        data = rawText ? JSON.parse(rawText) : {};
      } catch (_) {
        data = null;
      }
      if (!res.ok) {
        throw new Error((data && data.detail) || rawText || `HTTP ${res.status}`);
      }
      if (!data) throw new Error(t("invalidServerResp"));

      state.messages[pendingIdx] = {
        role: "assistant",
        content: data.answer,
        meta: data,
      };
      state.history.push(
        { role: "user", content: question },
        { role: "assistant", content: data.answer }
      );
      state.selectedTurnIndex = pendingIdx;
      renderMessages();
      renderDrawerTurn(data);
      updateFollowupSuggestion(question);
    } catch (err) {
      const msg =
        err && err.name === "AbortError"
          ? t("timeoutErr")
          : err.message || t("apiCallErr");
      state.messages[pendingIdx] = {
        role: "assistant",
        content: msg,
        error: true,
      };
      renderMessages();
    } finally {
      clearTimeout(timeoutId);
      state.loading = false;
      el.sendButton.disabled = false;
      el.chatInput.focus();
    }
  }

  function resetConversation() {
    if (state.loading) return;
    state.messages = [];
    state.history = [];
    state.selectedTurnIndex = null;
    el.followupStrip.hidden = true;
    renderMessages();
    renderDrawerTurn(null);
    el.chatInput.focus();
  }

  function setSelectedFile(file) {
    state.selectedFile = file;
    el.dropzoneLabel.textContent = file
      ? t("dropzoneSelected", { name: file.name, kb: Math.round(file.size / 1024) })
      : t("dropzoneTitle");
  }

  // --- Event Listeners ---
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

  el.newChatBtn.addEventListener("click", resetConversation);
  el.editAssistantBtn.addEventListener("click", openAssistantDialog);
  el.assistantDialogClose.addEventListener("click", () => el.assistantDialog.close());

  el.assistantForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await saveAssistant({
        name: el.asstName.value,
        tagline: el.asstTagline.value,
        description: el.asstDescription.value,
        greeting: el.asstGreeting.value,
      });
      el.assistantDialog.close();
      renderMessages();
    } catch (err) {
      alert(`${t("saveErrPrefix")}${err.message}`);
    }
  });

  el.asstResetBtn.addEventListener("click", async () => {
    await saveAssistant({ reset: true });
    el.assistantDialog.close();
    renderMessages();
  });

  el.modelSelect.addEventListener("change", () => {
    state.selectedModel = el.modelSelect.value;
    updateStatusPillLabel();
  });
  el.modeSelect.addEventListener("change", () => {
    state.selectedMode = el.modeSelect.value;
  });

  document.querySelectorAll(".demo-card").forEach((btn) => {
    btn.addEventListener("click", () => sendQuestion(btn.dataset.question || ""));
  });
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

  el.urlIngestForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const urls = el.ingestUrlsInput.value
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!urls.length) return;
    el.urlIngestBtn.disabled = true;
    el.urlIngestBtn.textContent = t("urlSubmittingBtn");
    try {
      const res = await fetch("/api/knowledge/urls", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ urls, sync_to_store: el.urlSyncStore.checked }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      const failed = (data.results || []).filter((r) => !r.ok);
      if (failed.length === 0) {
        showFeedback(el.urlFeedback, t("urlAddedAll", { count: data.added_count }));
        el.ingestUrlsInput.value = "";
      } else {
        const errMsg = failed.map((f) => `${f.url}: ${f.error}`).join("; ");
        showFeedback(
          el.urlFeedback,
          t("urlAddedPartial", { ok: data.added_count, total: urls.length, err: errMsg }),
          data.added_count === 0
        );
      }
      await Promise.all([loadCustomSources(), fetchStatus()]);
    } catch (err) {
      showFeedback(el.urlFeedback, err.message || t("urlFetchErr"), true);
    } finally {
      el.urlIngestBtn.disabled = false;
      el.urlIngestBtn.textContent = t("urlSubmitBtn");
    }
  });

  el.ingestFileInput.addEventListener("change", () => {
    setSelectedFile(el.ingestFileInput.files?.[0] || null);
  });
  el.fileDropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    el.fileDropzone.classList.add("dragover");
  });
  el.fileDropzone.addEventListener("dragleave", () => {
    el.fileDropzone.classList.remove("dragover");
  });
  el.fileDropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    el.fileDropzone.classList.remove("dragover");
    const f = e.dataTransfer?.files?.[0];
    if (f) setSelectedFile(f);
  });

  el.fileIngestForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedFile) {
      showFeedback(el.fileFeedback, t("fileMissingErr"), true);
      return;
    }
    el.fileIngestBtn.disabled = true;
    el.fileIngestBtn.textContent = t("fileSubmittingBtn");
    try {
      const content = await state.selectedFile.text();
      const res = await fetch("/api/knowledge/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: state.selectedFile.name,
          content,
          url: el.fileSourceUrl.value.trim(),
          source_type: "file",
          sync_to_store: el.fileSyncStore.checked,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showFeedback(el.fileFeedback, t("fileSuccess", { title: data.item.title, chunks: data.item.prepared_chunks }));
      setSelectedFile(null);
      el.ingestFileInput.value = "";
      el.fileSourceUrl.value = "";
      await Promise.all([loadCustomSources(), fetchStatus()]);
    } catch (err) {
      showFeedback(el.fileFeedback, err.message || t("fileErr"), true);
    } finally {
      el.fileIngestBtn.disabled = false;
      el.fileIngestBtn.textContent = t("fileSubmitBtn");
    }
  });

  el.textIngestForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    el.textIngestBtn.disabled = true;
    el.textIngestBtn.textContent = t("textSubmittingBtn");
    try {
      const res = await fetch("/api/knowledge/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: el.textTitleInput.value.trim(),
          url: el.textUrlInput.value.trim(),
          content: el.textContentInput.value.trim(),
          source_type: "text",
          sync_to_store: el.textSyncStore.checked,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      showFeedback(el.textFeedback, t("textSuccess", { title: data.item.title, chunks: data.item.prepared_chunks }));
      el.textTitleInput.value = "";
      el.textUrlInput.value = "";
      el.textContentInput.value = "";
      await Promise.all([loadCustomSources(), fetchStatus()]);
    } catch (err) {
      showFeedback(el.textFeedback, err.message || t("textErr"), true);
    } finally {
      el.textIngestBtn.disabled = false;
      el.textIngestBtn.textContent = t("textSubmitBtn");
    }
  });

  el.kbSearch.addEventListener("input", () => {
    clearTimeout(state.kbTimer);
    state.kbTimer = setTimeout(() => loadBaseArticles(el.kbSearch.value.trim()), 200);
  });

  el.dialogClose.addEventListener("click", () => el.articleDialog.close());

  syncDrawer();
  applyTranslations();
  fetchStatus();
})();
