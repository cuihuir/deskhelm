import { h } from "./dom.js";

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

async function fetchImage(url) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(url.href, {
      mode: "cors", credentials: "omit", referrerPolicy: "no-referrer",
      redirect: "error", cache: "no-store", signal: controller.signal,
    });
    const type = (response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
    if (!response.ok || !response.body || !IMAGE_TYPES.has(type) ||
        Number(response.headers.get("content-length")) > MAX_BYTES) throw new Error();
    const reader = response.body.getReader();
    const chunks = [];
    let bytes = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > MAX_BYTES) throw new Error();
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

export function imagePreview(alt, value) {
  const url = imageUrl(value);
  if (!url) return null;
  const label = alt.trim() || "外部图片";
  const button = h("button", { class: "link-button", type: "button", text: "查看图片", "aria-expanded": "false" });
  const caption = h("span", { text: `${label} · ${url.hostname}` });
  const status = h("span", { class: "image-status", role: "status" });
  const preview = h("span", { class: "image-preview" }, button, " ", caption, status);
  const setAction = (text, expanded) => {
    button.textContent = text;
    button.setAttribute("aria-label", `${text} · ${caption.textContent}`);
    button.setAttribute("aria-expanded", String(expanded));
  };
  setAction("查看图片", false);
  let image;
  button.addEventListener("click", async () => {
    if (image) {
      image.hidden = !image.hidden;
      setAction(image.hidden ? "查看图片" : "收起图片", !image.hidden);
      return;
    }
    if (button.hasAttribute("aria-disabled")) return;
    button.setAttribute("aria-disabled", "true");
    status.textContent = "正在加载图片…";
    let source;
    try {
      const blob = await fetchImage(url);
      if (!preview.isConnected) return;
      source = URL.createObjectURL(blob);
      const thumbnail = h("img", { src: source, alt, decoding: "async" });
      await thumbnail.decode();
      if (!preview.isConnected) return;
      image = thumbnail;
      preview.append(image);
      setAction("收起图片", true);
      status.textContent = "";
    } catch {
      status.textContent = "图片无法显示";
    } finally {
      if (source) URL.revokeObjectURL(source);
      button.removeAttribute("aria-disabled");
    }
  });
  return preview;
}
