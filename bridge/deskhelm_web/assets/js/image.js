import { h } from "./dom.js";
import { t } from "./i18n.js";

const MAX_BYTES = 4 * 1024 * 1024;
const MAX_PIXELS = 16 * 1024 * 1024;
const MAX_SIDE = 8192;
const FETCH_TIMEOUT_MS = 8000;
const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

function imageUrl(value) {
  if (!/^https:\/\/[^/\\]/i.test(value) || value.includes("\\")) return null;
  let url;
  try {
    url = new URL(value);
  } catch {
    return null;
  }
  const host = url.hostname.replace(/\.$/, "");
  // Exclude IP literals, single-label names and known local DNS suffixes.
  if (url.username || url.password || host === location.hostname.replace(/\.$/, "") ||
      !/^(?:[a-z\d-]+\.)+[a-z][a-z\d-]*$/.test(host) ||
      /\.(?:localhost|local|localdomain|internal|lan|home|arpa)$/.test(host)) return null;
  return url;
}

function jpegDimensions(data) {
  if (data.getUint16(0) !== 0xffd8) return null;
  let offset = 2;
  while (offset + 4 <= data.byteLength && data.getUint8(offset) === 0xff) {
    while (offset < data.byteLength && data.getUint8(offset) === 0xff) offset += 1;
    if (offset + 3 > data.byteLength) break;
    const marker = data.getUint8(offset);
    if (marker === 0xda || marker === 0xd9) break;
    const size = data.getUint16(offset + 1);
    if (size < 2 || offset + 1 + size > data.byteLength) break;
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker) && size >= 7) {
      return [data.getUint16(offset + 6), data.getUint16(offset + 4)];
    }
    offset += 1 + size;
  }
  return null;
}

// Read raster headers before handing a bounded image to the browser decoder.
function imageDimensions(type, data) {
  if (data.byteLength < 30) return null;
  if (type === "image/jpeg") return jpegDimensions(data);
  if (type === "image/gif" && data.getUint32(0) === 0x47494638 && [0x3761, 0x3961].includes(data.getUint16(4))) {
    return [data.getUint16(6, true), data.getUint16(8, true)];
  }
  if (type === "image/png" && data.getUint32(0) === 0x89504e47 && data.getUint32(4) === 0x0d0a1a0a &&
      data.getUint32(8) === 13 && data.getUint32(12) === 0x49484452) {
    return [data.getUint32(16), data.getUint32(20)];
  }
  if (type === "image/webp" && data.getUint32(0) === 0x52494646 && data.getUint32(8) === 0x57454250) {
    const chunk = data.getUint32(12);
    if (chunk === 0x56503858) { // VP8X (extended)
      return [1 + (data.getUint32(23, true) & 0xffffff), 1 + (data.getUint32(26, true) >>> 8)];
    }
    if (chunk === 0x5650384c && data.getUint8(20) === 0x2f) { // VP8L (lossless)
      const size = data.getUint32(21, true);
      return [1 + (size & 0x3fff), 1 + ((size >>> 14) & 0x3fff)];
    }
    if (chunk === 0x56503820 && data.getUint16(23) === 0x9d01 && data.getUint8(25) === 0x2a) { // VP8 (lossy)
      return [data.getUint16(26, true) & 0x3fff, data.getUint16(28, true) & 0x3fff];
    }
  }
  return null;
}

