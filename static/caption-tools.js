/* Read subtitle text without inserting source markup into the page. */
(() => {
  "use strict";

  const maxChars = 2 * 1024 * 1024;
  const maxCues = 20000;
  const maxBlockChars = 32768;
  const entities = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0", lrm: "\u200e", rlm: "\u200f"};

  function fail(code) {
    throw Object.assign(new Error(code), {error: code});
  }

  function timestamp(value) {
    const parts = /^(?:(\d{1,7}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})$/.exec(value);
    if (!parts || +parts[2] >= 60 || +parts[3] >= 60) return NaN;
    return ((Number(parts[1] || 0) * 60 + Number(parts[2])) * 60 + Number(parts[3])) * 1000
      + Number(parts[4].padEnd(3, "0"));
  }

  function plainText(value) {
    return value
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<\/?[a-z][\w.:-]*(?:[ \t][^<>\n]*)?\s*\/?>|<\d[\d:.]*>/gi, "")
      .replace(/\{\\an[1-9]\}/gi, "")
      .replace(/&(amp|lt|gt|quot|apos|nbsp|lrm|rlm|#\d{1,7}|#x[\da-f]{1,6});/gi, (entity, key) => {
        if (key[0] !== "#") return entities[key.toLowerCase()];
        const hex = key[1].toLowerCase() === "x";
        const point = parseInt(key.slice(hex ? 2 : 1), hex ? 16 : 10);
        if (point < 32 || point === 127 || point > 0x10ffff || (point >= 0xd800 && point <= 0xdfff)) return "\ufffd";
        return String.fromCodePoint(point);
      })
      .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, "")
      .trim();
  }

  function readBlock(lines, cues) {
    if (!lines.length || /^(?:WEBVTT|NOTE)(?:[ \t]|$)|^(?:STYLE|REGION)$/.test(lines[0].trim())) return;
    // A VTT identifier or SRT sequence number may precede the timing line.
    const index = lines[0].includes("-->") ? 0 : 1;
    const timing = /^([\d:.,]+)[ \t]*-->[ \t]*([\d:.,]+)(?:[ \t].*)?$/.exec((lines[index] || "").trim());
    if (!timing) return;
    const startMs = timestamp(timing[1]), endMs = timestamp(timing[2]);
    if (!(endMs > startMs)) return;
    const text = plainText(lines.slice(index + 1).join("\n"));
    if (!text) return;
    if (cues.length >= maxCues) fail("captionTooLarge");
    cues.push({startMs, endMs, text});
  }

  function parse(source) {
    if (typeof source !== "string") fail("captionInvalid");
    if (source.length > maxChars) fail("captionTooLarge");
    const input = source.replace(/^\ufeff/, "").replace(/\r\n?/g, "\n");
    const cues = [];
    let block = [], size = 0, cursor = 0;
    // Scan incrementally to keep a file containing many empty lines cheap.
    while (cursor < input.length) {
      const next = input.indexOf("\n", cursor);
      const end = next < 0 ? input.length : next;
      const line = input.slice(cursor, end);
      cursor = end + 1;
      if (/^[ \t]*$/.test(line)) {
        if (block.length) readBlock(block, cues);
        block = [];
        size = 0;
      } else {
        size += line.length + 1;
        if (size > maxBlockChars) fail("captionTooLarge");
        block.push(line);
      }
    }
    readBlock(block, cues);
    return cues.sort((a, b) => a.startMs - b.startMs);
  }

  function formatTime(ms) {
    const seconds = Math.floor(ms / 1000);
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
      .map(n => String(n).padStart(2, "0")).join(":") + "." + String(ms % 1000).padStart(3, "0");
  }

  function sliceVtt(cues, startMs, endMs) {
    if (!Array.isArray(cues) || !Number.isSafeInteger(startMs) || !Number.isSafeInteger(endMs)
        || startMs < 0 || endMs <= startMs) fail("captionInvalid");
    if (cues.length > maxCues) fail("captionTooLarge");
    const blocks = [];
    let total = 0;
    for (const cue of cues) {
      if (!cue || !Number.isSafeInteger(cue.startMs) || !Number.isSafeInteger(cue.endMs)
          || cue.startMs < 0 || typeof cue.text !== "string") continue;
      const start = Math.max(startMs, cue.startMs), end = Math.min(endMs, cue.endMs);
      if (end <= start) continue;
      total += cue.text.length;
      if (cue.text.length > maxBlockChars || total > maxChars) fail("captionTooLarge");
      const text = cue.text.trim().replace(/\r\n?/g, "\n").replace(/\n(?:[ \t]*\n)+/g, "\n")
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      if (text) blocks.push({start, value: formatTime(start - startMs) + " --> " + formatTime(end - startMs) + "\n" + text + "\n\n"});
    }
    blocks.sort((a, b) => a.start - b.start);
    return "WEBVTT\n\n" + blocks.map(block => block.value).join("");
  }

  globalThis.CaptionTools = Object.freeze({parse, sliceVtt});
})();
