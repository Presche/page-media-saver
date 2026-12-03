"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const app = readFileSync(join(__dirname, "static", "app.js"), "utf8");

function node() {
  return {
    children: [], dataset: {}, events: {},
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(event, handler) { this.events[event] = handler; },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    click() {}, removeAttribute() {}, setAttribute() {}, querySelectorAll() { return []; },
  };
}

function setup(fetch, prepareDownload) {
  const nodes = new Map();
  const document = {
    createElement: node, querySelectorAll: () => [],
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, node());
      return nodes.get(id);
    },
  };
  const files = new Map();
  const folder = {
    async getFileHandle(name, { create } = {}) {
      if (!files.has(name)) {
        if (!create) throw new DOMException("Missing", "NotFoundError");
        files.set(name, new Uint8Array());
      }
      return {
        name, async getFile() { return { size: files.get(name).length }; },
        async createWritable() {
          let staged = [];
          return {
            async write(data) {
              staged.push(...(data instanceof Blob ? new Uint8Array(await data.arrayBuffer()) : data));
            },
            async truncate() { staged = []; },
            async seek(position) { assert.equal(position, 0); },
            async close() { files.set(name, Uint8Array.from(staged)); }, async abort() {},
          };
        },
      };
    },
    async removeEntry(name) { files.delete(name); },
  };
  const window = { addEventListener() {}, showDirectoryPicker: async () => folder };
  const globals = { document, window, Blob, DOMException, AbortController, performance, setTimeout, clearTimeout, fetch };
  const js = vm.createContext(globals);
  vm.runInContext(app, js);
  js.prepareDownload = prepareDownload;
  function select(names, scan = "selection", quality = 0) {
    js.items = names.map((name, id) => ({ id, name, kind: "video", variants: [
      { height: 360, format: "MP4" }, { height: 2160, format: "MKV" },
    ] }));
    js.scan = scan;
    js.quality = quality;
    vm.runInContext("results = { scan, preparedDownloads: true, ffmpeg: true, maxBatch: 20, items }; selected.clear(); chosenFormats.clear(); for (const item of items) { selected.add(item.id); chosenFormats.set(item.id, quality); }", js);
  }
  function start(names, scan, quality) {
    select(names, scan, quality);
    return document.getElementById("save-folder").events.click();
  }
  return { start, select, files, folder, window, element: document.getElementById.bind(document) };
}

function readyTicket(url) { return { url, release: async () => {} }; }

function media(name, data, headers = {}) {
  return new Response(Uint8Array.from(data), {
    headers: { "Content-Disposition": 'attachment; filename="' + name + '"', "Content-Length": String(data.length), ...headers },
    status: headers["Content-Range"] ? 206 : 200,
  });
}

async function waitFor(predicate) {
  for (let attempt = 0; attempt < 200; attempt++) {
    if (predicate()) return;
    await new Promise(resolve => setTimeout(resolve, 5));
  }
  assert.fail("Timed out waiting for folder transfer");
}

test("commits fast files first, protects colliding names, and limits concurrent file preparations", async () => {
  const pending = new Map();
  const ui = setup(async url => media("same.mp4", [Number(url)]), async path => {
    const id = path.match(/\/(\d+)\?/)[1];
    await new Promise(resolve => pending.set(id, resolve));
    return readyTicket(id);
  });
  ui.files.set("same.mp4", Uint8Array.of(255));
  const completion = ui.start(["slow", "fast", "fast again", "queued"]);
  await waitFor(() => pending.size === 3);
  assert.equal(pending.has("3"), false);
  pending.get("1")();
  pending.get("2")();
  await waitFor(() => pending.has("3") && [...ui.files.values()].filter(bytes => bytes.length).length === 3);
  const states = ui.element("folder-files").children.map(row => row.children[1].dataset.message);
  assert.equal(states[0], "folderPreparing");
  assert.deepEqual(states.slice(1, 3), ["folderFileSaved", "folderFileSaved"]);
  assert.deepEqual(ui.files.get("same.mp4"), Uint8Array.of(255));
  pending.get("3")();
  pending.get("0")();
  await completion;
  assert.deepEqual([...ui.files.values()].map(bytes => bytes[0]).sort((a, b) => a-b), [0, 1, 2, 3, 255]);
  assert.equal(ui.element("folder-status").dataset.message, "folderDone");
});

test("resumes a truncated local delivery from the committed offset using the same ticket", async () => {
  const ranges = [];
  let prepares = 0;
  const ui = setup(async (url, { headers }) => {
    assert.equal(url, "ticket");
    ranges.push(headers.Range || "");
    if (ranges.length === 1) return media("video.mkv", [1, 2], { "Content-Length": "4" });
    return media("video.mkv", [3, 4], { "Content-Range": "bytes 2-3/4" });
  }, async () => { prepares++; return readyTicket("ticket"); });
  await ui.start(["video"]);
  assert.equal(prepares, 1);
  assert.deepEqual(ranges, ["", "bytes=2-"]);
  assert.deepEqual(ui.files.get("video.mkv"), Uint8Array.of(1, 2, 3, 4));
});

test("a corrupt resume response aborts the unfinished file without overwriting an existing one", async () => {
  const ui = setup(async (url, { headers }) => headers.Range
    ? media("video.mkv", [2, 3, 4], { "Content-Range": "bytes 1-3/4" })
    : media("video.mkv", [1, 2], { "Content-Length": "4" }), async () => readyTicket("ticket"));
  ui.files.set("video.mkv", Uint8Array.of(99));
  await ui.start(["video"]);
  assert.deepEqual([...ui.files.keys()], ["video.mkv"]);
  assert.deepEqual(ui.files.get("video.mkv"), Uint8Array.of(99));
  assert.equal(ui.element("folder-files").children[0].children[1].dataset.message, "folderInterrupted");
});

