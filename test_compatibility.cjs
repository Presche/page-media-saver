"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "static", "index.html"), "utf8");
const script = readFileSync(join(__dirname, "static", "compatibility.js"), "utf8");

function element() {
  return {
    dataset: {}, children: [], hidden: false,
    focus() { this.focused = true; },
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
  const samples = ["video", "image"].map(example => Object.assign(element(), {dataset: {example}}));
  const field = Object.assign(element(), {value: "", maxLength: 65544});
  const feedback = element();
  const panel = {querySelectorAll: selector => selector === "[data-example]" ? samples : filters};
  const nodes = {"platform-checks": panel, "compat-samples": body, url: field, "compat-feedback": feedback};
  vm.runInNewContext(script, {readLinks: value => [...new Set(value.match(/https?:\/\/[^\s]+/g) || [])], document: {
    getElementById: id => nodes[id],
    createElement: element
  }});
  return {body, filters, samples, field, feedback};
}

test("platform disclosure is collapsed, labelled and uses a native summary", () => {
  assert.match(html, /<details class="compatibility" id="platform-checks">\s*<summary>/);
  assert.match(html, /scope="col"[\s\S]+id="compat-samples"/);
  assert.match(html, /<script src="\/compatibility\.js" defer><\/script>/);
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
  const galleries = incomplete.filter(r => r.children[0].textContent === "XVideos" || r.children[0].textContent === "Pornhub");
  assert.equal(galleries.length, 4);
  for (const row of galleries) {
    assert.match(row.children[0].children[0].children[1].textContent, /v0\.4/);
    assert.match(row.children[1].children[2].textContent, /403/);
  }
  filters[0].click();
  assert.equal(body.rows.filter(r => !r.hidden).length, allRows);
  assert.equal(filters[1]["aria-pressed"], "false");
});

test("sample buttons append each verified URL once without replacing pasted text", () => {
  const {samples, field, feedback} = openPanel();
  const original = "来自朋友的分享： https://example.org/one  ";
  field.value = original;
  samples[0].click();
  const video = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4";
  const picture = "https://commons.wikimedia.org/wiki/File:Example_image.png";
  assert.equal(field.value, original + "\n" + video);
  samples[0].click();
  assert.equal(field.value, original + "\n" + video);
  assert.match(feedback.children[1].textContent, /already/);
  samples[1].click();
  assert.equal(field.value, original + "\n" + video + "\n" + picture);
  assert.equal(field.focused, true);
  assert.match(feedback.children[0].textContent, /查找素材/);
});

test("sample insertion preserves all input when eight distinct links or the text limit are reached", () => {
  const {samples, field, feedback} = openPanel();
  const full = Array.from({length: 8}, (_, i) => "https://example.org/" + i).join("\n");
  field.value = full;
  samples[0].click();
  assert.equal(field.value, full);
  assert.match(feedback.children[1].textContent, /eight/);
  field.value = "Some shared text";
  field.maxLength = 18;
  samples[1].click();
  assert.equal(field.value, "Some shared text");
  assert.match(feedback.children[1].textContent, /full/);
});
