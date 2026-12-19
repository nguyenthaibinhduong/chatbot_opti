// Tiện ích tạo phần tử DOM an toàn (chống XSS), render Markdown cơ bản và đổi giao diện Sáng/Tối.
export function makeEl(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function actionButton(label, className, onClick) {
  const button = makeEl("button", className, label);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

export function showFeedback(node, message, isError = false) {
  node.hidden = false;
  node.textContent = message;
  node.classList.toggle("error", isError);
}

// Chỉ cho phép liên kết http/https không chứa thông tin đăng nhập trước khi gán vào href.
export function safeLink(raw) {
  try {
    const url = new URL(raw);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password;
  } catch (_) {
    return false;
  }
}

export function externalLink(href, className, text) {
  const link = makeEl("a", className, text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

export function appendInlineSegments(parent, text) {
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let lastIndex = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith("`")) {
      parent.appendChild(makeEl("code", "", token.slice(1, -1)));
    } else {
      parent.appendChild(makeEl("strong", "", token.slice(2, -2)));
    }
    lastIndex = pattern.lastIndex;
  }
  if (lastIndex < text.length) {
    parent.appendChild(document.createTextNode(text.slice(lastIndex)));
  }
}

export function renderAnswerContent(text) {
  const container = makeEl("div", "msg-body");
  let listEl = null;
  let listTag = null;

  const flushList = () => {
    if (!listEl) return;
    container.appendChild(listEl);
    listEl = null;
    listTag = null;
  };

  for (const rawLine of text.split(/\r?\n/)) {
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
    container.appendChild(makeEl("p", "", text));
  }
  return container;
}

// Chuyển đổi giao diện Sáng/Tối hai trạng thái theo meta color-scheme.
const colorSchemeMeta = () => document.querySelector('meta[name="color-scheme"]');
const systemScheme = () =>
  window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";

function renderedScheme() {
  const content = colorSchemeMeta()?.content;
  return content === "light" || content === "dark" ? content : systemScheme();
}

export function applyStoredScheme(value) {
  const meta = colorSchemeMeta();
  if (meta) meta.content = value === "light" || value === "dark" ? value : "light dark";
}

export function toggleTheme() {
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

export function initDialogBackdropFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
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
