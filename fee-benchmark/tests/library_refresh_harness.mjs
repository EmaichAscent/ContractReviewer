/* Runs the real library upload script against a small DOM.
   Drag-and-drop and the file picker must refresh #library-count and #library-rows
   from a GET of the current library URL, without navigating away. */
import { readFileSync } from "node:fs";
import { createContext, runInContext } from "node:vm";
import { fileURLToPath } from "node:url";

const scriptPath = fileURLToPath(new URL("../feebench/static/upload.js", import.meta.url));
const scriptSource = readFileSync(scriptPath, "utf8");

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function decode(text) {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"');
}

class TextNode {
  constructor(doc, data) {
    this.nodeType = 3;
    this.data = String(data);
    this.children = [];
    this.parentNode = null;
    this.ownerDocument = doc;
  }

  get textContent() {
    return this.data;
  }

  clone(doc) {
    return doc.createTextNode(this.data);
  }
}

class El {
  constructor(doc, tag) {
    this.nodeType = 1;
    this.ownerDocument = doc;
    this.tagName = String(tag).toUpperCase();
    this.id = "";
    this.className = "";
    this.attrs = {};
    this.children = [];
    this.parentNode = null;
    this.hidden = false;
    this.value = "";
    this.href = "";
    this.files = [];
    this.listeners = {};
    this.classList = {
      add: (name) => this.setClass(name, true),
      remove: (name) => this.setClass(name, false),
      contains: (name) => this.className.split(/\s+/).includes(name),
    };
  }

  setClass(name, present) {
    const parts = new Set(this.className.split(/\s+/).filter(Boolean));
    if (present) parts.add(name);
    else parts.delete(name);
    this.className = [...parts].join(" ");
    this.attrs.class = this.className;
  }

  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name === "id") this.id = String(value);
    if (name === "class") this.className = String(value);
    if (name === "value") this.value = String(value);
    if (name === "href") this.href = String(value);
  }

  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
  }

  get textContent() {
    return this.children.map((child) => child.textContent).join("");
  }

  set textContent(value) {
    this.children = [];
    if (value !== "" && value != null) {
      this.appendChild(this.ownerDocument.createTextNode(String(value)));
    }
  }

  appendChild(child) {
    if (child.parentNode) {
      child.parentNode.children = child.parentNode.children.filter((item) => item !== child);
      child.parentNode = null;
    }
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  replaceWith(node) {
    const parent = this.parentNode;
    if (!parent) throw new Error("replaceWith on a detached node");
    if (node.parentNode) {
      node.parentNode.children = node.parentNode.children.filter((item) => item !== node);
      node.parentNode = null;
    }
    const index = parent.children.indexOf(this);
    node.parentNode = parent;
    parent.children.splice(index, 1, node);
    this.parentNode = null;
  }

  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }

  dispatchEvent(event) {
    for (const fn of this.listeners[event.type] || []) fn(event);
    return true;
  }

  matches(selector) {
    if (selector.startsWith("#")) return this.id === selector.slice(1);
    if (selector.startsWith(".")) return this.className.split(/\s+/).includes(selector.slice(1));
    if (selector === 'input[name="csrf_token"]') {
      return this.tagName === "INPUT" && this.attrs.name === "csrf_token";
    }
    return this.tagName === selector.toUpperCase();
  }

  querySelector(selector) {
    let found = null;
    for (const child of this.children) {
      walk(child, (el) => {
        if (!found && el.matches(selector)) found = el;
      });
    }
    return found;
  }

  clone(doc) {
    const copy = doc.createElement(this.tagName);
    for (const [key, value] of Object.entries(this.attrs)) copy.setAttribute(key, value);
    copy.hidden = this.hidden;
    copy.value = this.value;
    copy.href = this.href;
    for (const child of this.children) copy.appendChild(child.clone(doc));
    return copy;
  }
}

function walk(node, visit) {
  if (!node || node.nodeType === 3) return;
  visit(node);
  for (const child of node.children) walk(child, visit);
}

class FakeDocument {
  constructor() {
    this.body = new El(this, "body");
    this.body.ownerDocument = this;
  }

  createElement(tag) {
    return new El(this, tag);
  }

  createTextNode(text) {
    return new TextNode(this, text);
  }

  getElementById(id) {
    let found = null;
    walk(this.body, (el) => {
      if (!found && el.id === id) found = el;
    });
    return found;
  }

