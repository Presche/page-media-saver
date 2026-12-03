"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
require("./static/caption-tools.js");

test("reads WebVTT identifiers, cue settings, inline timestamps, entities and UTF-8 BOM", () => {
  const source = "\uFEFFWEBVTT - English\r\nKind: captions\r\n\r\nNOTE internal\r\n00:00.000 --> 00:02.000\r\nignore\r\n\r\nSTYLE\r\n::cue { color: red; }\r\n\r\nREGION\r\nid:upper\r\n\r\nintro\r\n00:00:01.001 --> 00:00:05.125 align:start position:20%\r\n<v Ann><c.yellow>Hello</c> &amp; <00:00:01.200>大家好\r\n&lt;literal&gt; &#x1F600; &#38;\r\n";
  assert.deepEqual(CaptionTools.parse(source), [
    {startMs: 1001, endMs: 5125, text: "Hello & 大家好\n<literal> 😀 &"},
  ]);
});

test("parses SRT positions and comma milliseconds, skips bad entries, keeps overlapping cues in order", () => {
  const source = "9\n01:02:03,075 --> 01:02:04,8 X1:12 X2:24\n{\\an8}<i>last</i><br/>line\n\n" +
    "5\n00:00:01,000 --> 00:00:02,500\nfirst\n\n00:01.000 --> 00:02.100\nsame start\n\n" +
    "00:60.000 --> 00:61.000\noutside\n\n00:00:02,333 --> 00:00:01,999\nreversed\n\ngarbage";
  assert.deepEqual(CaptionTools.parse(source), [
    {startMs: 1000, endMs: 2500, text: "first"},
    {startMs: 1000, endMs: 2100, text: "same start"},
    {startMs: 3723075, endMs: 3724800, text: "last\nline"},
  ]);
});

test("clamps both clip edges, drops adjacent cues and roundtrips literal markup safely", () => {
  const cues = [
    {startMs: 0, endMs: 1000, text: "previous"},
    {startMs: 2100, endMs: 5010, text: "<tag> --> &\nsecond"},
    {startMs: 10, endMs: 2000, text: "first"},
    {startMs: 3000, endMs: 4000, text: "next"},
  ];
  const vtt = CaptionTools.sliceVtt(cues, 1000, 3000);
  assert.match(vtt, /^WEBVTT\n\n00:00:00\.000 --> 00:00:01\.000\nfirst/);
  assert.match(vtt, /&lt;tag&gt; --&gt; &amp;/);
  assert.deepEqual(CaptionTools.parse(vtt), [
    {startMs: 0, endMs: 1000, text: "first"},
    {startMs: 1100, endMs: 2000, text: "<tag> --> &\nsecond"},
  ]);
  assert.equal(cues[1].startMs, 2100);
  assert.equal(CaptionTools.sliceVtt(cues, 9000, 10000), "WEBVTT\n\n");
});

test("invalid ranges and pathological files have bounded, explicit results", () => {
  for (const args of [[[], -1, 1], [[], 3, 3], [[], 0, Infinity], [[], 1.1, 2]]) {
    assert.throws(() => CaptionTools.sliceVtt(...args), {error:"captionInvalid"});
  }
  assert.deepEqual(CaptionTools.parse(" \n \r\n"), []);
  assert.throws(() => CaptionTools.parse("a".repeat(2*1024*1024+1)), {error:"captionTooLarge"});
  assert.throws(() => CaptionTools.parse("00:00.000 --> 00:02.000\n" + "a".repeat(33000)), {error:"captionTooLarge"});
  assert.throws(() => CaptionTools.parse("00:00.000 --> 00:02.000\ntext\n\n".repeat(20001)), {error:"captionTooLarge"});
  assert.throws(() => CaptionTools.sliceVtt(Array(20001), 0, 1000), {error:"captionTooLarge"});
});
