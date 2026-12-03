"use strict";

(() => {
  const panel = element("connection");
  if (!panel) return;
  panel.hidden = false;
  const summary = element("connection-summary"), pair = element("connection-pair");
  const refresh = element("connection-refresh"), qr = element("connection-qr");
  const url = element("connection-url"), hosts = element("connection-host");
  const phoneHelp = element("connection-phone-help"), copyStatus = element("connection-copy-status");
  const checks = element("connection-checks"), checkStatus = element("connection-check-status");
  let links = [];

  function showLink(link) {
    url.value = link.url;
    url.setAttribute("aria-label", t("connectionAddress"));
    status(copyStatus);
    const matrix = link.qr;
    const context = matrix.length ? qr.getContext("2d") : null;
    qr.hidden = !context;
    status(phoneHelp, context ? "connectionLanHelp" : "connectionNoQR");
    if (!context) return;
    const moduleSize = 6;
    qr.width = qr.height = matrix.length * moduleSize;
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, qr.width, qr.height);
    context.fillStyle = "#000000";
    matrix.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) {
        if (row[x] === "1") context.fillRect(x * moduleSize, y * moduleSize, moduleSize, moduleSize);
      }
    });
  }

  function showPhone(data) {
    links = data.phoneLinks;
    pair.hidden = links.length === 0;
    status(element("connection-phone-title"), data.access === "computer" ? "connectionPhoneTitle" : "connectionAccessTitle");
    if (!links.length) {
      const mode = {lan: "connectionPhoneActive", public: "connectionPublicHelp"}[data.access]
        || (data.lanEnabled ? "connectionNoAddress" : "connectionLocalOnly");
      status(phoneHelp, mode);
      return;
    }
    const previous = url.value;
    element("connection-host-label").hidden = links.length < 2;
    hosts.replaceChildren(...links.map(link => {
      const option = document.createElement("option");
      option.value = link.url;
      option.textContent = new URL(link.url).hostname;
      return option;
    }));
    const selected = links.find(link => link.url === previous) || links[0];
    hosts.value = selected.url;
    showLink(selected);
  }

  function showChecks(data) {
    const route = {direct: "connectionDirect", reachable: "connectionProxyReady",
      unreachable: "connectionProxyDown"}[data.proxy];
    const mode = data.proxy === "unreachable" ? "connectionProxyAlert"
      : ({lan: "connectionLanActive", public: "connectionPublic"}[data.access] || route);
    status(summary, "connectionVersion", [data.version, mode], data.proxy === "unreachable");
    status(element("connection-proxy"), route, [], data.proxy === "unreachable");

    const extractors = Object.entries(data.extractors);
    const missing = extractors.filter(([, version]) => !version).map(([name]) => name);
    const extractorRow = element("connection-extractors");
    status(extractorRow, missing.length ? "connectionExtractorsMissing" : null, [missing.join(", ")], missing.length > 0);
    if (!missing.length) extractorRow.textContent = extractors.map(([name, version]) => `${name} ${version}`).join(" · ");

    const ffmpeg = element("connection-ffmpeg");
    if (data.ffmpeg === null) status(ffmpeg, "connectionFFmpegMissing", [], true);
    else {
      status(ffmpeg, data.ffmpeg ? null : "connectionReady");
      if (data.ffmpeg) ffmpeg.textContent = data.ffmpeg;
    }

    const [major, minor] = (data.runtimes.deno || "0.0").split(".").map(Number);
    const nodeMajor = Number((data.runtimes.node || "0").split(".")[0]);
    const denoReady = major > 2 || (major === 2 && minor >= 3);
    let runtime = "";
    if (nodeMajor >= 22) runtime = `Node.js ${data.runtimes.node}`;
    else if (denoReady) runtime = `Deno ${data.runtimes.deno}`;
    const js = element("connection-js");
    status(js, runtime ? null : "connectionJSRequired", [], !runtime);
    if (runtime) js.textContent = runtime;

    const missingCaptions = ["zh-Hans", "nl"].filter(tag => !data.captionLanguages.includes(tag));
    status(element("connection-captions"), missingCaptions.length ? "connectionCaptionsMissing" : "connectionCaptionsReady",
      missingCaptions.length ? [missingCaptions, data.captionLanguages] : [data.captionLanguages]);
    checks.hidden = false;
  }

  async function inspect() {
    refresh.disabled = true;
    status(checkStatus, "connectionChecking");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 16000);
    try {
      const response = await fetch("/api/connection", {cache: "no-store", signal: controller.signal});
      if (!response.ok) throw new Error("Connection status unavailable");
      const data = await response.json();
      showChecks(data);
      showPhone(data);
      status(checkStatus);
    } catch {
      pair.hidden = checks.hidden = true;
      status(phoneHelp);
      status(summary, "connectionFailed", [], true);
      status(checkStatus, "connectionFailed", [], true);
    } finally {
      clearTimeout(timeout);
      refresh.disabled = false;
    }
  }

  hosts.addEventListener("change", () => {
    const link = links.find(item => item.url === hosts.value);
    if (link) showLink(link);
  });
  element("connection-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url.value);
      status(copyStatus, "connectionCopied");
    } catch {
      url.focus();
      url.select();
      status(copyStatus, "connectionSelect");
    }
  });
  element("language").addEventListener("click", () => url.setAttribute("aria-label", t("connectionAddress")));
  refresh.addEventListener("click", inspect);
  status(summary, "connectionChecking");
  void inspect();
})();
