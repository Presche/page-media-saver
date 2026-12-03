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
      dataset: {}, events: {}, children: [], classList: {toggle() {}, remove() {}, add() {}},
      addEventListener(type, listener) { this.events[type] = listener; },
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
    AbortController, URL, setTimeout
  });
  vm.runInContext(app, context);
  return {context, element: document.getElementById.bind(document)};
}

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
  context.addCaptionDownloadActions({row, subtitle: 3, index: 9, url: "/api/file/token/0?format=9",
    originalSubtitle: {id: 8, language: "en-orig", automatic: true, originalAutomatic: true}},
  {error: "upstream_status", detail: 429, sourceStage: "subtitle"});
  assert.deepEqual(requests, []);
  assert.match(row.children[1].textContent, /改用英语.*下载/);
  assert.match(row.children[3].textContent, /仅下载视频和原声/);
  row.children[1].events.click();
  row.children[3].events.click();
  assert.deepEqual(requests, [
    {url: "/api/file/token/0?format=9", index: 9, subtitle: 8},
    {url: "/api/file/token/0?format=9", index: 9, subtitle: undefined},
  ]);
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
