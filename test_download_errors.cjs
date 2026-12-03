"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const app = readFileSync(join(__dirname, "static", "app.js"), "utf8");

function workspace(fetch) {
  const nodes = new Map();
  function node() {
    return {
      dataset: {}, events: {}, children: [], isConnected: true, classList: {toggle() {}, remove() {}, add() {}},
      addEventListener(type, listener) { this.events[type] = listener; },
      click() { this.clicked = true; },
      append(...children) { this.children.push(...children); },
      replaceChildren(...children) { this.children = children; },
      setAttribute() {}, removeAttribute() {}
    };
  }
  const document = {
    documentElement: {},
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, node());
      return nodes.get(id);
    },
    createElement: node,
    querySelectorAll(selector) {
      return selector === "[data-message]" ? [...nodes.values()].filter(el => el.dataset.message) : [];
    }
  };
  const context = vm.createContext({
    document, fetch, window: {addEventListener() {}}, location: {href: "http://localhost/"},
    AbortController, TextDecoder, TextEncoder, URL, setTimeout
  });
  vm.runInContext(app, context);
  vm.runInContext(readFileSync(join(__dirname, "static", "caption-tools.js"), "utf8"), context);
  return {context, element: document.getElementById.bind(document)};
}

function localSubtitleFile(name, text) {
  const bytes = new TextEncoder().encode(text);
  return {name, size: bytes.byteLength, arrayBuffer: async () => bytes.buffer};
}

test("a blocked original and a successfully translated file have distinct bilingual statuses", () => {
  const {context} = workspace();
  const originalBlocked = () => context.messageText("upstream_status", [429, 17, "originalSubtitle"], "prepareStage");
  assert.match(originalBlocked(), /英语原字幕.*429.*17 秒/);
  assert.doesNotMatch(originalBlocked(), /改用原始字幕/);
  assert.match(context.messageText("nativeReadyTranslated", ["nl"]), /荷兰语.*本机翻译/);
  vm.runInContext('language = "en"', context);
  assert.match(originalBlocked(), /original English captions.*429.*17 seconds/);
  assert.match(context.messageText("nativeReadyTranslated", ["zh-Hans"]), /Chinese \(Simplified\).*translated/i);
});

test("source scan errors identify the stage, deduplicate the same HTTP result and translate", () => {
  const {context, element} = workspace();
  vm.runInContext(`reports = [{index:1, host:"example.test", count:0, issues:[
    {error:"upstream_status", detail:403}, {error:"upstream_status", detail:403}
  ]}]; renderReports();`, context);
  const list = element("link-report-list");
  assert.equal(list.children.length, 1);
  assert.match(list.children[0].textContent, /example\.test · 查找素材 · .*HTTP 403.*公开访问/);
  element("language").events.click();
  assert.match(list.children[0].textContent, /Find media · .*HTTP 403.*publicly accessible/);
});

test("file preparation preserves upstream 429 and Retry-After even when the local service returns 502", async () => {
  const fetch = async (url, options = {}) => {
    if (String(url).startsWith("/api/prepare/")) return Response.json({ticket: "/api/prepared/q"});
    if (options.method === "POST") return Response.json({released:true});
    return Response.json({error:"upstream_status",detail:429,retryAfter:90}, {status:502});
  };
  const {context, element} = workspace(fetch);
  const target = element("download-status");
  let issue;
  try {
    await context.prepareExport({url:"/api/file/s/1?format=0"}, new AbortController().signal, () => {});
    assert.fail("Should report a failed ticket");
  } catch (error) { issue = error; }
  assert.equal(issue.stage, "prepareStage");
  context.showError(target, issue, "saveStage");
  assert.match(target.textContent, /准备文件 · .*HTTP 429.*90 秒/);
  element("language").events.click();
  assert.match(target.textContent, /Prepare file · .*HTTP 429.*90 seconds/);
  // A newer progress update must remove the earlier stage and retry hint.
  context.status(target, "folderFileSaved", ["file.mp4"]);
  assert.equal(target.dataset.stage, undefined);
  assert.match(target.textContent, /Saved.*file\.mp4/);
});