async function fetchImage(url, controller, local = false) {
  const limit = local ? 8 * 1024 * 1024 : MAX_BYTES;
  const timeout = setTimeout(() => controller.abort(), local ? 20000 : FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(url, {
      mode: local ? "same-origin" : "cors", credentials: local ? "same-origin" : "omit", referrerPolicy: "no-referrer",
      redirect: "error", cache: "no-store", signal: controller.signal,
    });
    if (!response.ok) throw new Error(String(response.status));
    const type = (response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
    if (!response.body || !(IMAGE_TYPES.has(type) || (local && type === "image/gif")) ||
        Number(response.headers.get("content-length")) > limit) throw new Error();
    const reader = response.body.getReader();
    const chunks = [];
    let bytes = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > limit) throw new Error();
      chunks.push(value);
    }
    const blob = new Blob(chunks, { type });
    const [width, height] = imageDimensions(type, new DataView(await blob.arrayBuffer())) || [];
    if (!width || !height || width > MAX_SIDE || height > MAX_SIDE || width * height > MAX_PIXELS) throw new Error();
    return blob;
  } finally {
    clearTimeout(timeout);
    controller.abort();
  }
}

async function decode(blob, alt) {
  const source = URL.createObjectURL(blob);
  try {
    const image = h("img", { src: source, alt, decoding: "async" });
    await image.decode();
    return image;
  } finally {
    URL.revokeObjectURL(source);
  }
}

function localImage(key, ref, size, controller) {
  const query = new URLSearchParams({ key, ref, size });
  return fetchImage(`/api/image?${query}`, controller, true);
}

function errorText(error) {
  if (error.message === "404") return t("图片已过期，请在电脑上查看");
  if (error.message === "503") return t("图片服务繁忙，请稍后再试");
  return t("图片无法显示");
}

function viewOriginal(button, load, label) {
  const controller = new AbortController();
  const stage = h("div", { class: "image-stage", role: "status", text: t("正在加载原图…"), tabIndex: 0 });
  const zoom = (text, factor) => h("button", {
    type: "button", class: "button", text, disabled: true,
    on: { click: () => resize(factor) },
  });
  const smaller = zoom(t("缩小"), 0.75);
  const larger = zoom(t("放大"), 1.5);
  const fit = zoom(t("适应窗口"), 0);
  const close = h("button", { type: "button", class: "button", text: t("关闭"), on: { click: () => dialog.close() } });
  const dialog = h("dialog", { class: "image-viewer", "aria-label": label },
    h("div", { class: "image-bar" }, h("strong", { text: label }), smaller, larger, fit, close), stage);
  let scale = 1;
  function resize(factor) {
    const image = stage.firstElementChild;
    if (!image) return;
    const width = image.naturalWidth;
    const ratio = Math.min(1, stage.clientWidth / width, stage.clientHeight / image.naturalHeight);
    scale = factor ? Math.max(ratio, Math.min(4, scale * factor)) : ratio;
    image.width = Math.max(1, Math.floor(width * scale));
    smaller.disabled = fit.disabled = scale === ratio;
    larger.disabled = scale === 4;
  }
  dialog.addEventListener("close", () => {
    controller.abort();
    window.removeEventListener("resize", refit);
    dialog.remove();
    if (button.isConnected) button.focus({ preventScroll: true });
  });
  const refit = () => resize(0);
  window.addEventListener("resize", refit);
  document.body.append(dialog);
  dialog.showModal();
  load(controller).then(blob => decode(blob, label)).then(image => {
    if (!dialog.open) return;
    stage.replaceChildren(image);
    refit();
  }).catch(error => { stage.textContent = errorText(error); });
  return dialog;
}

