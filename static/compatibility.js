"use strict";

(() => {
  const labels = {
    video: ["视频", "Video"], image: ["图片", "Image"], gallery: ["图集", "Gallery"], direct: ["视频直链", "Direct video"], page: ["视频网页", "Video page"],
    audio: ["音频", "Audio"], subtitle: ["字幕", "Captions"], file: ["文件", "File"], stream: ["视频流", "Video stream"],
    verified: ["已有成功样本", "Verified sample"], prepared: ["找到素材，准备文件失败", "Found media, file preparation failed"],
    unavailable: ["未取得目标素材", "No matching media retrieved"]
  };
  // Each row represents the latest measured outcomes for these samples. Keep video and image results separate.
  const samples = [
    ["Instagram", "video", "v0.5", "verified", "公开 Reel 已下载并完整解码为 720 × 1280 MP4，含 VP9 视频和 AAC 音轨，共 9,716,418 字节。", "A public Reel downloaded and decoded in full as a 720 × 1280 MP4 with VP9 video and AAC audio (9,716,418 bytes)."],
    ["Instagram", "image", "v0.5", "verified", "已下载页面公开提供的分享预览图，384 × 384 JPEG，共 15,379 字节。帖子提取请求返回 HTTP 401，原图未能验证。", "The page's public share preview downloaded as a 384 × 384 JPEG (15,379 bytes). The post extractor received HTTP 401, so the original image remains unverified."],
    ["X", "video", "v0.5", "verified", "公开视频提供 180p、360p 和 720p。720p MP4 完整解码，含 H.264 视频和 AAC 音轨，共 7,761,912 字节。", "A public post offered 180p, 360p and 720p. The 720p MP4 decoded in full with H.264 video and AAC audio (7,761,912 bytes)."],
    ["X", "image", "v0.5", "verified", "单独下载取得 1365 × 2048 JPEG；混合批次中同图因代理连接失败。", "A single-link run saved a 1365 × 2048 JPEG. The proxy connection failed for the same image in a mixed batch."],
    ["Wikimedia Commons", "image", "v0.5", "verified", "600 × 400 PNG 曾完整下载。本轮同一原图返回 HTTP 429 和重试时间。", "A 600 × 400 PNG downloaded successfully. A later request for the same original returned HTTP 429 with a retry time."],
    ["Wikimedia Commons", "gallery", "v0.5", "verified", "Apollo 11 页面两张 JPEG 完整下载并解码，最大 4,250 × 4,250。", "Two Apollo 11 gallery JPEGs downloaded and decoded, up to 4,250 × 4,250."],
    ["Wikimedia Commons", "audio", "v0.5", "verified", "9,036 字节的 Ogg 原音频完整解码。", "A 9,036-byte original Ogg audio file decoded in full."],
    ["MDN", "direct", "v0.5", "verified", "花朵样片完整解码为 960 × 540 H.264 视频与双声道 AAC，视频时长 5.005 秒。另一次单独查找在解析时代理连接失败。", "The flower sample decoded as 960 × 540 H.264 video with stereo AAC. The video track lasted 5.005 seconds. A separate single-link check failed at the proxy during discovery."],
    ["MDN", "page", "v0.5", "verified", "修复后从同一演示页识别出 WebM 和 MP4。MP4 完整解码，与官方直链文件逐字节相同。另一次查找时代理连接失败。", "After the fix, the same demo page yielded WebM and MP4. The MP4 decoded fully and matched the direct file byte for byte. A separate attempt failed at the proxy during discovery."],
    ["MDN", "audio", "v0.5", "verified", "音频演示网页和 MP3 直链获得同一个文件，39,868 字节。", "The audio demo page and direct URL returned the same 39,868-byte MP3."],
    ["W3C", "direct", "v0.5", "verified", "Sintel MP4 和 Big Buck Bunny OGV 样片均完整解码。", "The Sintel MP4 and Big Buck Bunny OGV samples both decoded in full."],
    ["ACT Rules", "subtitle", "v0.5", "verified", "380 字节的 WebVTT 字幕验证通过。", "Validated a 380-byte WebVTT caption file."],
    ["Apple Developer", "stream", "v0.5", "verified", "公开 HLS 样片合并为 MP4，约 40 MB，完整解码。", "A public HLS sample merged into a roughly 40 MB MP4 and decoded in full."],
    ["DASH-IF", "stream", "v0.5", "verified", "参考播放器的 Big Buck Bunny DASH 样片合并为 MP4，约 37 MB，完整解码。", "The Big Buck Bunny sample from the DASH-IF reference player merged into a roughly 37 MB MP4 and decoded in full."],
    ["PDF.js", "file", "v0.5", "verified", "下载并验证了 Mozilla 的示例 PDF。", "Downloaded and validated Mozilla's example PDF."],
    ["GitHub", "file", "v0.5", "verified", "无扩展名的归档链接保存为 webvtt-main.zip，ZIP 校验通过。", "The archive URL saved as webvtt-main.zip without a file extension in the link. ZIP validation passed."],
    ["Blender", "file", "v0.5", "verified", "完整下载约 70 MB 的 Classroom ZIP，归档校验和末尾字节范围验证通过。", "The roughly 70 MB Classroom archive passed both ZIP validation and an end-of-file byte-range check."],
    ["Freesound", "audio", "v0.5", "verified", "公开 MP3 与 Ogg 预览下载成功。该样本的原始 WAV 需登录。", "Public MP3 and Ogg previews downloaded successfully. The source WAV for this sample requires sign-in."],
    ["Internet Archive", "audio", "v0.5", "verified", "同一公开朗读作品的 64 kb/s 和 128 kb/s MP3 均完整解码。", "Both the 64 kb/s and 128 kb/s MP3s for a public recording decoded in full."],
    ["GitHub Octodex", "image", "v0.5", "unavailable", "读取插画页面时代理连接失败。", "The proxy connection failed while reading the illustration page."],
    ["YouTube", "video", "v0.5", "verified", "短片完成下载、音视频合并及解码，另有样本未返回可用画质。", "One short video downloaded, merged and decoded. Another sample did not return usable formats."],
    ["YouTube", "subtitle", "v0.5", "verified", "两条视频各下载了英语、简体中文、荷兰语三个 360p MP4。翻译字幕请求返回 HTTP 429 时使用本机翻译。六个文件均完整解码，读回字幕确认了语种及 414、79 个有文字的时间段。", "Two videos each downloaded as 360p MP4 with English, Simplified Chinese and Dutch captions. HTTP 429 on the translated tracks triggered local translation. All six files decoded in full. Reading back the subtitles verified the languages and all 414 and 79 timed text cues respectively."],
    ["Wikimedia Commons", "video", "v0.5", "prepared", "原视频文件请求返回 HTTP 429。", "The original video file request returned HTTP 429."],
    ["X", "video", "v0.5", "unavailable", "另一条旧帖子可以读取。请求其视频卡片时，amp.twimg.com 返回 HTTP 500，未取得媒体地址。", "Another post loaded, but its legacy video card on amp.twimg.com returned HTTP 500 before a media URL was available."],
    ["Bilibili", "video", "v0.5", "unavailable", "测试视频在查找时返回 HTTP 412。", "The tested video returned HTTP 412 during discovery."],
    ["TikTok", "video", "v0.5", "prepared", "样本列出了画质，准备文件时返回 HTTP 403。", "The sample listed quality options but returned HTTP 403 during file preparation."],
    ["Vimeo", "video", "v0.5", "prepared", "播放器样本的音视频流使用 SAMPLE-AES；另一网页样本要求登录。", "The player sample uses SAMPLE-AES for its streams. Another page sample requires sign-in."],
    ["XVideos", "video", "v0.5", "unavailable", "修正请求中的端口后，视频页可以打开。提取器未在该页找到可下载的视频格式。", "After the request port was corrected, the video page loaded. The extractor found no downloadable video formats on that page."],
    ["XVideos", "gallery", "v0.5", "unavailable", "本次测试的图集页返回 HTTP 404。", "The tested gallery page returned HTTP 404."],
    ["Pornhub", "video", "v0.5", "unavailable", "主站与 cn 子域的视频页可读取。两条样本的取流请求返回 HTTP 410，页面声明的 MP4 地址也返回 HTTP 404。", "The main site and cn pages loaded. Stream requests returned HTTP 410 for both samples, and the page-declared MP4 returned HTTP 404."],
    ["Pornhub", "gallery", "v0.5", "unavailable", "图集页面可读取。获取该图集的照片时，提取器报告 HTTP 404 和 410，未取得图集文件。", "The gallery HTML loaded, but the extractors reported HTTP 404 and 410 before any gallery file was retrieved."],
    ["Facebook", "video", "v0.4", "unavailable", "提取器报告不支持该视频链接。", "The extractor reported that this video link was unsupported."],
    ["Dailymotion", "video", "v0.4", "unavailable", "读取页面时代理连接失败。", "The proxy connection failed while reading the page."],
    ["MDN", "direct", "v0.4", "unavailable", "网站与 GitHub Raw 样片链接均出现代理连接失败。", "The proxy connection failed for the site and GitHub Raw sample links."],
    ["W3Schools", "direct", "v0.4", "unavailable", "获取样片时代理连接失败。", "The proxy connection failed when fetching the sample."]
  ];

  const panel = document.getElementById("platform-checks");
  const body = document.getElementById("compat-samples");
  const filters = panel.querySelectorAll("[data-outcome]");
  const search = document.getElementById("compat-search");
  const count = document.getElementById("compat-count");
  const table = document.getElementById("compat-table");
  const language = document.getElementById("language");
  let outcomeFilter = "all";

  function normalize(value) {
    return value.normalize("NFKC").toLowerCase();
  }

  function bilingual(container, [zh, en]) {
    for (const [language, text] of [["zh", zh], ["en", en]]) {
      const span = document.createElement("span");
      span.className = language;
      if (language === "en") span.lang = "en";
      span.textContent = text;
      container.append(span);
    }
  }

  const entries = samples.map(([site, kind, version, outcome, zh, en]) => {
    const row = document.createElement("tr");
    row.dataset.result = outcome;
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = site;
    const meta = document.createElement("small");
    meta.className = "compat-meta";
    bilingual(meta, labels[kind].map(type => type + " · " + version));
    heading.append(meta);
    const cell = document.createElement("td");
    const result = document.createElement("span");
    result.className = "compat-outcome";
    bilingual(result, labels[outcome]);
    cell.append(result);
    bilingual(cell, [zh, en]);
    row.append(heading, cell);
    body.append(row);
    const text = normalize([site, ...labels[kind], version, ...labels[outcome], zh, en].join(" "));
    return {row, text, outcome};
  });

  function filterEntries() {
    const query = normalize(search.value).trim().split(/\s+/u).filter(Boolean);
    let visible = 0;
    for (const {row, text, outcome} of entries) {
      const matchesOutcome = outcomeFilter === "all" || (outcome === "verified") === (outcomeFilter === "verified");
      row.hidden = !matchesOutcome || !query.every(term => text.includes(term));
      if (!row.hidden) visible++;
    }
    table.hidden = visible === 0;
    count.replaceChildren();
    bilingual(count, visible ? [`${visible} 条记录`, `${visible} ${visible === 1 ? "entry" : "entries"}`]
      : ["没有匹配的实测记录。", "No matching test results."]);
  }

  for (const button of filters) {
    button.addEventListener("click", () => {
      outcomeFilter = button.dataset.outcome;
      for (const control of filters) control.setAttribute("aria-pressed", String(control === button));
      filterEntries();
    });
  }
  search.addEventListener("input", filterEntries);
  language.addEventListener("click", () => {
    const english = document.documentElement.lang !== "en";
    document.documentElement.lang = english ? "en" : "zh-CN";
    document.title = english ? "Platform test history · Page Media Saver" : "平台实测记录 · Page Media Saver";
    language.lang = english ? "zh-CN" : "en";
    language.textContent = english ? "简体中文" : "English";
    search.placeholder = english ? "e.g. YouTube or 429" : "例如 YouTube 或 429";
  });
  filterEntries();
})();
