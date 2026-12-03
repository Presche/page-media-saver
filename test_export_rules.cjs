"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const {join} = require("node:path");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const rules = require("./static/export-rules.js");

test("names preserve the real container and can group by source, kind or export date", () => {
  const item = {kind: "video", host: "www.example.org"};
  const at = new Date(2026, 5, 21, 23, 51);
  const template = "{date}·{index}·{site}·{name}·{type}";
  for (const [group, result] of [["site", item.host], ["type", "video"], ["date", "2026-06-21"], ["none", ""]]) {
    assert.deepEqual(rules.output(rules.snapshot(template, group, at), item, 1, "样品.mp4"),
      {folder: result, name: "2026-06-21·001·www.example.org·样品·video.mp4"});
  }
  const unsafe = {kind:"image", platform:"../a\\b"};
  assert.deepEqual(rules.output(rules.snapshot("CON", "site"), unsafe, 2, "my.file.jpg"),
    {folder:"_a_b",name:"_CON.jpg"});
});

test("Python's ZIP reader validates UTF-8 paths, unique names and bytes for custom exports", async () => {
  const entries = ["样品.png", "样品.png", "note.vtt"].map((name, i) => ({
    name, folder: i < 2 ? "image" : "subtitle", blob: new Blob([new Uint8Array([0, i, 255])]),
  }));
  const blob = await rules.zip(entries, new AbortController().signal);
  const result = spawnSync(process.env.PYTHON || "python", ["-c", [
    "import sys,zipfile,io,json","z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()))","assert z.testzip() is None",
    "print(json.dumps([(k,list(z.read(k))) for k in z.namelist()]))"].join("\n")], {input:Buffer.from(await blob.arrayBuffer())});
  assert.equal(result.status, 0, String(result.stderr));
  assert.deepEqual(JSON.parse(result.stdout), [["image/样品.png",[0,0,255]], ["image/样品-2.png",[0,1,255]], ["subtitle/note.vtt",[0,2,255]]]);
});

test("image conversion and naming use the format and source captured at selection time", async () => {
  const nodes = new Map();
  function node() { return {dataset:{}, addEventListener(){}, removeAttribute(){}, setAttribute(){}, classList:{toggle(){}}, textContent:"", hidden:true}; }
  const document = {createElement:node, querySelectorAll:()=>[], getElementById(id) {
    if (!nodes.has(id)) nodes.set(id,node()); return nodes.get(id);
  }};
  const ui = vm.createContext({document, window:{addEventListener(){}}, URL, Blob, AbortController, ExportRules:rules});
  vm.runInContext(readFileSync(join(__dirname, "static/app.js"), "utf8"), ui);
  ui.selectedImageFormat = () => "webp";
  document.getElementById("name-template").value = "{index}-{name}";
  document.getElementById("archive-by").value = "type";
  const [file] = ui.snapshotExports([{item:{id:4,kind:"image"},url:"/api/file/old/4?format=0"}]);
  ui.selectedImageFormat = () => "original";
  document.getElementById("name-template").value = "{name}";
  ui.convertedImageFile = async (item, format, signal, url) => {
    assert.equal(format,"webp"); assert.equal(url, file.url);
    return {blob: new Blob(["WEBP"]), name:"photo.webp"};
  };
  const prepared = await ui.prepareExport(file, new AbortController().signal, () => {});
  try {
    assert.equal(prepared.size, 4);
    assert.deepEqual(ui.exportPath(file, prepared.name), {name:"001-photo.webp", folder:"image"});
  } finally { await prepared.release(); }
});

test("custom archive fetches the prepared selection, packs converted and original assets, and releases tickets", async () => {
  const nodes = new Map();
  const node = () => ({dataset:{}, addEventListener(){}, classList:{toggle(){}}, hidden:true});
  const document = {createElement:node, querySelectorAll:()=>[], getElementById(id) {
    if (!nodes.has(id)) nodes.set(id,node()); return nodes.get(id);
  }};
  const ui = vm.createContext({document, window:{addEventListener(){}}, URL, fetch, Blob, AbortController, ExportRules:rules});
  vm.runInContext(readFileSync(join(__dirname, "static/app.js"), "utf8"), ui);
  ui.selectedImageFormat = () => "webp";
  document.getElementById("name-template").value = "{index}-{name}";
  document.getElementById("archive-by").value = "type";
  ui.convertedImageFile = async () => ({name:"a.webp", blob:new Blob(["WEBP"])});
  const original = new Blob(["WEBVTT"]), url = URL.createObjectURL(original);
  let released = false;
  ui.prepareDownload = async () => ({url, size:original.size, name:"captions.vtt", release:async () => { released = true; }});
  try {
    const files = ui.snapshotExports([{item:{id:3,kind:"image"},url:"/api/file/s/3?format=0"},
      {item:{id:6,kind:"subtitle"},url:"/api/file/s/6?format=0"}]);
    const out = await ui.customArchive(files, new AbortController().signal);
    assert.equal(out.saved,2);
    assert.equal(out.skipped,0);
    assert.equal(released,true);
    const check = spawnSync(process.env.PYTHON || "python",["-c",
      "import io,sys,zipfile; z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())); assert z.testzip() is None; assert z.read('image/001-a.webp') == b'WEBP'; assert z.read('subtitle/002-captions.vtt') == b'WEBVTT'"],
      {input:Buffer.from(await out.blob.arrayBuffer())});
    assert.equal(check.status,0,String(check.stderr));
  } finally { URL.revokeObjectURL(url); }
});
