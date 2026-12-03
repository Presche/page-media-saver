"use strict";

(() => {
  const labels = {
    video: ["视频", "Video"], image: ["图片", "Image"], gallery: ["图集", "Gallery"], direct: ["视频直链", "Direct video"], page: ["视频网页", "Video page"],
    verified: ["已有成功样本", "Verified sample"], prepared: ["找到素材，准备文件失败", "Found media, file preparation failed"],
    unavailable: ["未取得目标素材", "No matching media retrieved"]
  };
  // Each row represents the latest measured outcomes for these samples. Keep video and image results separate.
  const samples = [
    ["Instagram", "video", "v0.5", "verified", "1080 × 1920 MP4，14.9 MB。", "1080 × 1920 MP4, 14.9 MB."],
    ["X", "image", "v0.5", "verified", "单独下载取得 1365 × 2048 JPEG；混合批次中同图因代理连接失败。", "A single-link run saved a 1365 × 2048 JPEG. The proxy connection failed for the same image in a mixed batch."],
    ["Wikimedia Commons", "image", "v0.5", "verified", "600 × 400 PNG。", "600 × 400 PNG."],
    ["MDN", "direct", "v0.5", "verified", "花朵样片完整解码为 960 × 540 H.264 视频与双声道 AAC，视频时长 5.005 秒。另一次单独查找在解析时代理连接失败。", "The flower sample decoded as 960 × 540 H.264 video with stereo AAC. The video track lasted 5.005 seconds. A separate single-link check failed at the proxy during discovery."],
    ["MDN", "page", "v0.5", "verified", "修复后从同一演示页识别出 WebM 和 MP4。MP4 完整解码，与官方直链文件逐字节相同。另一次查找时代理连接失败。", "After the fix, the same demo page yielded WebM and MP4. The MP4 decoded fully and matched the direct file byte for byte. A separate attempt failed at the proxy during discovery."],
    ["W3C", "direct", "v0.5", "prepared", "Sintel 样片在准备文件时代理连接失败。", "The proxy connection failed while preparing the Sintel sample."],
    ["GitHub Octodex", "image", "v0.5", "unavailable", "读取插画页面时代理连接失败。", "The proxy connection failed while reading the illustration page."],
    ["YouTube", "video", "v0.5", "prepared", "两条视频在准备文件时返回 HTTP 403。", "Two videos returned HTTP 403 during file preparation."],
    ["YouTube", "video", "v0.5", "unavailable", "另一条视频一次未返回画质，另一次列出 8 档。尚未取得文件。", "One other video returned no formats in one run and eight in another. No file was retrieved."],
    ["Wikimedia Commons", "video", "v0.5", "prepared", "原视频文件请求返回 HTTP 429。", "The original video file request returned HTTP 429."],
    ["Instagram", "image", "v0.4", "unavailable", "图片帖返回 HTTP 401。", "The image post returned HTTP 401."],
    ["X", "video", "v0.4", "prepared", "一个帖子在准备文件时代理连接失败。", "The proxy connection failed during file preparation for one post."],
    ["X", "video", "v0.4", "unavailable", "另一视频帖返回 HTTP 500。", "Another video post returned HTTP 500."],
    ["Bilibili", "video", "v0.4", "prepared", "列出 6 个档位，随后代理连接失败。", "Six formats listed, then the proxy connection failed."],
    ["TikTok", "video", "v0.4", "prepared", "列出 4 个档位，随后代理连接失败。", "Four formats listed, then the proxy connection failed."],
    ["Vimeo", "video", "v0.4", "prepared", "播放器链接列出 4 个档位，随后代理连接失败。", "The player link listed four formats, then the proxy connection failed."],
    ["XVideos", "video", "v0.4", "unavailable", "视频页返回 HTTP 403。", "The video page returned HTTP 403."],
    ["XVideos", "gallery", "v0.4", "unavailable", "图集页返回 HTTP 403。", "The gallery page returned HTTP 403."],
    ["Pornhub", "video", "v0.4", "unavailable", "主站与 cn 子域的视频页均返回 HTTP 403。", "Video pages on the main site and cn subdomain both returned HTTP 403."],
    ["Pornhub", "gallery", "v0.4", "unavailable", "图集页返回 HTTP 403。", "The gallery page returned HTTP 403."],
    ["Facebook", "video", "v0.4", "unavailable", "提取器报告不支持该视频链接。", "The extractor reported that this video link was unsupported."],
    ["Dailymotion", "video", "v0.4", "unavailable", "读取页面时代理连接失败。", "The proxy connection failed while reading the page."],
    ["MDN", "direct", "v0.4", "unavailable", "网站与 GitHub Raw 样片链接均出现代理连接失败。", "The proxy connection failed for the site and GitHub Raw sample links."],
    ["W3Schools", "direct", "v0.4", "unavailable", "获取样片时代理连接失败。", "The proxy connection failed when fetching the sample."]
  ];

  const panel = document.getElementById("platform-checks");
  const body = document.getElementById("compat-samples");
  const filters = panel.querySelectorAll("[data-outcome]");

  const exampleLinks = {
    video: "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
    image: "https://commons.wikimedia.org/wiki/File:Example_image.png"
  };
  const field = document.getElementById("url");
  const feedback = document.getElementById("compat-feedback");
  for (const button of panel.querySelectorAll("[data-example]")) {
    button.addEventListener("click", () => {
      const sample = exampleLinks[button.dataset.example];
      const links = readLinks(field.value);
      feedback.replaceChildren();
      if (links.includes(sample)) {
        bilingual(feedback, ["输入框中已有这条样本链接。", "This sample is already in the link box."]);
        return;
      }
      if (links.length >= 8) {
        bilingual(feedback, ["每次最多查找 8 条链接。请先移除一条再添加样本。", "The limit is eight links. Remove a link before adding a sample."]);
        return;
      }
      const separator = field.value && !field.value.endsWith("\n") ? "\n" : "";
      const value = field.value + separator + sample;
      if (field.maxLength > 0 && value.length > field.maxLength) {
        bilingual(feedback, ["输入文字已达到长度上限，请先缩短分享文字。", "The link box is full. Shorten the share text first."]);
        return;
      }
      field.value = value;
      bilingual(feedback, ["已填入样本，点击「查找素材」开始。", "Sample added. Choose Find media to start."]);
      field.focus();
    });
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

  for (const [site, kind, version, outcome, zh, en] of samples) {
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
  }

  for (const button of filters) {
    button.addEventListener("click", () => {
      const outcome = button.dataset.outcome;
      for (const control of filters) control.setAttribute("aria-pressed", String(control === button));
      for (const row of body.rows) {
        const verified = row.dataset.result === "verified";
        row.hidden = (outcome === "verified" && !verified) || (outcome === "failed" && verified);
      }
    });
  }
})();
