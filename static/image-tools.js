/* Image processing runs on the device displaying the workspace. */
(() => {
  "use strict";

  const maxBytes = 64 * 1024 * 1024;
  const maxPixels = 40_000_000;
  const extensions = { jpeg: "jpg", png: "png", webp: "webp" };

  function failure(code) {
    return Object.assign(new Error(code), {error: code});
  }

  function checkSignal(signal) {
    if (signal?.aborted) throw signal.reason || new DOMException("Aborted", "AbortError");
  }

  function outputFormat(value) {
    const format = String(value).toLowerCase().replace(/^image\//, "");
    if (format === "original") return format;
    if (format === "jpg") return "jpeg";
    if (!Object.hasOwn(extensions, format)) throw failure("imageEncode");
    return format;
  }

  function filename(name, format) {
    format = outputFormat(format);
    if (format === "original") return name;
    const stem = String(name || "image").replace(/\.(?:avif|bmp|gif|heic|heif|ico|jpe?g|jfif|jxl|png|svg|tiff?|webp)$/i, "");
    return (stem || "image") + "." + extensions[format];
  }

  function matchesSize(item, minWidth = 0, minHeight = 0) {
    if (item.kind !== "image") return true;
    return (!(minWidth > 0) || item.width >= minWidth) &&
      (!(minHeight > 0) || item.height >= minHeight);
  }

  function loadImage(url, signal) {
    checkSignal(signal);
    return new Promise((resolve, reject) => {
      const image = new Image();
      function clean() {
        image.onload = image.onerror = null;
        signal?.removeEventListener("abort", abort);
      }
      function abort() {
        clean();
        image.removeAttribute("src");
        reject(signal.reason || new DOMException("Aborted", "AbortError"));
      }
      image.onload = () => {
        clean();
        if (image.naturalWidth && image.naturalHeight) resolve(image);
        else reject(failure("imageDecode"));
      };
      image.onerror = () => { clean(); reject(failure("imageDecode")); };
      signal?.addEventListener("abort", abort, {once: true});
      image.src = url;
    });
  }

  async function measureMissing(items, sourceUrl, signal, onProgress) {
    checkSignal(signal);
    const unknown = items.filter(item => item.kind === "image" && !(item.width > 0 && item.height > 0));
    let cursor = 0, measured = 0;
    async function measure() {
      while (cursor < unknown.length) {
        checkSignal(signal);
        const item = unknown[cursor++];
        try {
          const image = await loadImage(sourceUrl(item), signal);
          checkSignal(signal);
          item.width = image.naturalWidth;
          item.height = image.naturalHeight;
          measured++;
        } catch {
          checkSignal(signal);
          continue;
        }
        onProgress?.(item);
      }
    }
    await Promise.all(Array.from({length: Math.min(3, unknown.length)}, measure));
    return measured;
  }

  async function withImage(blob, signal, action) {
    checkSignal(signal);
    if (!blob?.size) throw failure("imageDecode");
    if (blob.size > maxBytes) throw failure("imageTooLarge");
    let bitmap, objectUrl;
    try {
      if (typeof createImageBitmap === "function") {
        // Fallback for formats supported by <img> but unavailable through ImageBitmap.
        try { bitmap = await createImageBitmap(blob); } catch { checkSignal(signal); }
      }
      checkSignal(signal);
      let image = bitmap;
      if (!image) {
        objectUrl = URL.createObjectURL(blob);
        image = await loadImage(objectUrl, signal);
      }
      checkSignal(signal);
      const width = bitmap ? bitmap.width : image.naturalWidth;
      const height = bitmap ? bitmap.height : image.naturalHeight;
      if (!width || !height) throw failure("imageDecode");
      return await action(image, width, height);
    } finally {
      bitmap?.close();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    }
  }

  function probe(blob, signal) {
    return withImage(blob, signal, (_, width, height) => ({width, height}));
  }

  async function convert(blob, format, signal) {
    format = outputFormat(format);
    checkSignal(signal);
    if (format === "original") return blob;
    const mime = "image/" + format;
    return withImage(blob, signal, async (image, width, height) => {
      if (width * height > maxPixels) throw failure("imageTooLarge");
      const canvas = document.createElement("canvas");
      try {
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        if (!ctx) throw failure("imageEncode");
        if (format === "jpeg") {
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 0, width, height);
        }
        ctx.drawImage(image, 0, 0);
        const output = await new Promise(resolve => canvas.toBlob(resolve, mime, 0.92));
        checkSignal(signal);
        // Browsers may silently emit PNG when the requested encoder is unavailable.
        if (output?.type !== mime || !output.size) throw failure("imageEncode");
        return output;
      } catch (error) {
        checkSignal(signal);
        throw failure("imageEncode");
      } finally {
        canvas.width = canvas.height = 0;
      }
    });
  }

  globalThis.ImageTools = Object.freeze({matchesSize, measureMissing, probe, convert, filename, maxBytes, maxPixels});
})();