  importNode(node, deep) {
    if (!deep) throw new Error("importNode deep clone is required");
    return node.clone(this);
  }
}

function parseInto(html, parent) {
  const doc = parent.ownerDocument;
  const stack = [parent];
  const re = /<!--[\s\S]*?-->|<\/([A-Za-z0-9]+)>|<([A-Za-z0-9]+)([^>]*?)(\/?)>|([^<]+)/g;
  let match;
  while ((match = re.exec(html))) {
    if (match[0].startsWith("<!--")) continue;
    if (match[1]) {
      const closing = match[1].toUpperCase();
      while (stack.length > 1 && stack[stack.length - 1].tagName !== closing) stack.pop();
      if (stack.length > 1) stack.pop();
      continue;
    }
    if (match[2]) {
      const el = doc.createElement(match[2]);
      const attrRe = /([:@\w-]+)(?:\s*=\s*"([^"]*)")?/g;
      let attr;
      while ((attr = attrRe.exec(match[3] || ""))) el.setAttribute(attr[1], decode(attr[2] ?? ""));
      stack[stack.length - 1].appendChild(el);
      if (!match[4]) stack.push(el);
      continue;
    }
    if (match[5]) stack[stack.length - 1].appendChild(doc.createTextNode(decode(match[5])));
  }
}

function DOMParser() {}
DOMParser.prototype.parseFromString = function (html) {
  const doc = new FakeDocument();
  const inner = String(html)
    .replace(/<!doctype[^>]*>/ig, "")
    .replace(/^[\s\S]*?<body[^>]*>/i, "")
    .replace(/<\/body>[\s\S]*$/i, "");
  parseInto(inner, doc.body);
  return doc;
};

function fileLinks(doc) {
  const rows = doc.getElementById("library-rows");
  const names = [];
  walk(rows, (el) => {
    if (el.matches(".file-link")) names.push(el.textContent);
  });
  return names;
}

function buildDocument(files) {
  const doc = new FakeDocument();
  const form = doc.createElement("form");
  form.setAttribute("id", "upload-form");
  form.setAttribute("data-api", "/api/files");
  const token = doc.createElement("input");
  token.setAttribute("name", "csrf_token");
  token.value = "csrf-test";
  const drop = doc.createElement("div");
  drop.setAttribute("id", "dropzone");
  const input = doc.createElement("input");
  input.setAttribute("id", "file-input");
  input.files = [];
  form.appendChild(token);
  form.appendChild(drop);
  form.appendChild(input);
  const results = doc.createElement("div");
  results.setAttribute("id", "upload-results");
  results.hidden = true;
  const summary = doc.createElement("p");
  summary.setAttribute("id", "upload-summary");
  const table = doc.createElement("table");
  const tbody = doc.createElement("tbody");
  table.appendChild(tbody);
  results.appendChild(summary);
  results.appendChild(table);
  const count = doc.createElement("p");
  count.setAttribute("id", "library-count");
  count.setAttribute("class", "count");
  const span = doc.createElement("span");
  span.setAttribute("id", "match-count");
  span.textContent = String(files.length);
  count.appendChild(span);
  count.appendChild(doc.createTextNode(" " + (files.length === 1 ? "file" : "files")));
  const bulk = doc.createElement("form");
  bulk.setAttribute("id", "bulk-classify");
  const select = doc.createElement("select");
  select.setAttribute("id", "classification-choices");
  select.value = "agreement";
  bulk.appendChild(select);
  const rows = doc.createElement("div");
  rows.setAttribute("id", "library-rows");
  const rowTable = doc.createElement("table");
  const rowBody = doc.createElement("tbody");
  for (const file of files) {
    const tr = doc.createElement("tr");
    const td = doc.createElement("td");
    const link = doc.createElement("a");
    link.setAttribute("class", "file-link");
    link.setAttribute("href", "/files/" + file.id);
    link.textContent = file.name;
    td.appendChild(link);
    tr.appendChild(td);
    rowBody.appendChild(tr);
  }
  rowTable.appendChild(rowBody);
  rows.appendChild(rowTable);
  doc.body.appendChild(form);
  doc.body.appendChild(results);
  doc.body.appendChild(count);
  doc.body.appendChild(bulk);
  doc.body.appendChild(rows);
  return doc;
}

