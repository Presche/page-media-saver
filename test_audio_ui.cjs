"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const { resolveObjectURL } = require("node:buffer");

class Element {
  children = [];
  dataset = {};
  events = {};
  classList = { toggle() {} };
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  add(option) { this.append(option); }
  addEventListener(type, handler) { this.events[type] = handler; }
  setAttribute(key, value) { this[key] = value; }
  removeAttribute(key) { delete this[key]; }
  load() {}
  focus() { this.focused = true; }
  scrollIntoView() {}
  click() { this.clicked = true; return this.events.click?.(); }
  pause() {}
  remove() { this.removed = true; }
  play() { this.playing = true; return Promise.resolve(); }
}

function setup() {
  const elements = new Map();
  const doc = { body: new Element(), createElement: () => new Element(), getElementById(id) {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  }, querySelectorAll: () => [] };
  const js = vm.createContext({ document: doc, window: new Element(), AbortController, URL, setInterval, clearInterval, location: { href: "http://localhost/" } });
  vm.runInContext(readFileSync(join(__dirname, "static", "app.js"), "utf8"), js);
  vm.runInContext("results = {scan:'scan',ffmpeg:false}", js);
  return js;
}

function setupDevicePanel() {
  const ui = setup();
  ui.document.documentElement = {lang: "en"};
  ui.Blob = Blob;
  ui.Option = class {
    constructor(label, value) { this.textContent = label; this.value = value; }
  };
  const create = ui.document.createElement;
  ui.document.createElement = tag => {
    const node = create(tag);
    if (tag === "select") {
      node.options = node.children;
      node.add = option => {
        if (!node.options.length) node.value = option.value;
        node.options.push(option);
      };
    }
    return node;
  };
  vm.runInContext(readFileSync(join(__dirname, "static", "device-tools.js"), "utf8"), ui);
  const el = id => ui.document.getElementById("device-" + id);
  function videoControls() {
    const [, player, range, link] = el("preview").children;
    Object.assign(player, {duration: 20, videoWidth: 2560, videoHeight: 1440});
    player.onloadedmetadata();
    const [start, end, mode] = range.children.map(label => label.children[1]);
    start.value = "3";
    end.value = "12";
    return {player, mode, link};
  }
  return {ui, el, videoControls};
}

test("web video in the device panel defaults to the FFmpeg export of the already prepared quality", async () => {
  const {ui, el, videoControls} = setupDevicePanel();
  const prepared = {ticket: "/api/prepared/hq", name: "film.webm", url: "/api/download/hq/film.webm", release() {}};
  ui.prepareDownload = async path => {
    assert.equal(path, "/api/file/scan/7?format=3");
    return prepared;
  };
  const requests = [];
  ui.request = async (path, payload, signal) => {
    requests.push({path, ...payload});
    assert.equal(signal.aborted, false);
    return new Response("encoded video", {headers: {"Content-Disposition": 'attachment; filename="film_3.000-12.000s.mp4"'}});
  };
  try {
    await ui.window.DeviceTools.open({kind: "video", name: "Film"}, "/api/file/scan/7?format=3", true);
    const {mode, link} = videoControls();
    assert.equal(mode.value, "ffmpeg");
    assert.match(el("status").textContent, /2560 × 1440.*encodes video/);
    await el("save").click();
    assert.deepEqual(requests, [{path: "/api/clip/hq", startMs: 3000, endMs: 12000, mode: "video"}]);
    assert.equal(link.download, "film_3.000-12.000s.mp4");
    assert.equal(await resolveObjectURL(link.href).text(), "encoded video");
  } finally {
    ui.window.events.pagehide();
  }
});