test("retains completed files on cancel and never starts queued files", async () => {
  const started = new Set();
  const ui = setup(async url => media("saved.mp4", [1]), async (path, signal) => {
    const id = path.match(/\/(\d+)\?/)[1];
    started.add(id);
    if (id !== "1") await new Promise((resolve, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    });
    return readyTicket(id);
  });
  const completion = ui.start(["slow", "fast", "slow", "pending", "queued"]);
  await waitFor(() => started.size === 4 && ui.files.get("saved.mp4")?.length === 1);
  ui.element("cancel-folder").events.click();
  await completion;
  assert.equal(started.has("4"), false);
  assert.deepEqual(ui.files.get("saved.mp4"), Uint8Array.of(1));
  assert.deepEqual(JSON.parse(ui.element("folder-status").dataset.arguments), [1]);
  assert.equal(ui.element("folder-status").dataset.message, "folderCancelled");
});

test("a failed file keeps its reason and does not prevent the remaining files from being written", async () => {
  const ui = setup(async url => media(url + ".mp4", [7]), async path => {
    const id = path.match(/\/(\d+)\?/)[1];
    if (id === "0") throw { error: "upstream_status", detail: 410 };
    return readyTicket(id);
  });
  await ui.start(["bad", "ok"]);
  const [bad, good] = ui.element("folder-files").children.map(row => row.children[1]);
  assert.equal(bad.dataset.message, "upstream_status");
  assert.deepEqual(JSON.parse(bad.dataset.arguments), [410]);
  assert.equal(good.dataset.message, "folderFileSaved");
  assert.equal(ui.element("folder-status").dataset.message, "folderPartial");
  assert.deepEqual(ui.files.get("1.mp4"), Uint8Array.of(7));
});

test("retry uses only failed items and their original quality and folder after a new scan", async () => {
  const requests = [];
  let pickCount = 0;
  let failing = true;
  const ui = setup(async id => media(id + ".mp4", [5]), async path => {
    requests.push(path);
    const id = path.match(/\/(\d+)\?/)[1];
    if (id === "1" && failing) throw { error: "source_timeout" };
    return readyTicket(id);
  });
  ui.window.showDirectoryPicker = async () => { pickCount++; return ui.folder; };
  ui.folder.queryPermission = async () => "granted";
  await ui.start(["good", "flaky"], "original", 1);
  assert.equal(ui.element("retry-folder").hidden, false);
  const failedRow = ui.element("folder-files").children[1];
  assert.equal(failedRow.children[0].textContent, "2160p · MKV · flaky");
  ui.select(["unrelated"], "subsequent", 0);
  await ui.element("retry-folder").events.click();
  assert.equal(ui.element("retry-folder").hidden, false);
  failing = false;
  await ui.element("retry-folder").events.click();
  assert.equal(failedRow.children[0].textContent, "2160p · MKV · flaky");
  assert.equal(failedRow.children[1].dataset.message, "folderFileSaved");
  assert.deepEqual(requests, ["/api/file/original/0?format=1", ...Array(3).fill("/api/file/original/1?format=1")]);
  assert.equal(pickCount, 1);
  assert.deepEqual([...ui.files.keys()].sort(), ["0.mp4", "1.mp4"]);
  assert.equal(ui.element("retry-folder").hidden, true);
  assert.deepEqual(JSON.parse(ui.element("folder-status").dataset.arguments), [1, 2]);
});

test("browser rows retain the requested format through readiness and failure", async () => {
  const requests = [];
  let resume;
  const pending = new Promise(resolve => { resume = resolve; });
  const ui = setup(async () => { assert.fail("Browser transfers use the prepared link"); }, async path => {
    requests.push(path);
    await pending;
    if (path.includes("/1?")) throw {error: "unsupported_media"};
    return {...readyTicket("/api/download/file.mkv"), name: "file.mkv"};
  });
  ui.select(["ready", "failed"], "original", 1);
  ui.element("download-selected").events.click();
  const [ready, failed] = ui.element("browser-downloads").children;
  ui.select(["unrelated"], "subsequent", 0);
  resume();
  await waitFor(() => ready.children[1].dataset.message === "nativeReady"
    && failed.children[1].dataset.message === "unsupported_media");
  assert.deepEqual(requests, ["/api/file/original/0?format=1", "/api/file/original/1?format=1"]);
  assert.equal(ready.children[0].textContent, "2160p · MKV · ready");
  assert.equal(failed.children[0].textContent, "2160p · MKV · failed");
});

test("revoked folder permissions allow re-selecting on retry and cancelling the picker keeps failures retryable", async () => {
  let attempts = 0;
  const ui = setup(async () => media("ok.mp4", [5]), async () => {
    if (!attempts++) throw { error: "source_timeout" };
    return readyTicket("url");
  });
  await ui.start(["flaky"]);
  ui.folder.queryPermission = async () => "denied";
  ui.window.showDirectoryPicker = async () => { throw new DOMException("Cancelled", "AbortError"); };
  await ui.element("retry-folder").events.click();
  assert.equal(attempts, 1);
  assert.equal(ui.element("retry-folder").hidden, false);
  assert.equal(ui.element("retry-folder").dataset.text, "retryChooseFolder");
  ui.window.showDirectoryPicker = async () => ui.folder;
  await ui.element("retry-folder").events.click();
  assert.equal(attempts, 2);
  assert.deepEqual(ui.files.get("ok.mp4"), Uint8Array.of(5));
  assert.equal(ui.element("retry-folder").hidden, true);
});