function renderListing(stored, url) {
  const query = new URL(url, "http://library.test").searchParams.get("q") || "";
  const rows = stored.filter((row) => row.name.toLowerCase().includes(query.toLowerCase())).slice().reverse();
  const noun = rows.length === 1 ? "file" : "files";
  const rendered = rows.map((row) =>
    `<tr data-file-id="${row.id}"><td><a class="file-link" href="/files/${row.id}">${row.name}</a></td></tr>`).join("");
  return `<!doctype html><html><body>
<p id="decoy">999-decoy</p>
<a class="file-link" href="/nope">should-not-appear.pdf</a>
<p class="count" id="library-count"><span id="match-count">${rows.length}</span> ${noun}</p>
<form id="bulk-classify"><select id="classification-choices"><option value="template">Template</option></select></form>
<div id="library-rows"><table><tbody>${rendered}</tbody></table></div>
</body></html>`;
}

function decide(stored, seq, name) {
  if (name === "empty-response.pdf") return { seq, data: {} };
  if (name.endsWith(".png")) {
    return {
      seq,
      data: {
        outcome: "refused", name, message: "File type not supported. Use PDF, .docx, .doc or .xlsx",
        file_id: null, duplicate_of_url: null, duplicate_of_name: null, duplicate_uploaded: null, status: null,
      },
    };
  }
  const existing = stored.find((row) => row.name === name);
  if (existing || name.startsWith("copy-")) {
    const original = existing || stored[0];
    return {
      seq,
      data: {
        outcome: "refused", name,
        message: `Duplicate of ${original.name}, uploaded Dec 18, 2026`,
        file_id: null, duplicate_of_url: `/files/${original.id}`,
        duplicate_of_name: original.name, duplicate_uploaded: "Dec 18, 2026", status: null,
      },
    };
  }
  const row = { id: seq + 1, name };
  stored.push(row);
  return {
    seq: row.id,
    data: {
      outcome: "stored", name, message: "Stored", file_id: row.id,
      duplicate_of_url: null, duplicate_of_name: null, duplicate_uploaded: null, status: "Uploaded",
    },
  };
}

function dispatch(el, type, extras) {
  const event = { type, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extras };
  el.dispatchEvent(event);
  return event;
}

async function settle() {
  for (let i = 0; i < 40; i += 1) {
    await Promise.resolve();
    await new Promise((resolve) => setImmediate(resolve));
  }
}

function boot({ initial, search }) {
  const stored = initial.map((row) => ({ ...row }));
  let seq = stored.reduce((max, row) => Math.max(max, row.id), 0);
  const calls = [];
  const doc = buildDocument(stored);
  const location = { pathname: "/library", search, href: "http://library.test/library" + search };
  const sandbox = {
    console,
    FormData,
    File,
    Blob,
    DOMParser,
    document: doc,
    fetch(url, opts = {}) {
      const method = (opts.method || "GET").toUpperCase();
      calls.push({ method, url, opts });
      if (method === "GET") {
        const html = renderListing(stored, url);
        return Promise.resolve({
          ok: true, status: 200,
          text: () => Promise.resolve(html),
          json: () => Promise.reject(new Error("not json")),
        });
      }
      const file = opts.body.get("file");
      if (file.name === "offline.pdf") return Promise.reject(new Error("network"));
      const decided = decide(stored, seq, file.name);
      seq = decided.seq;
      return Promise.resolve({
        ok: true, status: 200,
        json: () => Promise.resolve(decided.data),
        text: () => Promise.resolve(JSON.stringify(decided.data)),
      });
    },
  };
  sandbox.window = sandbox;
  Object.defineProperty(sandbox, "location", {
    configurable: true,
    enumerable: true,
    get() { return location; },
    set() { throw new Error("page navigated"); },
  });
  location.reload = () => { throw new Error("page reloaded"); };
  location.assign = () => { throw new Error("page navigated"); };
  createContext(sandbox);
  runInContext(scriptSource, sandbox);
  return { doc, calls, stored, location };
}

function assertListing(doc, names, count) {
  const noun = count === 1 ? "file" : "files";
  check(doc.getElementById("match-count").textContent === String(count),
    "count was " + doc.getElementById("match-count").textContent);
  check(doc.getElementById("library-count").textContent.trim() === count + " " + noun,
    "count line was " + JSON.stringify(doc.getElementById("library-count").textContent));
  check(JSON.stringify(fileLinks(doc)) === JSON.stringify(names),
    "links were " + JSON.stringify(fileLinks(doc)));
  check(!doc.body.textContent.includes("999-decoy"), "decoy listing leaked into the page");
  check(!doc.body.textContent.includes("should-not-appear.pdf"), "decoy file leaked into the page");
  check(doc.getElementById("upload-form"), "upload form was removed");
  check(doc.getElementById("classification-choices").value === "agreement",
    "bulk classification selection changed to " + doc.getElementById("classification-choices").value);
}

