"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const ExportRules = require("./static/export-rules.js");

class Element {
  children = [];
  dataset = {};
  events = {};
  classList = { add() {}, remove() {}, toggle() {} };
  get lastElementChild() { return this.children.at(-1); }
  append(...children) {
    for (const child of children) if (child instanceof Element) child.parentElement = this;
    this.children.push(...children);
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  remove() { this.parentElement.children = this.parentElement.children.filter(child => child !== this); }
  querySelector(selector) {
    for (const child of this.children) {
      if (!(child instanceof Element)) continue;
      if (selector === "." + child.className) return child;
      const match = child.querySelector(selector);
      if (match) return match;
    }
    return null;
  }
  setAttribute(key, value) { this[key] = value; }
  removeAttribute(key) { delete this[key]; }
  addEventListener(type, callback) { this.events[type] = callback; }
}

function setup() {
  const nodes = new Map();
  const element = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const filters = ["all", "video", "subtitle"].map(type => {
    const filter = new Element();
    filter.dataset.filter = type;
    return filter;
  });
  const context = vm.createContext({
    document: {getElementById: element, createElement: () => new Element(),
      querySelectorAll: selector => selector === "[data-filter]" ? filters : []},
    window: new Element(), URL, AbortController, ExportRules, location: {href: "http://localhost/"},
  });
  vm.runInContext(readFileSync(join(__dirname, "static", "app.js"), "utf8"), context);
  const movie = {id: 1, kind: "video", name: "Film", subtitleIds: [], variants: [
    {format: "HLS", subtitleFormat: "MP4", subtitleStem: "Film".repeat(15), height: 1080}, {format: "OGV", height: 360},
  ]};
  const original = {id: 0, kind: "subtitle", name: "Film – English", language: "en-orig", automatic: true};
  const separate = {id: 2, kind: "subtitle", name: "Separate SRT", language: "fr"};
  const run = code => vm.runInContext(code, context);
  Object.assign(context, { movie, original, separate });
  run("results = {scan:'scan', ffmpeg:true, clipExport:false, embeddedSubtitles:true, maxBatch:20, items:[movie, original, separate]}");
  return {context, run, element, filters, movie};
}

test("linked subtitles move into the existing video card; the explicit subtitle view still shows every file", () => {
  const {run, element, filters, movie} = setup();
  const gallery = element("gallery");
  run("renderGallery()");
  const movieCard = gallery.children[0];
  const picker = movieCard.querySelector(".asset-subtitles");
  assert.equal(picker.hidden, true);
  assert.equal(gallery.children.length, 3);
  movie.subtitleIds.push(0);
  run("renderGallery(true)");
  assert.equal(gallery.children[0], movieCard);
  assert.equal(picker.hidden, false);
  const [none, originals] = picker.lastElementChild.children;
  assert.equal(none.textContent, "不合并字幕");
  assert.equal(originals.label, "原始字幕");
  assert.equal(originals.children[0].textContent, "英语 · 原始自动字幕");
  assert.equal(none.defaultSelected, true);
  assert.equal(picker.lastElementChild.value, "");
  assert.equal(filters[0].textContent, "全部 2");
  assert.equal(filters[2].textContent, "字幕 2");
  assert.deepEqual(gallery.children.map(card => card.dataset.assetId), [1, 2]);
  filters[2].events.click();
  assert.deepEqual(gallery.children.map(card => card.dataset.assetId), [0, 2]);
});

test("the subtitle menu groups actual translations and prioritizes Chinese and English", () => {
  const {context, run, element, movie} = setup();
  context.tracks = [
    {id: 3, language: "gaa", automatic: true, translated: true},
    {id: 4, language: "dz", automatic: true, translated: true},
    {id: 5, language: "fj", automatic: true, translated: true},
    {id: 6, language: "zh-Hans-en-nP7-2PuUl7o", automatic: true, translated: true, targetLanguage: "zh-Hans"},
    {id: 7, language: "en", automatic: true, translated: true},
    {id: 8, language: "nl", automatic: true, translated: false},
    {id: 9, language: "fr"},
    {id: 10, language: "fi-en-nP7-2PuUl7o", automatic: true},
  ].map(track => ({kind: "subtitle", name: "Film", ...track}));
  // Emulate a browser whose language database returns raw codes for rare languages.
  context.Intl = {DisplayNames: class { of(tag) { return tag; } }};
  movie.subtitleIds = [0, ...context.tracks.map(track => track.id)];
  run("results.items.push(...tracks); renderGallery()");
  const picker = element("gallery").children[0].querySelector(".asset-subtitles");
  const [none, originals, common, otherAutomatic, otherTranslated] = picker.lastElementChild.children;
  assert.equal(none.defaultSelected, true);
  assert.equal(picker.lastElementChild.value, "");
  assert.equal(originals.label, "原始字幕");
  assert.deepEqual(originals.children.map(option => option.value), ["0", "9"]);
  assert.equal(common.label, "常用语言 · 自动翻译");
  assert.deepEqual(common.children.map(option => option.value), ["6", "7"]);
  assert.equal(otherAutomatic.label, "其他自动字幕");
  assert.equal(otherAutomatic.children[0].textContent, "nl · 自动字幕");
  assert.equal(otherTranslated.label, "其他语言 · 自动翻译");
  assert.deepEqual(otherTranslated.children.map(option => option.textContent), [
    "加族语 · 来源自动翻译", "宗卡语 · 来源自动翻译", "斐济语 · 来源自动翻译", "fi · 来源自动翻译",
  ]);
});

test("download snapshots preserve subtitle ID zero and omit subtitles for unsupported formats", async () => {
  const {context, run, element, movie} = setup();
  movie.subtitleIds = [0];
  run("renderGallery()");
  const card = element("gallery").children[0];
  const choice = card.querySelector(".asset-subtitles").lastElementChild;
  const quality = card.querySelector(".quality");
  // A browser restoring a displayed select value must not attach a caption by default.
  choice.value = "0";
  run("selected.add(movie.id)");
  assert.equal(run("snapshotExports(selectedFiles())[0].subtitle"), undefined);
  run("renderGallery(true)");
  assert.equal(choice.value, "");
  choice.value = "0";
  choice.events.change();
  const [snapshot] = run("snapshotExports(selectedFiles())");
  assert.equal(snapshot.subtitle, 0);
  const tag = " - captions-en-orig";
  assert.equal(element("name-preview").textContent, "Film".repeat(15).slice(0, 60 - tag.length) + tag + ".mp4");
  quality.value = "1";
  quality.events.change();
  assert.equal(choice.disabled, true);
  assert.equal(run("snapshotExports(selectedFiles())[0].subtitle"), undefined);
  quality.value = "0";
  quality.events.change();
  assert.equal(choice.value, "0");

  const requests = [];
  context.request = async (path, body) => {
    requests.push([path, {...body}]);
    return new Response('{"ticket":"/api/prepared/ready"}');
  };
  context.fetch = async () => new Response('{"state":"ready","url":"/ready"}');
  const signal = new AbortController().signal;
  await context.prepareExport(snapshot, signal, () => {});
  await context.prepareExport({...snapshot, subtitle: undefined}, signal, () => {});
  assert.deepEqual(requests, [
    ["/api/prepare/scan/1", {format: 0, subtitle: 0}],
    ["/api/prepare/scan/1", {format: 0}],
  ]);
});
