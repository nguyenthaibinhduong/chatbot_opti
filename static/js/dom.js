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

export function createSparkleIcon(className = "gemini-sparkle") {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "18");
  svg.setAttribute("height", "18");
  svg.setAttribute("fill", "currentColor");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", className);
  const path = document.createElementNS(ns, "path");
  path.setAttribute(
    "d",
    "M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10Z"
  );
  svg.appendChild(path);
  return svg;
}

export function createStreamLineAppender(container, animate = false) {
  let listEl = null;
  let listTag = null;

  const flush = () => {
    listEl = null;
    listTag = null;
  };

  const appendLine = (rawLine) => {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flush();
      return null;
    }
    if (trimmed.startsWith("Article URL:")) return null;

    const bulletMatch = trimmed.match(/^[-*+•]\s+(.*)$/);
    const numMatch = trimmed.match(/^[0-9]+[.)]\s+(.*)$/);
    let node;
    if (bulletMatch || numMatch) {
      const wantTag = numMatch ? "ol" : "ul";
      if (!listEl || !listEl.isConnected || listTag !== wantTag) {
        listEl = document.createElement(wantTag);
        listTag = wantTag;
        container.appendChild(listEl);
      }
      node = document.createElement("li");
      appendInlineSegments(node, (bulletMatch || numMatch)[1]);
      listEl.appendChild(node);
    } else {
      flush();
      node = document.createElement("p");
      appendInlineSegments(node, trimmed);
      container.appendChild(node);
    }
    if (animate) node.classList.add("stream-line");
    return node;
  };

  return { appendLine, flush };
}

export function renderAnswerContent(text, animate = false) {
  const container = makeEl("div", "msg-body");
  const appender = createStreamLineAppender(container, animate);
  for (const rawLine of text.split(/\r?\n/)) {
    appender.appendLine(rawLine);
  }
  appender.flush();

  if (container.children.length === 0 && text) {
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
