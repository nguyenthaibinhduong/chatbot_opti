// Trạng thái dùng chung của giao diện, cache phần tử DOM và hàm gọi API có đính kèm Bearer token.
import { DEFAULT_ASSISTANT_I18N, I18N, LANG_STORAGE_KEY } from "./i18n.js";

function initialLang() {
  try {
    const saved = localStorage.getItem(LANG_STORAGE_KEY);
    if (saved === "en" || saved === "vi") return saved;
  } catch (_) {}
  return "vi";
}

export const state = {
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
  sessionId: null,
  version: null,
  conversations: [],
  hasMore: false,
  historyBusy: false,
  selectedTurnIndex: null,
  loading: false,
  kbTimer: null,
  selectedFile: null,
  lastCatalogQuery: "",
  lastCatalogMeta: null,
  catalogPage: 1,
  catalogSeq: 0,
};

// Mã truy cập chỉ giữ trong bộ nhớ RAM của tab, không lưu xuống localStorage để tránh rò rỉ.
let accessToken = "";

export function getAccessToken() {
  return accessToken;
}

export function setAccessToken(token) {
  accessToken = token;
}

export function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers);
  if (accessToken) headers.set("Authorization", "Bearer " + accessToken);
  return fetch(path, { ...options, headers, mode: "same-origin", redirect: "error" });
}

export async function apiJson(path, options = {}) {
  const res = await apiFetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

const byId = (id) => document.getElementById(id);
const toKebab = (key) => key.replace(/[A-Z]/g, (ch) => "-" + ch.toLowerCase());

const ELEMENT_KEYS = [
  "historyPanel", "historyList", "historyNote", "historyMore", "historyError",
  "accessBtn", "accessDialog", "accessClose", "accessForm", "accessToken", "accessFeedback",
  "navChat", "navKb", "navKbCount", "statusPill", "statusLabel",
  "ragToggle", "ragCloseBtn", "ragDrawer", "newChatBtn", "themeToggle",
  "viewChat", "viewKb", "profileName", "profileTagline", "profileDescription",
  "assistantMetaLine", "editAssistantBtn", "gotoUploadBtn", "setupBanner",
  "welcomeState", "welcomeGreeting", "messages", "followupStrip", "followupSc02",
  "chatForm", "chatInput", "sendButton", "modelSelect", "modeSelect", "modeField",
  "turnEmpty", "turnDetails", "guardrailBadge", "guardrailChecks",
  "metricLatency", "metricTokens", "metricModel", "retrievedCount", "retrievedList",
  "kbStoreBadge", "kbBackChatBtn",
  "uploadTabUrl", "uploadTabFile", "uploadTabText",
  "uploadPanelUrl", "uploadPanelFile", "uploadPanelText",
  "urlIngestForm", "ingestUrlsInput", "urlSyncWrap", "urlSyncStore", "urlIngestBtn", "urlFeedback",
  "fileIngestForm", "fileDropzone", "dropzoneLabel", "ingestFileInput", "fileSourceUrl",
  "fileSyncWrap", "fileSyncStore", "fileIngestBtn", "fileFeedback",
  "textIngestForm", "textTitleInput", "textUrlInput", "textContentInput",
  "textSyncWrap", "textSyncStore", "textIngestBtn", "textFeedback",
  "customCountPill", "customSourcesList",
  "kbCountPill", "kbSearch", "kbCount", "kbList", "kbPagination", "kbPrev", "kbPageNumbers", "kbNext",
  "assistantDialog", "assistantDialogClose", "assistantForm",
  "asstName", "asstTagline", "asstDescription", "asstGreeting", "asstResetBtn",
  "articleDialog", "dialogAid", "dialogTitle", "dialogUrl", "dialogContent", "dialogClose",
];
const ELEMENT_OVERRIDES = {
  headerName: "header-assistant-name",
  langViBtn: "lang-vi",
  langEnBtn: "lang-en",
};

export const el = {
  ...Object.fromEntries(ELEMENT_KEYS.map((k) => [k, byId(toKebab(k))])),
  ...Object.fromEntries(Object.entries(ELEMENT_OVERRIDES).map(([k, id]) => [k, byId(id)])),
  demoNo01Btn: document.querySelector('.demo-card[data-demo-key="no01"]'),
};

export function t(key, vars = {}) {
  const dict = I18N[state.lang] || I18N.vi;
  let str = dict[key] ?? I18N.vi[key] ?? key;
  for (const [k, v] of Object.entries(vars)) {
    str = str.replaceAll(`{${k}}`, String(v));
  }
  return str;
}

export function activeAssistant() {
  if (state.assistantIsCustom && state.assistant) return state.assistant;
  return DEFAULT_ASSISTANT_I18N[state.lang] || state.assistant || DEFAULT_ASSISTANT_I18N.vi;
}
