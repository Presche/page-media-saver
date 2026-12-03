"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const home = readFileSync(join(__dirname, "static", "index.html"), "utf8");
const html = readFileSync(join(__dirname, "static", "compatibility.html"), "utf8");
const script = readFileSync(join(__dirname, "static", "compatibility.js"), "utf8");

function element() {
  return {
    dataset: {}, children: [], hidden: false,
    replaceChildren(...children) { this.children = children; },
    append(...children) { this.children.push(...children); },
    setAttribute(key, value) { this[key] = value; },
    addEventListener(type, callback) { this[type] = callback; }
  };
}

function openPanel() {
  const filters = ["all", "verified", "failed"].map(outcome => {
    const button = element();
    button.dataset.outcome = outcome;
    return button;
  });
  const body = element();
  body.rows = body.children;
  const search = Object.assign(element(), {value: ""});
  const count = element();
  const table = element();
  const language = element();
  const panel = {querySelectorAll: () => filters};
  const nodes = {"platform-checks": panel, "compat-samples": body, "compat-search": search,
    "compat-table": table, "compat-count": count, language};
  const document = {
    documentElement: {lang: "zh-CN"},
    getElementById: id => nodes[id],
    createElement: element
  };
  vm.runInNewContext(script, {document});
  return {body, filters, search, count, table, language, document};
}

test("the workspace has only a link to the standalone platform test page", () => {
  assert.match(home, /<footer[^>]*>\s*<a href="\/compatibility">/);
  assert.doesNotMatch(home, /platform-checks|compat-samples|compatibility\.js|data-example/);
  assert.match(html, /scope="col"[\s\S]+id="compat-samples"/);
  assert.match(html, /<input type="search" id="compat-search"/);
  assert.match(html, /<script src="\/compatibility\.js" defer><\/script>/);
  assert.doesNotMatch(html, /<script src="\/app\.js"/);
});

test("filtering keeps observed outcomes separate by media type, version and language", () => {
  const {body, filters} = openPanel();
  const allRows = body.rows.length;
  filters[1].click();
  const passed = body.rows.filter(r => !r.hidden);
  const platforms = new Set(passed.map(row => row.children[0].textContent));
  for (const name of ["Instagram", "X", "Wikimedia Commons", "MDN", "Apple Developer", "Freesound", "GitHub", "Blender", "YouTube"]) {
    assert.ok(platforms.has(name), name);
  }
  for (const row of passed) {
    assert.equal(row.dataset.result, "verified");
    const meta = row.children[0].children[0].children;
    assert.equal(meta.length, 2);
    assert.equal(meta[1].lang, "en");
    assert.match(meta[1].textContent, /^(Image|Video|Gallery|Direct video|Video page|Audio|Captions|File|Video stream) · v0\.5$/);
  }
  assert.equal(filters[1]["aria-pressed"], "true");
  filters[2].click();
  const incomplete = body.rows.filter(r => !r.hidden);
  assert.ok(incomplete.length > 0);
  assert.ok(incomplete.every(row => row.dataset.result !== "verified"));
  filters[0].click();
  assert.equal(body.rows.filter(r => !r.hidden).length, allRows);
  assert.equal(filters[1]["aria-pressed"], "false");
});

test("platform rows distinguish verified original videos, share previews and source errors", () => {
  const {body} = openPanel();
  function summary(site, type, outcome) {
    const matches = body.rows.filter(row => row.children[0].textContent === site &&
      row.children[0].children[0].children[1].textContent === type + " · v0.5" &&
      row.dataset.result === outcome);
    assert.equal(matches.length, 1, site + " " + type + " " + outcome);
    const [, zh, en] = matches[0].children[1].children;
    assert.ok(zh.textContent.length > 0);
    return en.textContent;
  }
  assert.match(summary("X", "Video", "verified"), /720p MP4.*H\.264.*AAC.*7,761,912/);
  assert.match(summary("X", "Video", "unavailable"), /video card.*amp\.twimg\.com.*HTTP 500/);
  assert.match(summary("Instagram", "Video", "verified"), /720 × 1280 MP4.*VP9.*AAC.*9,716,418/);
  assert.match(summary("Instagram", "Image", "verified"), /share preview.*384 × 384 JPEG.*15,379.*HTTP 401/);
  assert.match(summary("XVideos", "Video", "unavailable"), /page loaded.*no downloadable video formats/);
  assert.match(summary("XVideos", "Gallery", "unavailable"), /HTTP 404/);
  assert.match(summary("Pornhub", "Video", "unavailable"), /HTTP 410.*MP4.*HTTP 404/);
  assert.match(summary("Pornhub", "Gallery", "unavailable"), /HTTP 404 and 410/);
});

test("search combines platform, media and error matching with the outcome filter", () => {
  const {body, filters, search, count, table} = openPanel();
  const visible = () => body.rows.filter(row => !row.hidden);
  search.value = "INSTAGRAM 图片 ４０１";
  search.input();
  assert.equal(visible().length, 1);
  assert.equal(visible()[0].children[0].textContent, "Instagram");
  assert.equal(count.children[1].textContent, "1 entry");
  filters[2].click();
  assert.equal(visible().length, 0);
  assert.equal(table.hidden, true);
  assert.match(count.children[0].textContent, /没有匹配/);
  search.value = "404 gallery";
  search.input();
  assert.equal(table.hidden, false);
  assert.deepEqual(visible().map(row => row.children[0].textContent), ["XVideos", "Pornhub"]);
  search.value = "";
  search.input();
  assert.ok(visible().length > 2);
  assert.equal(filters[2]["aria-pressed"], "true");
});

test("the report switches language without clearing a search", () => {
  const {body, search, language, document} = openPanel();
  search.value = "bilibili";
  search.input();
  language.click();
  assert.equal(document.documentElement.lang, "en");
  assert.match(search.placeholder, /YouTube/);
  assert.equal(language.lang, "zh-CN");
  assert.equal(search.value, "bilibili");
  assert.deepEqual(body.rows.filter(row => !row.hidden).map(row => row.children[0].textContent), ["Bilibili"]);
  language.click();
  assert.equal(document.documentElement.lang, "zh-CN");
  assert.equal(language.textContent, "English");
});
