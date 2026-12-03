"use strict";
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");

const source = readFileSync(join(__dirname, "static", "image-tools.js"), "utf8");
function load(options = {}) {
  const ctx = vm.createContext({Blob, DOMException, ...options});
  vm.runInContext(source, ctx);
  return ctx.ImageTools;
}

test("filters known image dimensions independently and leaves other media available", () => {
  const tools = load();
  assert.equal(tools.matchesSize({kind: "image", width: 800}, "800", ""), true);
  assert.equal(tools.matchesSize({kind: "image", width: 800}, 800, 100), false);
  assert.equal(tools.matchesSize({kind: "image", height: 100}, 0, 101), false);
  assert.equal(tools.matchesSize({kind: "image"}, 0, 0), true);
  assert.equal(tools.matchesSize({kind: "audio"}, 100, 100), true);
});

test("export preserves source bytes in original mode and replaces only the image extension", async () => {
  const tools = load();
  const original = new Blob(["data"], {type: "image/gif"});
  assert.equal(await tools.convert(original, "original"), original);
  assert.equal(tools.filename("猫.v2.GIF", "jpeg"), "猫.v2.jpg");
  assert.equal(tools.filename("frame.01", "image/webp"), "frame.01.webp");
  assert.equal(tools.filename("猫.GIF", "original"), "猫.GIF");
  await assert.rejects(tools.convert(original, "avif"), {error: "imageEncode"});
});

test("JPEG flattens transparency, retains dimensions, and discards an unsupported fallback encoding", async () => {
  let fills = 0, discarded = 0;
  let encoded = "image/jpeg";
  const canvas = {getContext() {
    return {fillRect(x, y, w, h) {
      assert.deepEqual([this.fillStyle, x, y, w, h], ["#ffffff", 0, 0, 800, 600]);
      fills++;
    }, drawImage() {}};
  }, toBlob(done, mime, quality) {
    assert.equal(quality, 0.92);
    assert.deepEqual([canvas.width, canvas.height], [800, 600]);
    done(new Blob(["encoded"], {type: encoded}));
  }};
  const bitmap = {width: 800, height: 600, close() {discarded++;}};
  const tools = load({createImageBitmap: async () => bitmap, document: {createElement: () => canvas}});
  const original = new Blob(["original"]);
  assert.equal((await tools.convert(original, "jpg")).type, "image/jpeg");
  assert.equal(fills, 1);
  assert.equal(canvas.width, 0);
  encoded = "image/png";
  await assert.rejects(tools.convert(original, "webp"), {error: "imageEncode"});
  assert.equal(discarded, 2);
  bitmap.width = 80000;
  await assert.rejects(tools.convert(original, "png"), {error: "imageTooLarge"});
  assert.equal(discarded, 3);
});

test("measures missing originals with limited concurrency and retains dimensions across failures", async () => {
  const pending = new Map(), loaded = [];
  let maximum = 0;
  class Image {
    set src(id) {
      loaded.push(id);
      pending.set(id, () => {
        pending.delete(id);
        if (id === 2) return this.onerror();
        this.naturalWidth = id * 100;
        this.naturalHeight = id * 200;
        this.onload();
      });
      maximum = Math.max(maximum, pending.size);
    }
    removeAttribute() {}
  }
  const tools = load({Image});
  const items = [1, 2, 3, 4, 5].map(id => ({id, kind: "image"}));
  items[0].width = 123;
  items[0].height = 234;
  items.push({kind: "video"});
  const result = tools.measureMissing(items, item => item.id);
  assert.deepEqual(loaded, [2, 3, 4]);
  pending.get(2)();
  await new Promise(resolve => setImmediate(resolve));
  for (const finish of [...pending.values()]) finish();
  assert.equal(await result, 3);
  assert.equal(maximum, 3);
  assert.equal(items[0].width, 123);
  assert.equal(items[1].width, undefined);
  assert.equal(items[4].height, 1000);
});

test("aborting pending work detaches the image and leaves data unchanged", async () => {
  let removed = 0;
  class Image {removeAttribute() {removed++;}}
  const tools = load({Image});
  const ctrl = new AbortController();
  const item = {kind: "image"};
  const pending = tools.measureMissing([item], () => "/pic.png", ctrl.signal);
  ctrl.abort();
  await assert.rejects(pending, {name: "AbortError"});
  assert.equal(removed, 1);
  assert.equal(item.width, undefined);
  await assert.rejects(tools.convert(new Blob(["x"]), "png", ctrl.signal), {name: "AbortError"});
});