// 离开可视区就释放解码图片，保留占位尺寸，避免滚动时正文跳动。
export function sessionImages(follow) {
  const entries = new Map();
  const waiting = new Set();
  let running = 0;
  let viewer = null;
  const observer = new IntersectionObserver(changes => {
    for (const change of changes) {
      const button = change.target;
      const entry = entries.get(button);
      if (!entry) continue;
      if (change.isIntersecting) waiting.add(button);
      else {
        waiting.delete(button);
        if (entry.request) entry.request.abort();
        entry.request = null;
        button.replaceChildren(entry.caption);
      }
    }
    drain();
  });

  function drain() {
    while (running < 2 && waiting.size) {
      const button = waiting.values().next().value;
      waiting.delete(button);
      const entry = entries.get(button);
      if (!button.isConnected || entry.request) continue;
      const request = new AbortController();
      entry.request = request;
      running += 1;
      localImage(entry.key, entry.ref, "thumb", request)
        .then(blob => decode(blob, entry.label))
        .then(image => {
          if (entry.request !== request || !button.isConnected) return;
          follow(() => {
            const { naturalWidth: width, naturalHeight: height } = image;
            button.style.width = `${Math.min(480, width, 360 * width / height)}px`;
            button.style.aspectRatio = `${width} / ${height}`;
            button.replaceChildren(image);
          });
        })
        .catch(error => {
          if (entry.request !== request || !button.isConnected) return;
          observer.unobserve(button);
          entry.caption.textContent = error.message === "413" ? t("查看原图 · {name}", { name: entry.label }) : errorText(error);
          if (error.message === "404") {
            button.disabled = true;
            button.setAttribute("aria-label", entry.caption.textContent);
          }
        })
        .finally(() => { running -= 1; drain(); });
    }
  }

  function open(button, load, label) {
    if (!button.isConnected || viewer?.open) return;
    const dialog = viewOriginal(button, load, label);
    viewer = dialog;
    dialog.addEventListener("close", () => { if (viewer === dialog) viewer = null; });
  }

  function preview(key, image, alt) {
    const { ref } = image;
    const label = alt || image.name || t("会话图片");
    const caption = h("span", { text: t("查看原图 · {name}", { name: label }) });
    const button = h("button", {
      type: "button", class: "session-image", title: label, "aria-label": t("查看原图 · {name}", { name: label }), "aria-haspopup": "dialog",
      on: { click: () => {
        open(button, controller => localImage(key, ref, "original", controller), label);
      } },
    }, caption);
    entries.set(button, { key, ref, label, caption });
    observer.observe(button);
    return button;
  }

  function release(node) {
    for (const button of node.querySelectorAll(".session-image")) {
      const entry = entries.get(button);
      if (entry?.request) entry.request.abort();
      observer.unobserve(button);
      entries.delete(button);
      waiting.delete(button);
    }
  }

  function reset(root) {
    if (viewer?.open) viewer.close();
    viewer = null;
    release(root);
  }
  return { preview, release, reset, open };
}

export function imagePreview(alt, value, open) {
  const url = imageUrl(value);
  if (!url) return null;
  const label = alt.trim() || t("外部图片");
  const button = h("button", { class: "link-button", type: "button", text: t("查看图片"), "aria-expanded": "false" });
  const caption = h("span", { text: `${label} · ${url.hostname}` });
  const status = h("span", { class: "image-status", role: "status" });
  const preview = h("span", { class: "image-preview" }, button, " ", caption, status);
  const setAction = (text, expanded) => {
    button.textContent = text;
    button.setAttribute("aria-label", `${text} · ${caption.textContent}`);
    button.setAttribute("aria-expanded", String(expanded));
  };
  setAction(t("查看图片"), false);
  let image;
  button.addEventListener("click", async () => {
    if (image) {
      image.hidden = !image.hidden;
      setAction(image.hidden ? t("查看图片") : t("收起图片"), !image.hidden);
      return;
    }
    if (button.hasAttribute("aria-disabled")) return;
    button.setAttribute("aria-disabled", "true");
    status.textContent = t("正在加载图片…");
    try {
      const blob = await fetchImage(url, new AbortController());
      if (!preview.isConnected) return;
      const thumbnail = await decode(blob, alt);
      if (!preview.isConnected) return;
      image = open ? h("button", {
        class: "external-image", type: "button", "aria-haspopup": "dialog", "aria-label": t("查看原图 · {name}", { name: label }),
        on: { click: () => open(image, async () => blob, label) },
      }, thumbnail) : thumbnail;
      preview.append(image);
      setAction(t("收起图片"), true);
      status.textContent = "";
    } catch {
      status.textContent = t("图片无法显示");
    } finally {
      button.removeAttribute("aria-disabled");
    }
  });
  return preview;
}
