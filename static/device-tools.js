/* Local files stay in the browser. Web videos can use the downloader's FFmpeg encoder. */
(() => {
  "use strict";
  const byId = id => document.getElementById("device-" + id);
  const choose = byId("file"), panel = byId("preview"), save = byId("save"), format = byId("format");
  const text = (zh, en) => document.documentElement.lang.startsWith("zh") ? zh : en;
  let current = null;

  function dispose() {
    if (!current) return;
    const job = current;
    current = null;
    job.controller.abort();
    job.player?.pause();
    if (job.player) {
      job.player.removeAttribute("src");
      job.player.load();
    }
    job.audioContext?.close().catch(() => {});
    if (job.prepared) job.prepared.release();
    else if (job.url) URL.revokeObjectURL(job.url);
    clearInterval(job.keepAlive);
    if (job.output) URL.revokeObjectURL(job.output);
  }

  function label(caption, control) {
    const node = document.createElement("label");
    node.append(caption, control);
    return node;
  }

  function configure(file, kind, {url, prepared, item, serviceVideo = false} = {}) {
    dispose();
    panel.replaceChildren();
    byId("status").textContent = "";
    save.disabled = format.disabled = true;
    if (!file) return;
    if (!["image", "video", "audio"].includes(kind)) {
      byId("status").textContent = text("请选择图片、视频或音频文件。", "Choose an image, video or audio file.");
      return;
    }
    const job = {file, kind, item: item || {kind, name:file.name, platform:"local"},
      url: url || URL.createObjectURL(file), prepared, controller: new AbortController()};
    if (prepared) {
      job.keepAlive = setInterval(() => fetch(prepared.ticket, {signal: job.controller.signal}).catch(() => {}), 60000);
    }
    const name = document.createElement("strong");
    name.textContent = file.name;
    panel.append(name);
    current = job;
    byId("format-label").hidden = kind !== "image";
    if (kind === "image") {
      const img = document.createElement("img");
      img.alt = file.name;
      img.onload = () => { if (current === job) byId("status").textContent = img.naturalWidth + " × " + img.naturalHeight; };
      img.onerror = () => { if (current === job) byId("status").textContent = text("无法预览此格式。","Preview unavailable."); };
      img.src = job.url;
      panel.append(img);
      save.disabled = format.disabled = false;
    } else {
      const player = document.createElement(kind);
      job.player = player;
      player.controls = true;
      player.playsInline = true;
      player.preload = "metadata";
      const start = document.createElement("input"), end = document.createElement("input");
      for (const input of [start, end]) {
        input.type = "number"; input.min = "0"; input.step = "0.001";
      }
      start.value = "0";
      const mode = document.createElement("select");
      const browserAudio = window.AudioContext || window.webkitAudioContext;
      if (serviceVideo) {
        mode.add(new Option(text("视频和原声（FFmpeg）", "Video and audio (FFmpeg)"), "ffmpeg"));
      }
      if (kind === "video" && window.MediaRecorder && browserAudio) {
        mode.add(new Option(text("视频和原声（浏览器编码）", "Video and audio (browser encoding)"), "video"));
      }
      if (browserAudio) mode.add(new Option(text("仅音频（WAV）", "Audio only (WAV)"), "audio"));
      Object.assign(job, {start, end, mode});
      const range = document.createElement("div");
      range.className = "device-range";
      range.append(label(text("起点（秒）","Start (seconds)"), start), label(text("终点（秒）","End (seconds)"), end),
        label(text("导出内容","Export tracks"), mode));
      panel.append(player, range);
      player.onloadedmetadata = player.ondurationchange = () => {
        if (current !== job) return;
        if (!Number.isFinite(player.duration) || player.duration <= 0 || !mode.options.length) {
          byId("status").textContent = text("当前浏览器支持预览，无法在设备上导出此文件。", "Preview only. This browser cannot export this file locally.");
          return;
        }
        if (!end.value || Number(end.value) > player.duration) end.value = String(Math.min(15, player.duration));
        end.max = start.max = String(player.duration);
        save.disabled = false;
        showExportMode();
      };
      function showExportMode() {
        if (current !== job || save.disabled) return;
        const detail = kind === "video" ? player.videoWidth + " × " + player.videoHeight + " · " : "";
        const hint = mode.value === "ffmpeg"
          ? text("视频由运行下载器的电脑编码。片段最长 5 分钟。", "The downloader's computer encodes video. Clips can be up to five minutes.")
          : mode.value === "video"
            ? text("视频按播放速度进行高码率编码。请保持页面在前台。", "Video encodes at a higher bitrate in real time. Keep this tab in the foreground.")
            : text("音频导出为 WAV，选段最长 5 分钟。", "Audio exports as WAV. Clips can be up to five minutes.");
        byId("status").textContent = detail + hint;
      }
      mode.addEventListener("change", showExportMode);
      player.onerror = () => { if (current === job) byId("status").textContent = text("浏览器无法播放这个文件格式。", "The browser cannot play this format."); };
      player.src = job.url;
    }
    job.link = document.createElement("a");
    job.link.className = "quiet";
    job.link.textContent = text("保存导出文件", "Save exported file");
    job.link.hidden = true;
    panel.append(job.link);
  }

  async function extractWav(job, start, end) {
    // Bound the input before decoding and the interleaved PCM output before allocating.
    const tooBig = () => new Error(text("此文件超过本机音频解码上限，可用视频卡片的「截取片段」。",
      "This file exceeds the device audio limit. For web videos use the Clip editor."));
    const size = job.prepared?.size ?? job.file.size;
    if (!size || size > 64 * 1024 * 1024 || job.player.duration > 900) throw tooBig();
    const signal = job.controller.signal;
    const blob = job.prepared ? await (async () => {
      const response = await fetch(job.url, {signal});
      if (!response.ok) throw new Error(text("读取音轨失败。","Could not load audio."));
      return response.blob();
    })() : job.file;
    const context = new (window.AudioContext || window.webkitAudioContext)();
    try {
      const encoded = await blob.arrayBuffer();
      signal.throwIfAborted();
      const data = await context.decodeAudioData(encoded).catch(() => {
        throw new Error(text("浏览器无法解码此音轨，请选择其他文件或使用视频卡片的「截取片段」。", "This browser cannot decode this audio track. Choose another file or use the video Clip editor."));
      });
      signal.throwIfAborted();
      const first = Math.round(start * data.sampleRate);
      const last = Math.min(data.length, Math.round(end * data.sampleRate));
      const samples = last - first, channels = data.numberOfChannels;
      if (samples <= 0 || data.duration + 0.05 < end) throw new Error(text("所选区间超出音轨长度。","Selection exceeds the audio duration."));
      const bytes = samples * channels * 2;
      if (bytes > 128 * 1024 * 1024) throw tooBig();
      const buffer = new ArrayBuffer(44 + bytes), view = new DataView(buffer);
      function tag(offset, value) {
        for (let i=0; i<value.length; i++) view.setUint8(offset+i, value.charCodeAt(i));
      }
      tag(0,"RIFF"); view.setUint32(4,36+bytes,true); tag(8,"WAVE"); tag(12,"fmt ");
      view.setUint32(16,16,true); view.setUint16(20,1,true); view.setUint16(22,channels,true);
      view.setUint32(24,data.sampleRate,true); view.setUint32(28,data.sampleRate*channels*2,true);
      view.setUint16(32,channels*2,true); view.setUint16(34,16,true); tag(36,"data"); view.setUint32(40,bytes,true);
      const tracks = Array.from({length:channels}, (_, ch) => data.getChannelData(ch));
      let pos=44;
      for (let i=first; i<last; i++) {
        for (const track of tracks) {
          const value = Math.max(-1,Math.min(1,track[i]));
          view.setInt16(pos, Math.round(value * (value < 0 ? 32768 : 32767)), true);
          pos+=2;
        }
        if ((i-first+1) % 131072 === 0) {
          await new Promise(resolve => setTimeout(resolve,0));
          signal.throwIfAborted();
        }
      }
      return {blob:new Blob([buffer],{type:"audio/wav"}),name:job.file.name.replace(/\.[^.]+$/, "") + "_" + start + "-" + end + "s.wav"};
    } finally { await context.close().catch(() => {}); }
  }

  async function exportRange(job) {
    const player = job.player;
    const start = Number(job.start.value), end = Number(job.end.value);
    if (!job.start.value || !job.end.value || !(start >= 0 && end > start && end <= player.duration && end - start <= 300))
      throw new Error(text("请选择原文件内不超过 5 分钟的有效范围。", "Select a valid range of up to five minutes."));
    if (job.mode.value === "audio") return extractWav(job, start, end);
    if (job.mode.value === "ffmpeg") {
      player.pause();
      byId("status").textContent = text("正在用 FFmpeg 编码视频…", "Encoding video with FFmpeg…");
      return requestClipExport(job.prepared, {startMs: Math.round(start * 1000), endMs: Math.round(end * 1000)},
        "video", job.controller.signal);
    }
    const types = ["video/mp4", "video/webm;codecs=vp8,opus", "video/webm"];
    const mime = types.find(type => MediaRecorder.isTypeSupported(type));
    if (!mime) throw new Error(text("此浏览器缺少对应的编码器。", "This browser lacks a suitable encoder."));
    const signal = job.controller.signal;
    player.pause();
    const rate = player.playbackRate;
    player.playbackRate = 1;
    if (!job.audioContext) {
      job.audioContext = new (window.AudioContext || window.webkitAudioContext)();
      job.source = job.audioContext.createMediaElementSource(player);
      job.source.connect(job.audioContext.destination);
    }
    await job.audioContext.resume();
    signal.throwIfAborted();
    const tracks = [], dest = job.audioContext.createMediaStreamDestination();
    job.source.connect(dest);
    tracks.push(...dest.stream.getAudioTracks());
    let drawing, videoFrame, stopTimer;
    try {
      const canvas = document.createElement("canvas");
      if (typeof canvas.captureStream !== "function") throw new Error(text("当前浏览器只支持本地音频导出。","This browser only supports local audio export."));
      canvas.width = player.videoWidth;
      canvas.height = player.videoHeight;
      const ctx = canvas.getContext("2d", {alpha:false});
      const draw = () => ctx.drawImage(player, 0, 0);
      tracks.push(...canvas.captureStream().getVideoTracks());
      player.currentTime = start;
      if (player.seeking) await new Promise((resolve, reject) => {
        const cleanup = () => {clearTimeout(timer); player.removeEventListener("seeked", ready); signal.removeEventListener("abort", cancel);};
        const ready = () => { cleanup(); resolve(); };
        const cancel = () => { cleanup(); reject(new Error(text("定位已中止。","Seek interrupted."))); };
        const timer = setTimeout(cancel, 10000);
        player.addEventListener("seeked", ready);
        signal.addEventListener("abort", cancel, {once:true});
      });
      signal.throwIfAborted();
      draw();
      if (typeof player.requestVideoFrameCallback === "function") {
        const drawFrame = () => {
          draw();
          videoFrame = player.requestVideoFrameCallback(drawFrame);
        };
        videoFrame = player.requestVideoFrameCallback(drawFrame);
      } else {
        drawing = setInterval(draw, 1000 / 30);
      }
      const videoBitsPerSecond = Math.min(50_000_000, Math.max(2_000_000, Math.round(canvas.width * canvas.height * 4.8)));
      const recorder = new MediaRecorder(new MediaStream(tracks), {mimeType:mime, videoBitsPerSecond, audioBitsPerSecond:192_000});
      const result = await new Promise((resolve, reject) => {
        const chunks = [];
        let bytes = 0, failure;
        function finish(error) {
          if (error) failure = error;
          if (recorder.state !== "inactive") recorder.stop();
        }
        const cancel = () => finish(new Error(text("导出已取消。","Export cancelled.")));
        signal.addEventListener("abort", cancel, {once:true});
        recorder.ondataavailable = event => {
          bytes += event.data.size;
          if (bytes > 128 * 1024 * 1024) finish(new Error(text("片段超过 128 MiB。","Clip exceeds 128 MiB.")));
          else chunks.push(event.data);
        };
        recorder.onerror = () => finish(new Error(text("设备编码失败。","Device encoder failed.")));
        recorder.onstop = () => {
          signal.removeEventListener("abort", cancel);
          if (failure || !bytes) reject(failure || new Error(text("没有生成媒体数据。","Encoder returned no data.")));
          else resolve(new Blob(chunks,{type:mime}));
        };
        recorder.start(250);
        const deadline = performance.now() + (end - start + 10) * 1000;
        let playFrom = Infinity;
        player.play().then(() => { playFrom = performance.now(); }).catch(cancel);
        stopTimer = setInterval(() => {
          if (performance.now() - playFrom >= (end-start)*1000 && (player.currentTime >= end || player.ended)) finish();
          else if (performance.now() > deadline || document.hidden) finish(new Error(text("播放被中断，请保持页面在前台后重试。","Playback interrupted. Keep this tab in the foreground and retry.")));
          else byId("status").textContent = text("正在本机导出 ","Exporting on device ") + Math.max(0, Math.floor(player.currentTime - start)) + " / " + Math.ceil(end - start) + " s";
        }, 20);
      });
      const ext = mime.includes("webm") ? "webm" : "mp4";
      return {blob: result, name: job.file.name.replace(/\.[^.]+$/, "") + "_" + start + "-" + end + "s." + ext};
    } finally {
      clearInterval(drawing); clearInterval(stopTimer);
      if (videoFrame !== undefined) player.cancelVideoFrameCallback?.(videoFrame);
      player.pause(); player.playbackRate = rate; job.source.disconnect(dest);
      for (const track of tracks) track.stop();
    }
  }

  save.addEventListener("click", async () => {
    const job = current;
    if (!job || save.disabled) return;
    save.disabled = true;
    const rules = exportSettings();
    const selectedFormat = format.value || "png";
    if (job.player) job.player.controls = false;
    job.link.hidden = true;
    try {
      const {blob, name} = job.kind === "image" ?
        {blob: await window.ImageTools.convert(job.file, selectedFormat, job.controller.signal), name: window.ImageTools.filename(job.file.name, selectedFormat)}
        : await exportRange(job);
      if (current !== job) return;
      if (job.output) URL.revokeObjectURL(job.output);
      job.output = URL.createObjectURL(blob);
      job.link.href = job.output;
      job.link.download = exportPath({item:job.item, rules, ordinal:1}, name).name;
      job.link.hidden = false; job.link.click();
      byId("status").textContent = text("导出完成", "Exported") + " · " + job.link.download;
    } catch (error) {
      if (current === job) byId("status").textContent = error.error ? t(error.error) : error.message;
    } finally {
      if (current === job) {
        save.disabled = false;
        if (job.player) job.player.controls = true;
      }
    }
  });
  window.DeviceTools = {async open(item, sourceUrl, clipEncoder = false) {
    dispose();
    closeClip();
    closeAudioPreview();
    choose.value = "";
    panel.replaceChildren();
    save.disabled = format.disabled = true;
    const pending = {controller: new AbortController()};
    current = pending;
    byId("area").scrollIntoView({block:"start"});
    byId("status").textContent = text("正在准备所选素材…", "Preparing the selected media…");
    try {
      const prepared = await prepareDownload(sourceUrl, pending.controller.signal, () => {});
      if (current !== pending) { prepared.release(); return; }
      configure({name:prepared.name}, item.kind, {url: prepared.url + "?inline=1", prepared, item,
        serviceVideo: item.kind === "video" && clipEncoder});
    } catch (error) {
      if (current === pending) showError(byId("status"), error);
    }
  }};
  choose.addEventListener("change", () => {
    const file = choose.files[0];
    configure(file, file?.type.split("/")[0]);
  });
  window.addEventListener("pagehide", dispose);
})();
