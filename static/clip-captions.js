/* A subtitle file is read only after the user selects it. Imported files stay on this device. */
(() => {
  "use strict";
  const el = id => document.getElementById("cap-" + id);
  const words = (zh, en) => language === "zh" ? zh : en;
  const maxBytes = 2 * 1024 * 1024;
  const perPage = 30;
  let current = null;

  function captionStatus(zh = "", en = "") {
    if (current) current.message = [zh, en];
    const target = el("state");
    status(target);
    target.textContent = words(zh, en);
  }

  function clearOutput(session) {
    if (session.output) URL.revokeObjectURL(session.output);
    session.output = null;
  }

  function close() {
    if (current) {
      current.reader?.abort();
      clearOutput(current);
    }
    current = null;
    el("panel").open = false;
    el("file").value = el("query").value = "";
    el("tools").hidden = true;
    el("list").replaceChildren();
    captionStatus();
  }

  function update(item) {
    if (current?.item !== item) return;
    const ids = new Set(item.subtitleIds || []);
    const tracks = results.items.filter(track => track.kind === "subtitle" && ids.has(track.id));
    const options = el("source"), selected = options.value;
    options.replaceChildren(new Option(words("选择语言","Choose a language"), ""));
    for (const track of tracks) {
      const name = [track.language || track.name, track.automatic && t("automaticCaption"), track.format].filter(Boolean).join(" · ");
      options.add(new Option(name, String(track.id)));
    }
    options.value = selected || "";
    el("source-label").hidden = !tracks.length;
  }

  function open(item) {
    close();
    current = {item, cues:[], page:0};
    update(item);
  }

  function render() {
    const session = current;
    const query = el("query").value.trim().toLowerCase();
    const matched = query ? session.cues.filter(cue => cue.text.toLowerCase().includes(query)) : session.cues;
    const first = session.page * perPage, last = Math.min(first + perPage, matched.length);
    const list = el("list");
    list.replaceChildren();
    for (const cue of matched.slice(first, last)) {
      const button = document.createElement("button"), time = document.createElement("time"), line = document.createElement("span");
      button.type = "button";
      time.textContent = markClipTime(cue.startMs / 1000);
      line.textContent = cue.text;
      button.append(time,line);
      button.addEventListener("click", () => {
        element("clip-start").value = markClipTime(cue.startMs / 1000);
        element("clip-end").value = markClipTime(cue.endMs / 1000);
        const player = element("clip-player");
        if (Number.isFinite(player.duration)) player.currentTime = Math.min(player.duration, cue.startMs / 1000);
        else session.seekMs = cue.startMs;
      });
      list.append(button);
    }
    list.scrollTop = 0;
    el("prev").hidden = first === 0;
    el("next").hidden = last >= matched.length;
    if (matched.length) {
      captionStatus(`第 ${first + 1}–${last} 条，共 ${matched.length} 条`, `${first + 1}–${last} of ${matched.length} cues`);
    } else {
      captionStatus("没有匹配的字幕。", "No matching captions.");
    }
  }

  async function readCaptionText(response) {
    const declared = Number(response.headers.get("Content-Length"));
    if (declared > maxBytes) {
      await response.body?.cancel?.();
      throw {error: "captionTooLarge"};
    }
    if (!response.body?.getReader || typeof TextDecoder !== "function") {
      if (!declared) throw {error: "captionLengthUnknown"};
      return response.text();
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const parts = [];
    let bytes = 0;
    try {
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > maxBytes) {
          await reader.cancel();
          throw {error: "captionTooLarge"};
        }
        parts.push(decoder.decode(value, {stream: true}));
      }
      parts.push(decoder.decode());
      return parts.join("");
    } finally {
      reader.releaseLock();
    }
  }

  async function load(file, track) {
    const session = current;
    if (!session) return;
    session.reader?.abort();
    clearOutput(session);
    const controller = new AbortController();
    session.reader = controller;
    session.cues = [];
    session.page = 0;
    el("query").value = "";
    el("tools").hidden = true;
    el("list").replaceChildren();
    captionStatus();
    if (!file && !track) return;
    captionStatus("正在读取字幕…", "Loading captions…");
    try {
      let raw;
      if (file) {
        if (file.size > maxBytes) throw {error:"captionTooLarge"};
        raw = await file.text();
      } else {
        const response = await fetch(fileUrl(track, 0), {signal:controller.signal});
        if (!response.ok) throw await responseProblem(response);
        raw = await readCaptionText(response);
      }
      if (controller.signal.aborted || current !== session) return;
      session.cues = CaptionTools.parse(raw);
      if (!session.cues.length) throw {error:"captionInvalid"};
      session.track = track?.language || "";
      el("tools").hidden = false;
      render();
    } catch (error) {
      if (controller.signal.aborted || current !== session) return;
      if (error.error === "captionTooLarge") captionStatus("字幕超过大小或条数限制。", "Caption size or cue count exceeds the limit.");
      else if (error.error === "captionLengthUnknown") captionStatus("当前浏览器无法校验字幕大小，可下载字幕后从本机导入。", "This browser cannot check the caption size. Save the file and import it from your device.");
      else if (error.error === "captionInvalid") captionStatus("未读到有效时间轴，请选择 UTF-8 的 VTT 或 SRT 字幕。", "No valid cues. Choose a UTF-8 VTT or SRT file.");
      else {
        session.message = null;
        showError(el("state"), error, "prepareStage");
      }
    }
  }

  el("source").addEventListener("change", () => {
    el("file").value = "";
    const value = el("source").value;
    void load(null, value && results.items.find(item => String(item.id) === value));
  });
  el("file").addEventListener("change", () => {
    const file = el("file").files[0];
    if (file) { el("source").value = ""; void load(file); }
  });
  el("query").addEventListener("input", () => {if (current) {current.page=0; render();}});
  el("prev").addEventListener("click", () => {if (current?.page > 0) {current.page--; render();}});
  el("next").addEventListener("click", () => {if (current && !el("next").hidden) {current.page++; render();}});
  el("save").addEventListener("click", () => {
    if (!current?.cues.length) return;
    const range = selectedClipRange();
    if (!range) return;
    if (!current.cues.some(cue => cue.endMs > range.startMs && cue.startMs < range.endMs)) {
      captionStatus("当前选段没有字幕。", "No captions overlap this clip.");
      return;
    }
    clearOutput(current);
    const vtt = CaptionTools.sliceVtt(current.cues,range.startMs,range.endMs);
    current.output = URL.createObjectURL(new Blob([vtt],{type:"text/vtt;charset=utf-8"}));
    const stamp = (range.startMs/1000).toFixed(3) + "-" + (range.endMs/1000).toFixed(3) + "s";
    const preparedName = clipSession?.prepared?.name || current.item.name;
    const stem = Array.from(preparedName.replace(/\.[^.]+$/, "")).slice(0,59-stamp.length).join("");
    const companion = exportPath({item: current.item, rules:exportSettings(), ordinal:1}, stem + "_" + stamp + ".mp4").name;
    const trackSuffix = current.track ? "." + current.track.replace(/[^a-z0-9_-]/gi, "_").slice(0,40) : "";
    const original = companion.replace(/\.[^.]+$/, "") + trackSuffix + ".vtt";
    const link = document.createElement("a");
    link.href = current.output;
    link.download = original;
    document.body.append(link); link.click(); link.remove();
    captionStatus("已导出选段字幕，时间从片段开头计算。", "Exported captions with timestamps relative to the start of the clip.");
  });
  function seekWhenReady() {
    if (current?.seekMs == null) return;
    const player = element("clip-player");
    player.currentTime = Math.min(player.duration,current.seekMs/1000);
    delete current.seekMs;
  }
  function changeLanguage() {
    if (!current) return;
    update(current.item);
    if (current.message) captionStatus(...current.message);
  }
  window.ClipCaptions = Object.freeze({open, update, close, seekWhenReady, changeLanguage});
})();
