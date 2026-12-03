"use strict";

const ExportRules = (() => {
  const ZIP_LIMIT = 80 * 1024 * 1024;
  const crcTable = Uint32Array.from({length: 256}, (_, byte) => {
    for (let i = 0; i < 8; i++) byte = (byte >>> 1) ^ ((byte & 1) ? 0xedb88320 : 0);
    return byte >>> 0;
  });

  function safePart(value) {
    const clean = String(value).normalize("NFC").replace(/[<>:"/\\|?*\u0000-\u001f\u007f]/g, "_")
      .replace(/^[ .]+|[ .]+$/g, "");
    return /^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(clean) ? "_" + clean : clean;
  }

  function splitName(name) {
    const dot = name.lastIndexOf(".");
    return dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ""];
  }

  function snapshot(template, group, now = new Date()) {
    const date = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(n => String(n).padStart(2, "0")).join("-");
    return {template: (template || "{name}").trim().slice(0, 120) || "{name}", group, date};
  }

  function output(rules, item, index, original) {
    const [name, ext] = splitName(original);
    const values = {name, site: item.platform || item.host || "local", type: item.kind || "file",
      index: String(index).padStart(3, "0"), date: rules.date};
    const stem = rules.template.replace(/\{(name|site|type|index|date)\}/g, (_, key) => values[key]);
    const folder = ["site","type","date"].includes(rules.group) ? safePart(values[rules.group]).slice(0, 60) || "media" : "";
    return {name: (safePart(Array.from(stem).slice(0, 60).join("")) || "media") + safePartExtension(ext), folder};
  }

  function safePartExtension(ext) {
    return ext ? "." + (safePart(ext.slice(1)).slice(0, 16) || "bin") : "";
  }

  // Stored ZIP with UTF-8 filenames. Files are already compressed media.
  function header(size) {
    const bytes = new Uint8Array(size), view = new DataView(bytes.buffer);
    return {bytes, u16: (offset, v) => view.setUint16(offset, v, true), u32: (offset, v) => view.setUint32(offset, v, true)};
  }

  async function zip(entries, signal) {
    const local = [], central = [], used = new Set();
    let offset = 0, centralSize = 0;
    for (const {name, folder, blob} of entries) {
      signal?.throwIfAborted();
      const [stem, ext] = splitName(name);
      const prefix = folder ? folder + "/" : "";
      let path = prefix + name;
      for (let i = 2; used.has(path.normalize("NFC").toLowerCase()); i++) path = prefix + stem + "-" + i + ext;
      used.add(path.normalize("NFC").toLowerCase());
      const filename = new TextEncoder().encode(path);
      if (offset + blob.size > ZIP_LIMIT + 65536) throw {error: "too_large", detail: 80};
      let crc = 0xffffffff;
      for (let start = 0; start < blob.size; start += 1024 * 1024) {
        signal?.throwIfAborted();
        const chunk = new Uint8Array(await blob.slice(start, start + 1024 * 1024).arrayBuffer());
        for (const byte of chunk) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8);
      }
      crc = (crc ^ 0xffffffff) >>> 0;
      const file = header(30), dir = header(46);
      file.u32(0, 0x04034b50); file.u16(4, 20); file.u16(6, 0x800);
      file.u16(12, 33); file.u32(14, crc); file.u32(18, blob.size); file.u32(22, blob.size); file.u16(26, filename.length);
      dir.u32(0, 0x02014b50); dir.u16(4, 20); dir.u16(6, 20); dir.u16(8, 0x800);
      dir.u16(14, 33); dir.u32(16, crc); dir.u32(20, blob.size); dir.u32(24, blob.size);
      dir.u16(28, filename.length); dir.u32(42, offset);
      local.push(file.bytes, filename, blob);
      central.push(dir.bytes, filename);
      offset += 30 + filename.length + blob.size;
      centralSize += 46 + filename.length;
    }
    const end = header(22);
    end.u32(0, 0x06054b50); end.u16(8, entries.length); end.u16(10, entries.length);
    end.u32(12, centralSize); end.u32(16, offset);
    return new Blob([...local, ...central, end.bytes], {type: "application/zip"});
  }

  return {snapshot, output, zip, ZIP_LIMIT};
})();
if (typeof module !== "undefined") module.exports = ExportRules;