function assertPosts(calls, expectedGets) {
  const posts = calls.filter((call) => call.method === "POST");
  const gets = calls.filter((call) => call.method === "GET");
  check(gets.length === expectedGets, "GET count " + gets.length + " calls " + JSON.stringify(calls.map((c) => c.method)));
  for (const post of posts) {
    check(post.url === "/api/files", "posted to " + post.url);
    check(post.opts.headers["X-CSRFToken"] === "csrf-test", "missing csrf header");
    check(post.opts.headers.Accept === "application/json", "upload Accept header");
  }
  if (!posts.length) return;
  const firstGet = calls.findIndex((call) => call.method === "GET");
  const lastPost = calls.map((call) => call.method).lastIndexOf("POST");
  if (expectedGets) check(firstGet > lastPost, "listing refreshed before the batch finished");
  for (const get of gets) {
    check(get.opts.credentials === "same-origin", "GET credentials");
    check(get.opts.cache === "no-store", "GET cache");
    check(get.opts.headers.Accept === "text/html", "GET Accept header");
  }
}

async function dropFiles(doc, names) {
  const drop = doc.getElementById("dropzone");
  dispatch(drop, "dragover");
  check(drop.classList.contains("dragover"), "dropzone did not show dragover");
  const files = names.map((name) => new File(["%PDF-1.4"], name, { type: "application/pdf" }));
  const event = dispatch(drop, "drop", { dataTransfer: { files } });
  check(event.defaultPrevented, "drop did not prevent default");
  check(!drop.classList.contains("dragover"), "dragover class stuck");
  await settle();
}

async function pickFiles(doc, names) {
  const form = doc.getElementById("upload-form");
  const input = doc.getElementById("file-input");
  input.files = [];
  const empty = dispatch(form, "submit");
  check(!empty.defaultPrevented, "empty file picker should still submit");
  input.files = names.map((name) => new File(["%PDF-1.4"], name, { type: "application/pdf" }));
  input.value = "C:\\fake\\picked.pdf";
  const event = dispatch(form, "submit");
  check(event.defaultPrevented, "file picker submit was not handled");
  check(input.value === "", "file input was not cleared");
  await settle();
}

function selfTestDom() {
  const parser = new DOMParser();
  const html = renderListing([{ id: 1, name: "already.pdf" }, { id: 2, name: "kept.pdf" }], "/library");
  const parsed = parser.parseFromString(html, "text/html");
  check(parsed.getElementById("match-count").textContent === "2", "parser count");
  check(parsed.getElementById("decoy").textContent === "999-decoy", "parser decoy");
  const live = buildDocument([{ id: 1, name: "already.pdf" }]);
  live.getElementById("library-count").replaceWith(live.importNode(parsed.getElementById("library-count"), true));
  live.getElementById("library-rows").replaceWith(live.importNode(parsed.getElementById("library-rows"), true));
  check(live.getElementById("match-count").textContent === "2", "imported count");
  check(JSON.stringify(fileLinks(live)) === JSON.stringify(["kept.pdf", "already.pdf"]), "imported links");
  check(!live.body.textContent.includes("999-decoy"), "import copied the decoy");
}

const failures = [];

async function scenario(name, fn) {
  try {
    await fn();
    console.log("PASS " + name);
  } catch (error) {
    failures.push(name);
    console.error("FAIL " + name);
    console.error(error && error.stack ? error.stack : error);
  }
}

selfTestDom();

await scenario("drag-and-drop stores files and refreshes the list and count", async () => {
  const page = boot({ initial: [], search: "" });
  await dropFiles(page.doc, ["one.pdf", "two.docx"]);
  assertListing(page.doc, ["two.docx", "one.pdf"], 2);
  check(page.doc.getElementById("upload-summary").textContent === "2 selected: 2 stored, 0 refused",
    page.doc.getElementById("upload-summary").textContent);
  check(page.doc.getElementById("upload-results").hidden === false, "results stayed hidden");
  assertPosts(page.calls, 1);
  check(page.calls.filter((call) => call.method === "GET")[0].url === "/library", "refresh URL");
});

