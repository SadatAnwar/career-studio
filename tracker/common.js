// Shared helpers for the tracker's pages: DOM building, toasts, API calls and a safe Markdown renderer.
const $ = (s, el = document) => el.querySelector(s);
const today = () => new Date().toLocaleDateString("en-CA");

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) e[k] = v;
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false)
    e.append(kid instanceof Node ? kid : document.createTextNode(kid));
  return e;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("show"), 2200);
}
async function api(method, path, body) {
  const res = await fetch(path, { method, headers: { "Content-Type": "application/json", "X-Tracker": "1" },
                                  body: body ? JSON.stringify(body) : undefined });
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || res.statusText);
  return out;
}

// ---- small, safe Markdown renderer (builds DOM nodes, never innerHTML)
function inline(text) {
  const out = [];
  const re = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|(https?:\/\/[^\s)]+)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1] !== undefined) out.push(el("strong", {}, inline(m[1])));
    else if (m[2] !== undefined) out.push(el("code", {}, m[2]));
    else if (m[3] !== undefined) out.push(el("a", { href: m[4], target: "_blank", rel: "noopener noreferrer" }, m[3]));
    else out.push(el("a", { href: m[5], target: "_blank", rel: "noopener noreferrer" }, m[5]));
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}
function renderMd(src) {
  const box = el("div", { class: "md" });
  const lines = src.replace(/<!--[\s\S]*?-->/g, "").replace(/\r\n/g, "\n").split("\n");
  let para = [], list = null, item = null;
  const flushPara = () => { if (para.length) box.append(el("p", {}, inline(para.join("\n")))); para = []; };
  const flushList = () => { list = null; item = null; };
  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    let m;
    if (!line.trim()) { flushPara(); flushList(); continue; }
    if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
      flushPara(); flushList(); box.append(el("h" + m[1].length, {}, inline(m[2]))); continue;
    }
    if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
      flushPara();
      if (!list) { list = el("ul"); box.append(list); }
      item = el("li", {}, inline(m[1])); list.append(item); continue;
    }
    if (item && /^\s+\S/.test(line)) { item.append(" ", ...inline(line.trim())); continue; }
    flushList(); para.push(line.trim());
  }
  flushPara();
  if (!box.childNodes.length) box.append(el("p", { class: "empty" }, "Empty."));
  return box;
}