test("a subtitle source can stop a preparation without triggering another request or inventing a wait", async () => {
  const calls = [];
  const {context, element} = workspace(async (url, options = {}) => {
    if (String(url).startsWith("/api/prepare/")) {
      calls.push(JSON.parse(options.body));
      return Response.json({ticket: "/api/prepared/q"});
    }
    if (options.method === "POST") return Response.json({released: true});
    return Response.json({error: "upstream_status", detail: 429, sourceStage: "subtitle"}, {status: 502});
  });
  const target = element("download-status");
  const report = () => assert.fail("A terminal response should not show a countdown");
  await assert.rejects(context.prepareExport({url: "/api/file/s/1?format=2", subtitle: 7}, new AbortController().signal, report), issue => {
    assert.equal(issue.sourceStage, "subtitle");
    context.showError(target, issue);
    assert.match(target.textContent, /字幕请求.*不合并字幕/);
    assert.doesNotMatch(target.textContent, /秒|自动重试/);
    element("language").events.click();
    assert.match(target.textContent, /requests for subtitles.*No embedded subtitles/);
    assert.doesNotMatch(target.textContent, /seconds/);
    return true;
  });
  assert.deepEqual(calls, [{format: 2, subtitle: 7}]);
});

test("subtitle rejection offers deliberate alternatives at the original video quality", () => {
  const {context, element} = workspace();
  const row = element("download-row");
  const requests = [];
  context.queueBrowserDownloads = files => requests.push(...files.map(({url, index, subtitle}) => ({url, index, subtitle})));
  context.addCaptionDownloadActions({row, actions: row, subtitle: 3, index: 9, url: "/api/file/token/0?format=9",
    originalSubtitle: {id: 8, language: "en-orig", automatic: true, originalAutomatic: true}},
  {error: "upstream_status", detail: 429, sourceStage: "subtitle"});
  assert.deepEqual(requests, []);
  assert.equal(row.children.length, 4);
  assert.match(row.children[1].textContent, /改用英语.*下载/);
  assert.match(row.children[3].textContent, /仅下载视频和原声/);
  row.children[1].events.click();
  row.children[3].events.click();
  assert.deepEqual(requests, [
    {url: "/api/file/token/0?format=9", index: 9, subtitle: 8},
    {url: "/api/file/token/0?format=9", index: 9, subtitle: undefined},
  ]);
});

test("a local subtitle is only requested after a file is selected, keeping the failed job's format", async () => {
  const requests = [];
  const {context, element} = workspace(async (url, options) => {
    if (options?.method === "POST") {
      requests.push([url, JSON.parse(options.body)]);
      return Response.json({ticket: "/api/prepared/local"});
    }
    return Response.json({state: "ready"});
  });
  const row = element("download-row");
  const snapshot = {row, actions: row, message: element("download-status"), subtitle: 3, index: 9,
    localCaptionImport: true, url: "/api/file/original-scan/0?format=9", rules: {folder: "saved"}};
  let imported;
  context.queueBrowserDownloads = files => { [imported] = files; };
  context.addCaptionDownloadActions(snapshot, {error: "upstream_status", detail: 429, sourceStage: "subtitle"});
  const button = row.children.at(-2), picker = row.children.at(-1);
  assert.equal(button.textContent, "导入本机字幕（SRT / VTT）");
  assert.equal(picker.accept, ".srt,.vtt");
  assert.equal(picker.clicked, undefined);
  assert.deepEqual(requests, []);
  button.events.click();
  assert.equal(picker.clicked, true);
  picker.files = [localSubtitleFile("字幕.srt", "1\r\n00:00:02,000 --> 00:00:04,000\r\n<b>你好</b> & 再见\r\n")];
  await picker.events.change();
  assert.equal(snapshot.subtitle, 3);
  assert.equal(imported.subtitle, undefined);
  assert.equal(imported.index, 9);
  assert.equal(imported.rules, snapshot.rules);
  assert.equal(imported.localCaption, "WEBVTT\n\n00:00:02.000 --> 00:00:04.000\n你好 &amp; 再见\n\n");
  await context.prepareExport(imported, new AbortController().signal, () => {});
  assert.deepEqual(requests, [["/api/prepare/original-scan/0", {format: 9, localCaption: imported.localCaption}]]);
});