test("browser export follows video frames, keeps dimensions and requests a suitable bitrate without uploading a local file", async () => {
  const {ui, el, videoControls} = setupDevicePanel();
  const track = {stop() {}};
  const create = ui.document.createElement;
  let canvas, clock = 0, frame, cancelledFrame, recorderOptions;
  const intervals = new Set();
  Object.assign(ui, {
    performance: {now: () => clock},
    setInterval(callback) { intervals.add(callback); return callback; },
    clearInterval(callback) { intervals.delete(callback); },
    fetch() { assert.fail("Local export must not fetch"); },
    MediaStream: class {},
    MediaRecorder: class {
      static isTypeSupported() { return true; }
      constructor(_stream, options) { recorderOptions = options; }
      start() { this.state = "recording"; }
      stop() {
        this.state = "inactive";
        this.ondataavailable({data: new Blob(["browser video"])});
        this.onstop();
      }
    }
  });
  ui.window.MediaRecorder = ui.MediaRecorder;
  ui.window.AudioContext = class {
    close() { return Promise.resolve(); }
    resume() { return Promise.resolve(); }
    createMediaElementSource() { return {connect() {}, disconnect() {}}; }
    createMediaStreamDestination() { return {stream: {getAudioTracks: () => [track]}}; }
  };
  ui.document.createElement = tag => {
    const node = create(tag);
    if (tag === "canvas") {
      canvas = node;
      canvas.getContext = () => ({drawImage() {}});
      canvas.captureStream = (...args) => {
        assert.deepEqual(args, []);
        return {getVideoTracks: () => [track]};
      };
    }
    return node;
  };
  const file = new Blob(["source"], {type: "video/webm"});
  file.name = "source.webm";
  el("file").files = [file];
  el("file").events.change();
  const {player, mode, link} = videoControls();
  player.requestVideoFrameCallback = callback => { frame = callback; return 12; };
  player.cancelVideoFrameCallback = id => { cancelledFrame = id; };
  assert.equal(mode.value, "video");
  const exporting = el("save").click();
  await new Promise(setImmediate);
  assert.equal(typeof frame, "function");
  frame();
  assert.deepEqual([canvas.width, canvas.height], [2560, 1440]);
  assert.ok(recorderOptions.videoBitsPerSecond > 15_000_000);
  assert.equal(recorderOptions.audioBitsPerSecond, 192_000);
  clock = 9001;
  player.currentTime = 12;
  for (const callback of intervals) callback();
  await exporting;
  assert.equal(cancelledFrame, 12);
  assert.equal(await resolveObjectURL(link.href).text(), "browser video");
  ui.window.events.pagehide();
});

test("labels distinguish language, codec, channels, bitrate and compression; only extraction needs FFmpeg", () => {
  const ui = setup();
  vm.runInContext("language = 'en'", ui);
  const track = { format: "M4A", codec: "mp4a.40.2", language: "en", audioChannels: 2, bitrate: 129, drc: true };
  assert.equal(ui.formatLabel({ kind: "audio" }, track), "English · M4A · AAC · 129 kb/s · Stereo · Dynamic range compression");
  assert.equal(ui.canSave(track), true);
  assert.match(ui.formatLabel({ kind: "audio" }, { ...track, extractAudio: true }), /Lossless extraction · Requires FFmpeg/);
});

test("audition requests only the selected track, releases superseded work, and does not save a file", async () => {
  const ui = setup();
  const pending = [];
  ui.prepareDownload = (url, signal) => new Promise(resolve => pending.push({ url, signal, resolve }));
  const first = new Element(), second = new Element();
  const a = ui.audioPreviewButton({ id: 1, name: "First" }, first);
  const b = ui.audioPreviewButton({ id: 2, name: "Second" }, second);
  vm.runInContext("chosenFormats.set(2, 3)", ui);
  assert.equal(pending.length, 0);
  const preparingA = a.events.click(), preparingB = b.events.click();
  assert.deepEqual(pending.map(job => job.url), ["/api/file/scan/1?format=0", "/api/file/scan/2?format=3"]);
  assert.equal(pending[0].signal.aborted, true);
  const released = [];
  for (const [index, job] of pending.entries()) {
    job.resolve({ url: "/api/download/" + index + "/audio.m4a", release: () => released.push(index) });
  }
  await Promise.all([preparingA, preparingB]);
  assert.deepEqual(released, [0]);
  const player = second.children[0].children[1];
  assert.equal(player.src, "http://localhost/api/download/1/audio.m4a?inline=1");
  assert.equal(player.playing, true);
  await b.events.click();
  assert.equal(player.removed, true);
  assert.deepEqual(released, [0, 1]);
});

test("clip timestamps accept minutes and milliseconds and reject invalid components", () => {
  const ui = setup();
  assert.equal(ui.parseClipTime("12:08.250"), 728250);
  assert.equal(ui.parseClipTime("1:02:03"), 3723000);
  assert.equal(ui.markClipTime(728.25), "12:08.25");
  for (const value of ["", "-1", "0:61", "3.5:12", "Infinity"]) assert.ok(Number.isNaN(ui.parseClipTime(value)));
});