await scenario("file picker uses the same refresh", async () => {
  const page = boot({ initial: [{ id: 4, name: "already.pdf" }], search: "" });
  await pickFiles(page.doc, ["picked.pdf"]);
  assertListing(page.doc, ["picked.pdf", "already.pdf"], 2);
  check(page.doc.getElementById("upload-summary").textContent === "1 selected: 1 stored, 0 refused",
    page.doc.getElementById("upload-summary").textContent);
  assertPosts(page.calls, 1);
});

await scenario("mixed stored and refused batch refreshes once without duplicates", async () => {
  const page = boot({ initial: [{ id: 1, name: "already.pdf" }], search: "" });
  await dropFiles(page.doc, ["kept.pdf", "notes.png", "copy-already.pdf"]);
  assertListing(page.doc, ["kept.pdf", "already.pdf"], 2);
  const results = page.doc.getElementById("upload-results").textContent;
  check(results.includes("File type not supported. Use PDF, .docx, .doc or .xlsx"), results);
  check(results.includes("Duplicate of already.pdf, uploaded Dec 18, 2026"), results);
  check(results.includes("notes.png"), results);
  check(results.includes("copy-already.pdf"), results);
  check(!fileLinks(page.doc).includes("notes.png"), "refused file became a library row");
  check(!fileLinks(page.doc).includes("copy-already.pdf"), "duplicate became a library row");
  check(page.doc.getElementById("upload-summary").textContent === "3 selected: 1 stored, 2 refused",
    page.doc.getElementById("upload-summary").textContent);
  assertPosts(page.calls, 1);

  await dropFiles(page.doc, ["extra.pdf", "kept.pdf"]);
  assertListing(page.doc, ["extra.pdf", "kept.pdf", "already.pdf"], 3);
  const second = page.doc.getElementById("upload-results").textContent;
  check(second.includes("Duplicate of kept.pdf, uploaded Dec 18, 2026"), second);
  check(second.includes("extra.pdf"), second);
  check(fileLinks(page.doc).filter((name) => name === "kept.pdf").length === 1, "kept.pdf duplicated in the list");
  check(page.calls.filter((call) => call.method === "GET").length === 2, "second batch did not refresh");
  check(page.doc.getElementById("upload-summary").textContent === "2 selected: 1 stored, 1 refused",
    page.doc.getElementById("upload-summary").textContent);
});

await scenario("refused files keep their message and do not change the list", async () => {
  const page = boot({ initial: [{ id: 1, name: "already.pdf" }], search: "" });
  await dropFiles(page.doc, ["notes.png", "empty-response.pdf", "offline.pdf"]);
  assertListing(page.doc, ["already.pdf"], 1);
  const results = page.doc.getElementById("upload-results").textContent;
  check(results.includes("File type not supported. Use PDF, .docx, .doc or .xlsx"), results);
  check(results.includes("Upload failed. Try again."), results);
  check(page.doc.getElementById("upload-summary").textContent === "3 selected: 0 stored, 3 refused",
    page.doc.getElementById("upload-summary").textContent);
  assertPosts(page.calls, 0);
});

await scenario("refresh keeps the current search filter", async () => {
  const page = boot({ initial: [], search: "?q=kept" });
  await pickFiles(page.doc, ["kept.pdf", "other.pdf", "notes.png"]);
  assertListing(page.doc, ["kept.pdf"], 1);
  const results = page.doc.getElementById("upload-results").textContent;
  check(results.includes("other.pdf"), results);
  check(results.includes("notes.png"), results);
  check(results.includes("File type not supported"), results);
  check(!fileLinks(page.doc).includes("other.pdf"), "filter was ignored");
  check(!fileLinks(page.doc).includes("notes.png"), "refused file entered the filtered list");
  assertPosts(page.calls, 1);
  check(page.calls.filter((call) => call.method === "GET")[0].url === "/library?q=kept",
    page.calls.filter((call) => call.method === "GET")[0].url);
  check(page.doc.getElementById("upload-summary").textContent === "3 selected: 2 stored, 1 refused",
    page.doc.getElementById("upload-summary").textContent);
});

if (failures.length) {
  console.error(failures.length + " scenario(s) failed: " + failures.join(", "));
  process.exit(1);
}
console.log("all library refresh scenarios passed");