test("the import action rejects an invalid local subtitle and leaves the action usable", async () => {
  const {context, element} = workspace();
  const row = element("download-row"), message = element("download-status");
  context.queueBrowserDownloads = () => assert.fail("An invalid caption must not start another download");
  context.addCaptionDownloadActions({row, actions: row, message, subtitle: 3, localCaptionImport: true},
    {error: "upstream_status", detail: 429, sourceStage: "subtitle"});
  const button = row.children.at(-2), picker = row.children.at(-1);
  picker.files = [localSubtitleFile("broken.srt", "no caption timing")];
  await picker.events.change();
  assert.equal(message.dataset.message, "captionInvalid");
  assert.equal(button.disabled, false);
  picker.files = [{name: "large.vtt", size: 2 * 1024 * 1024 + 1,
    arrayBuffer: async () => assert.fail("A large caption must not be read")}];
  await picker.events.change();
  assert.equal(message.dataset.message, "captionTooLarge");
  assert.equal(button.disabled, false);
});

test("normalizing a caption cannot expand its upload beyond the size limit", async () => {
  const {context} = workspace();
  const cues = "00:00:00.000 --> 00:00:01.000\n" + "&".repeat(30_000) + "\n\n";
  const file = localSubtitleFile("large.vtt", "WEBVTT\n\n" + cues.repeat(15));
  assert.ok(file.size < 2 * 1024 * 1024);
  await assert.rejects(context.readLocalCaption(file), {error: "captionTooLarge"});
});

test("local-caption jobs do not block plain video or overwrite another local-caption job", () => {
  const {context, element} = workspace();
  const record = {url: "/api/file/token/0?format=9", item: {name: "Clip"}};
  context.runBrowserQueue = () => {};
  context.queueBrowserDownloads([record, {...record, localCaption: "One"}, {...record, localCaption: "Two"}]);
  assert.equal(element("browser-downloads").children.length, 3);
  assert.equal(vm.runInContext("new Set(browserQueue.map(job => job.key)).size", context), 3);
});

test("an alternative original caption is available when the selected track is already a source caption", () => {
  const {context} = workspace();
  const [snapshot] = vm.runInContext(`
    const item = {id:0, kind:"video", subtitleIds:[3, 4], variants:[{subtitleFormat:"MP4"}]};
    results = {items:[item, {id:3, kind:"subtitle", language:"en", translated:false},
      {id:4, kind:"subtitle", language:"en", originalAutomatic:true, translated:false, automatic:true}],
      embeddedSubtitles:true, ffmpeg:true, localCaptionImport:true};
    chosenSubtitles.set(0, 3);
    snapshotExports([{item, index:0, url:"/api/file/token/0?format=0"}]);
  `, context);
  assert.equal(snapshot.subtitle, 3);
  assert.equal(snapshot.originalSubtitle.id, 4);
  assert.equal(snapshot.localCaptionImport, true);
});

test("an HTML service failure keeps its HTTP status and is distinct from a source-site error", async () => {
  const {context, element} = workspace(async () => new Response("<h1>Gateway timeout</h1>",{status:504}));
  let issue;
  try { await context.request("/api/collect", {urls:["https://example.test/"]}); }
  catch (error) { issue = error; }
  const target = element("scan-status");
  context.showError(target, issue, "collectStage");
  assert.match(target.textContent, /查找素材 · 下载器服务返回 HTTP 504/);
  assert.doesNotMatch(target.textContent, /来源服务|Gateway timeout/);
});

test("a folder write error stays a device save error and ZIP preserves the underlying preparation error", () => {
  const {context, element} = workspace();
  const target = element("folder-status");
  const key = context.folderSaveError({name:"QuotaExceededError"});
  context.status(target, key, [], true, "saveStage");
  assert.match(target.textContent, /保存文件 · .*磁盘/);
  context.showError(target, {error:"archive_empty",detail:{error:"upstream_status",detail:410}}, "packStage");
  assert.match(target.textContent, /准备文件 · .*HTTP 410.*最新/);
});