test("clip editor previews the selected range, exports the selected track and releases resources", async () => {
  const ui = setup();
  const el = id => ui.document.getElementById("clip-" + id);
  const trigger = new Element();
  let released = 0;
  let signal;
  ui.prepareDownload = async (url, abortSignal) => {
    assert.equal(url, "/api/file/scan/9?format=1");
    signal = abortSignal;
    return {ticket: "/api/prepared/test", url: "/api/download/test/video.mp4", release() { released++; }};
  };
  const item = {id: 9, name: "Test film", variants: [{}, {}]};
  vm.runInContext("chosenFormats.set(9,1); results.ffmpeg = true", ui);
  const requests = [];
  ui.request = async (path, data) => {
    requests.push({path, ...data});
    return new Response(new Blob(["clip"]), {headers: {"Content-Disposition": 'attachment; filename="test.m4a"'}});
  };
  try {
    await ui.openClip(item, trigger);
    const player = el("player");
    assert.equal(player.src, "/api/download/test/video.mp4?inline=1");
    player.duration = 4.2;
    player.onloadedmetadata();
    assert.equal(el("end").value, "0:04.2");
    player.currentTime = 0.5;
    el("in").click();
    player.currentTime = 2.5;
    el("out").click();
    await el("preview").click();
    assert.equal(player.currentTime, 0.5);
    assert.equal(player.playing, true);
    player.currentTime = 2.65;
    player.ontimeupdate();
    assert.equal(player.currentTime, 2.5);
    el("end").value = "99";
    await el("audio").click();
    assert.equal(el("state").dataset.message, "clip_range");
    assert.equal(requests.length, 0);
    el("end").value = "2.5";
    await el("audio").click();
    assert.deepEqual(requests, [{path: "/api/clip/test", startMs: 500, endMs: 2500, mode: "audio"}]);
    assert.equal(el("result").download, "test.m4a");
    assert.equal(el("result").clicked, true);
    assert.equal(el("result").hidden, false);
    assert.equal(el("state").dataset.message, "clipDone");
    player.onerror();
    assert.equal(el("preview").disabled, true);
    assert.equal(el("video").disabled, false);
  } finally {
    el("close").click();
  }
  assert.equal(signal.aborted, true);
  assert.equal(released, 1);
  assert.equal(trigger.focused, true);
  assert.equal(el("editor").hidden, true);
});

function setupCaptions() {
  const ui = setup();
  ui.Blob = Blob;
  ui.TextDecoder = TextDecoder;
  ui.Option = class {
    constructor(text, value) { this.textContent = text; this.value = value; }
  };
  for (const file of ["caption-tools.js", "clip-captions.js"]) {
    vm.runInContext(readFileSync(join(__dirname, "static", file), "utf8"), ui);
  }
  const movie = {id: 0, kind: "video", name: "Film", subtitleIds: [1]};
  ui.fixtureItems = [movie,
    {id: 1, kind: "subtitle", language: "en", format: "VTT"},
    {id: 2, kind: "subtitle", language: "fr", format: "VTT"}];
  vm.runInContext("results.items = fixtureItems", ui);
  ui.prepareDownload = async () => ({
    ticket: "/api/prepared/movie", url: "/api/download/movie/Film.mp4", name: "Film.mp4", release() {}
  });
  return {ui, movie, el: id => ui.document.getElementById(id)};
}

test("linked captions seek after metadata and export a rebased VTT without FFmpeg", async t => {
  const {ui, movie, el} = setupCaptions();
  t.after(() => ui.closeClip());
  const remote = "WEBVTT\n\n00:00:00.250 --> 00:00:01.000\nDoor\n\n00:00:01.250 --> 00:00:02.450\nGarden\n";
  const calls = [];
  ui.fetch = async path => {
    calls.push(path);
    return new Response(remote, {headers: {"Content-Length": Buffer.byteLength(remote)}});
  };
  await ui.openClip(movie, new Element());
  assert.deepEqual(el("cap-source").children.map(option => option.value), ["", "1"]);
  assert.equal(calls.length, 0);
  el("cap-source").value = "1";
  el("cap-source").events.change();
  await new Promise(setImmediate);
  assert.deepEqual(calls, ["/api/file/scan/1?format=0"]);
  el("cap-query").value = "gArDeN";
  el("cap-query").events.input();
  assert.equal(el("cap-list").children.length, 1);
  el("cap-list").children[0].click();
  assert.deepEqual([el("clip-start").value, el("clip-end").value], ["0:01.25", "0:02.45"]);

  const player = el("clip-player");
  assert.equal(player.currentTime, undefined);
  player.duration = 3;
  player.onloadedmetadata();
  assert.equal(player.currentTime, 1.25);
  assert.equal(el("clip-preview").disabled, false);
  assert.equal(el("clip-video").disabled, true);
  assert.equal(el("clip-audio").disabled, true);

  el("cap-save").click();
  const link = ui.document.body.children.at(-1);
  assert.equal(link.clicked, true);
  assert.equal(link.download, "Film_1.250-2.450s.en.vtt");
  assert.equal(await resolveObjectURL(link.href).text(), "WEBVTT\n\n00:00:00.000 --> 00:00:01.200\nGarden\n\n");
});

test("local SRT stays on device, clips both boundary cues and clears on video change", async t => {
  const {ui, movie, el} = setupCaptions();
  t.after(() => ui.closeClip());
  const calls = [];
  ui.fetch = async path => { calls.push(path); throw new Error("Unexpected network request"); };
  await ui.openClip(movie, new Element());
  const local = "1\n00:00:00,100 --> 00:00:00,800\n中文甲\n\n2\n00:00:01,100 --> 00:00:02,700\n中文乙\n";
  el("cap-file").files = [new Blob([local])];
  el("cap-file").events.change();
  await new Promise(setImmediate);
  assert.equal(el("cap-list").children.length, 2);
  el("clip-start").value = "0.5";
  el("clip-end").value = "1.5";
  el("cap-save").click();
  const link = ui.document.body.children.at(-1);
  assert.equal(link.download, "Film_0.500-1.500s.vtt");
  assert.equal(await resolveObjectURL(link.href).text(),
    "WEBVTT\n\n00:00:00.000 --> 00:00:00.300\n中文甲\n\n00:00:00.600 --> 00:00:01.000\n中文乙\n\n");
  await ui.openClip({id: 3, kind:"video", name:"Next film"}, new Element());
  assert.equal(el("cap-source-label").hidden, true);
  assert.equal(el("cap-tools").hidden, true);
  assert.equal(el("cap-list").children.length, 0);
  assert.equal(resolveObjectURL(link.href), undefined);
  assert.deepEqual(calls, []);
});

function scanResponse(chunks) {
  const body = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    }
  });
  return new Response(body);
}

test("scan reads UTF-8 across chunks, skips keepalives and accepts a final record without a newline", async () => {
  const ui = setup();
  ui.TextDecoder = TextDecoder;
  const encode = value => Buffer.from(value, "utf8");
  const first = encode(' {"title":"原图","done":false}\r\n');
  const split = first.indexOf(encode("原")) + 1;
  const snapshots = [];
  await ui.readScanStream(scanResponse([
    first.subarray(0, split), first.subarray(split), encode(' \n\n{"title":"完成","done":true}')
  ]), value => snapshots.push([value.title, value.done]));
  assert.deepEqual(snapshots, [["原图", false], ["完成", true]]);
});

test("an interrupted scan preserves delivered snapshots and propagates the reported error", async () => {
  const ui = setup();
  ui.TextDecoder = TextDecoder;
  for (const [tail, reason] of [["", "interruptedScan"], ['{"error":"busy"}\n', "busy"]]) {
    const received = [];
    await assert.rejects(ui.readScanStream(scanResponse([
      Buffer.from('{"completedSources":1,"done":false}\n' + tail)
    ]), value => received.push(value.completedSources)), error => error.error === reason);
    assert.deepEqual(received, [1]);
  }
});

test("embedded browsers can consume a buffered scan response", async () => {
  const ui = setup();
  const snapshots = [];
  await ui.readScanStream({body: null, text: async () => '  \n{"done":false}\n{"done":true}\n'},
    snapshot => snapshots.push(snapshot.done));
  assert.deepEqual(snapshots, [false, true]);
});

test("a video requiring a missing encoder still allows local caption work", async t => {
  const {ui, movie, el} = setupCaptions();
  t.after(() => ui.closeClip());
  const calls = [];
  ui.prepareDownload = async (...args) => calls.push(args);
  movie.variants = [{merge: true}];
  await ui.openClip(movie, new Element());
  assert.equal(el("clip-state").dataset.message, "captionsOnly");
  assert.equal(el("clip-preview").disabled, true);
  el("cap-file").files = [new Blob(["1\n00:00:02,000 --> 00:00:04,600\nSubtitle\n"])];
  el("cap-file").events.change();
  await new Promise(setImmediate);
  el("cap-list").children[0].click();
  vm.runInContext("language = 'en'", ui);
  ui.window.ClipCaptions.changeLanguage();
  assert.match(el("cap-state").textContent, /1–1 of 1 cues/);
  el("cap-save").click();
  assert.equal(ui.document.body.children.at(-1).download, "Film_2.000-4.600s.vtt");
  assert.deepEqual(calls, []);
});

test("caption reads through a chunked proxy stay bounded and preserve split UTF-8", async t => {
  const {ui, movie, el} = setupCaptions();
  t.after(() => ui.closeClip());
  await ui.openClip(movie, new Element());
  const bytes = Buffer.from("WEBVTT\n\n00:00:00.000 --> 00:00:01.005\n中文\n");
  const split = bytes.indexOf(Buffer.from("中")) + 2;
  ui.fetch = async () => scanResponse([bytes.subarray(0, split), bytes.subarray(split)]);
  el("cap-source").value = "1";
  el("cap-source").events.change();
  await new Promise(setImmediate);
  assert.equal(el("cap-list").children[0].children[1].textContent, "中文");
  ui.fetch = async () => scanResponse([new Uint8Array(2 * 1024 * 1024 + 1)]);
  el("cap-source").events.change();
  await new Promise(setImmediate);
  assert.equal(el("cap-tools").hidden, true);
  assert.match(el("cap-state").textContent, /字幕超过/);
});
