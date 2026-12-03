"use strict";

const strings = {
  zh: {
    noClipEncoder: "可预览原文件、查找和导出字幕。导出视频或音频片段需要在运行服务的电脑上安装 FFmpeg。",
    captionsOnly: "当前画质需要 FFmpeg 才能准备视频。可以先查找字幕并导出选段 VTT。",
    stoppedEmpty: "已停止查找。",
    stopScan: "停止等待", stoppedScan: "已停止等待，已返回的素材仍可下载。", interruptedScan: "接收结果时连接中断，已返回的素材仍可下载。",
    scanProgress: (done, count) => `已处理 ${done} / ${count}`,
    collectStage: "查找素材",
    prepareStage: "准备文件",
    saveStage: "保存文件",
    packStage: "打包 ZIP",
    clipStage: "导出片段",
    serviceStatus: code => `下载器服务返回 HTTP ${code}。请确认服务仍在运行，再重新查找素材。`,
    sourceCheckPage: "打开来源页，确认这条素材目前可公开访问。",
    sourceAuthenticate: "来源要求身份验证。若只有登录后才能打开，请换用可公开访问的链接。",
    sourceCheckFile: "打开来源页，查看是否提供可下载的公开文件。",
    sourceNewLink: "请从当前来源页复制最新的素材链接。",
    sourceWait: "请稍后再试。",
    sourceRetryAfter: seconds => `来源返回的重试间隔为 ${seconds} 秒。`,
    sourceRateLimit: media => media ? `来源限制了${media}请求（HTTP 429）。` : "来源暂时限制了请求（HTTP 429）。",
    sourceCaptionFallback: "可改用原始字幕，或选择「不合并字幕」。",
    downloadOriginalCaptions: name => `改用${name}原始字幕下载`,
    downloadWithoutCaptions: "仅下载视频和原声",
    downloadWithLocalCaptions: "导入本机字幕（SRT / VTT）",
    captionTranslationFailed: "从英语原字幕生成所选语言时失败。可导入自己的字幕，或选择原始字幕。",
    originalCaptionLimited: "来源也限制了英语原字幕（HTTP 429），这次未能生成所选语言的字幕。",
    captionInvalid: "请选择含有效时间轴的 UTF-8 SRT 或 VTT 字幕。",
    captionTooLarge: "字幕超过 2 MiB 或条数限制。",
    sourceRateRetrying: ({retryAfter, sourceStage}) => t("sourceRateLimit", sourceStageLabel(sourceStage)) +
      (retryAfter > 0 ? `将在 ${retryAfter} 秒后自动重试。` : "正在等待自动重试。"),
    folderRateLimited: (index, count, progress) => t("sourceRateRetrying", progress),
    noResultDetails: "本次未取得素材，原因见下方的链接提示。",
    connectionChecking: "正在检查下载服务…",
    connectionFailed: "无法取得服务状态，请重新检查。",
    connectionVersion: (version, mode) => `v${version} · ${t(mode)}`,
    connectionDirect: "直连",
    connectionProxyReady: "电脑的代理端口可连接",
    connectionProxyDown: "电脑上的代理端口无法连接。检查代理软件后重新检查。",
    connectionProxyAlert: "代理端口未连接",
    connectionLanActive: "已通过局域网连接",
    connectionPublic: "已通过 HTTPS 连接",
    connectionLanHelp: "手机连同一个 Wi‑Fi，用相机扫码。请让电脑上的下载服务保持运行。",
    connectionPhoneTitle: "手机扫码",
    connectionAccessTitle: "工作台连接",
    connectionPhoneActive: "已连接到运行下载服务的电脑。可以在这部手机上粘贴链接并保存文件。",
    connectionLocalOnly: "当前仅限电脑本机访问。Windows 双击 Start-Windows.cmd 可开启局域网访问，也可用 --lan 启动。",
    connectionNoAddress: "未找到局域网地址。请接入 Wi‑Fi 或网线，再点「重新检查」。",
    connectionNoQR: "二维码暂不可用。手机连同一个 Wi‑Fi 后，可手动输入下方地址。",
    connectionPublicHelp: "手机可在浏览器打开当前的 HTTPS 地址。",
    connectionCopy: "复制地址",
    connectionCopied: "已复制地址",
    connectionSelect: "地址已选中，可手动复制。",
    connectionRefresh: "重新检查",
    connectionAddress: "手机访问地址",
    connectionReady: "可用",
    connectionExtractorsMissing: names => `缺少 ${names}。Windows 可用启动器补装组件。`,
    connectionFFmpegMissing: "FFmpeg 不可用。安装后可启用高清音画合并、剪辑和字幕嵌入。",
    connectionJSRequired: "需要 Node.js 22+ 或 Deno 2.3+。重启服务后生效。",
    connectionCaptionsReady: tags => tags.map(tag => captionOptionLabel({targetLanguage: tag})).join("、"),
    connectionCaptionsMissing: (missing, ready) => `${ready.length ? "已就绪 " + t("connectionCaptionsReady", ready) + "。 " : ""}缺少 ${t("connectionCaptionsReady", missing)}，可按项目说明安装语言包。`,

    subtitle: "字幕",
    originalImage: "原格式",
    groupNone: "同一目录",
    groupType: "按素材类型",
    groupSite: "按来源网站",
    groupDate: "按日期",
    imageDecode: "浏览器无法解码这张图片，请尝试下载原格式。",
    imageTooLarge: "图片超过本机转换上限，请下载原图。",
    imageEncode: "浏览器无法生成此图片格式。",
    measuring: "正在读取缺少的原图尺寸…",
    unknownCaptionLanguage: "未知语言",
    attachSubtitle: "合并字幕",
    noEmbeddedSubtitle: "不合并字幕",
    subtitleEncoder: "合并字幕需要 FFmpeg",
    subtitleFormatUnavailable: "当前格式无法合并字幕",
    subtitle_merge_failed: "无法合并所选字幕。可换一条字幕，或选择不合并字幕。",
    embeddingSubtitles: "正在合并字幕…",
    translatingSubtitles: "正在本机翻译字幕…",
    groupedTruncated: (media, subtitles) => `已列出 ${media} 个素材和 ${subtitles} 条可选视频字幕，部分结果未列出。`,

    clipAction: "截取片段",
    closeClip: "收起剪辑",
    clipHelp: "时间可填分:秒或秒数，每段最多 5 分钟。导出使用卡片上选定的画质。",
    clipStart: "起点",
    clipEnd: "终点",
    markTime: "取当前时间",
    previewRange: "播放选段",
    exportVideo: "导出 MP4",
    exportAudio: "只导出音频",
    openingClip: "正在准备完整视频…",
    openingPreview: "正在加载视频预览…",
    exportingRange: "正在读取并编码所选片段…",
    exportingClip: "正在编码片段…",
    clipDone: "片段已就绪，已请求浏览器保存。",
    clipManual: "浏览器无法预览此格式。可输入时间导出片段。",
    clip_range: "请检查起点和终点。片段须在原视频内，最长 5 分钟。",
    clip_failed: "片段导出失败，请检查所选格式或缩短范围。",
    clip_no_audio: "该视频没有可导出的音轨。",
    clip_large: "片段超过 128 MiB，请缩短范围。",
    clip_busy: "已有片段正在导出，请稍后重试。",
    viewImage: "查看大图",
    previewImage: name => `预览图片 · ${name}`,
    videoCoverName: name => `视频封面 · ${name}`,
    sharedImagePreviewName: name => `分享预览图 · ${name}`,
    audioPreviewName: name => `公开试听版 · ${name}`,
    previewLoading: "正在加载图片…",
    previewUnavailable: "图片预览不可用，仍可尝试下载原文件。",
    previewThumbnail: "当前显示缩略图，仍可尝试下载原图。",
    closePreview: "收起预览",
    previousImage: "上一张",
    nextImage: "下一张",
    downloadImage: "下载图片",
    title: "网页素材下载器",
    heading: "下载视频、原图和音轨",
    urlLabel: "粘贴链接或分享文字",
    linkHelp: "一次最多 8 条链接。在下方预览图片、试听音轨，或选择画质下载视频。",
    scan: "查找素材",
    scanning: "正在读取网页…",
    noResults: "这批链接里没有找到可下载的文件。",
    collection: "素材集合",
    linkReports: count => `${count} 条链接有处理提示`,
    linkIssue: (index, source, reason) => `第 ${index} 条${source ? ` · ${source}` : ""} · ${reason}`,
    too_many_links: max => `每次可以查找 1 到 ${max || 8} 条链接。`,
    collection_busy: "已有查找任务正在运行，请稍后重试。",
    provider_dependency: name => `运行电脑还需要安装 ${name}。`,
    provider_timeout: "解析超时，请稍后重试。",
    provider_failed: detail => `提取器处理失败${detail ? `（${detail}）` : ""}。`,
    provider_start_failed: "无法启动提取器进程。",
    provider_process_failed: code => `提取器进程退出，退出码 ${code}。`,
    provider_output_invalid: "提取器返回了无法读取的结果。",
    source_verification: "来源网站要求进行人工访问验证。",
    source_age_restricted: "来源网站要求验证年龄。",
    source_login_required: "来源网站要求登录或相应的访问权限。",
    source_region_restricted: "来源网站返回了地区访问限制。",
    source_unavailable: "来源网站报告该视频不可用。",
    source_certificate_failed: "与来源建立 HTTPS 连接时，证书验证失败。",
    source_tls_failed: "与来源建立 HTTPS 连接时，TLS 握手失败。",
    source_timeout: "连接来源网站超时。",
    source_connection_failed: "连接来源网站时连接中断或被拒绝。",
    provider_javascript: "提取器缺少可用的 JavaScript 运行时或所需脚本组件。",
    source_no_formats: "来源网站没有返回可下载的视频档位。",
    route_proxy: "本次使用本机代理",
    route_direct: "本次使用直连",
    no_media: "这条链接没有返回可下载的文件。",
    stream_encrypted: "来源对这个分段流使用了加密，无法保存此版本。",
    stream_unsupported: "这个分段流格式目前无法保存。",
    ffmpeg_required: "需要 FFmpeg",
    quality: "下载画质",
    audioTrack: "音轨",
    audioChannels: count => count === 1 ? "单声道" : count === 2 ? "立体声" : `${count} 声道`,
    drc: "动态范围压缩",
    extractAudio: "无损提取",
    audio_extract_failed: "无法从视频中提取所选音轨。",
    seekAudio: "播放进度", pauseAudio: "暂停", playAudio: "播放", muteAudio: "静音", unmuteAudio: "取消静音", saveAudio: "下载音轨",
    listen: "试听",
    closeListen: "收起试听",
    preparingAudio: "正在准备试听…",
    unsupportedAudio: "浏览器无法播放此音轨，可以下载后用播放器打开。",
    nativeExtractingAudio: "正在提取原始音轨",
    folderExtractingAudio: (index, count) => `正在提取第 ${index} / ${count} 个文件的音轨…`,
    ffmpegHint: "合并高清音视频或从视频中提取音轨需要 FFmpeg。",
    server_outdated: "下载器进程还在运行旧版。请重启服务，再查找素材以使用新版下载功能。",
    direct_video: "声画合一",
    direct_source: "直连视频源",
    separate_audio: "合并音轨",
    video_only: "仅画面",
    transcoded: "转码生成",
    merge_failed: "无法合并原视频和音轨。",
    transcode_failed: "无法生成所选画质。",
    truncated: (shown, total) => `发现 ${total} 个素材，显示前 ${shown} 个。`,
    filterLabel: "文件类型",
    all: "全部",
    image: "图片",
    video: "视频",
    audio: "音频",
    file: "文件",
    filterEmpty: "此类型暂无素材。",
    select: "选择当前列表",
    clear: "清除选择",
    selectItem: name => `选择 ${name}`,
    selected: number => `已选 ${number} 项`,
    selectLimit: number => `每次最多选择 ${number} 项。`,
    download: "下载",
    downloadItem: name => `下载 ${name}`,
    downloadSelected: "下载选中",
    nativeQueued: "等待下载",
    nativePreparing: "正在准备下载",
    refreshingSource: "正在从原视频页重新获取所选画质的下载地址",
    restartingSource: "来源的续传信息发生变化，正在从头读取所选画质",
    nativeDownloading: data => `已从来源接收 ${sizeLabel(data.bytes)}${data.segmentsTotal ? ` · 分段 ${data.segmentsDone} / ${data.segmentsTotal}` : ""}`,
    nativeMerging: "正在合并视频和音轨",
    nativeTranscoding: "正在转换画质",
    nativeReady: "文件已就绪，已请求浏览器下载。",
    nativeReadyTranslated: tag => `${captionOptionLabel({targetLanguage: tag})}字幕已在本机翻译，已请求浏览器下载。`,
    taskReady: "文件已就绪。",
    taskReadyTranslated: tag => `${captionOptionLabel({targetLanguage: tag})}字幕已在本机翻译，文件已就绪。`,
    taskRemove: "移除任务",
    taskRetry: "重试下载",
    taskSave: "下载文件",
    saveAgain: "重新下载",
    download_expired: "下载已过期，请再次点击素材卡上的下载。",
    download_busy: "下载队列已满，请稍后重试。",
    disk_full: "运行服务的电脑磁盘空间不足。",
    source_changed: "恢复下载时来源返回了不同的文件，请重新查找素材。",
    saveFolder: "保存到文件夹",
    cancelFolder: "取消保存",
    folderChoosing: "请选择保存文件夹。",
    retryFolder: "只重试失败项",
    retryChooseFolder: "重新选择文件夹并重试失败项",
    folderRetryBatch: (saved, count, active, failed) => `正在重试失败项 · 已补存 ${saved} / ${count} 个文件 · ${active} 个进行中${failed ? ` · ${failed} 个失败` : ""}`,
    folderRetryDone: (saved, total) => `已补存 ${saved} 个文件，本批累计已保存 ${total} 个。`,
    folderBatch: (saved, count, active, failed) => `已保存 ${saved} / ${count} 个文件 · ${active} 个进行中${failed ? ` · ${failed} 个失败` : ""}`,
    folderQueued: "等待下载",
    folderFileSaved: name => `已保存 · ${name}`,
    folderRetry: "连接中断，正在重新接收文件…",
    folderPreparing: (index, count) => `正在准备第 ${index} / ${count} 个文件…`,
    folderDownloading: (index, count, { bytes, segmentsDone, segmentsTotal }) =>
      `正在从来源下载第 ${index} / ${count} 个文件 · 已接收 ${sizeLabel(bytes)}${segmentsTotal ? ` · 分段 ${segmentsDone} / ${segmentsTotal}` : ""}`,
    folderMerging: (index, count) => `正在合并第 ${index} / ${count} 个文件的视频和音频…`,
    folderTranscoding: (index, count) => `正在转换第 ${index} / ${count} 个文件的画质…`,
    folderReady: (index, count) => `正在准备写入第 ${index} / ${count} 个文件…`,
    folderWriting: (index, count, { bytes, total }) =>
      `正在写入第 ${index} / ${count} 个文件 · ${sizeLabel(bytes)}${total ? ` / ${sizeLabel(total)}` : ""}`,
    folderFinishing: (index, count) => `正在完成第 ${index} / ${count} 个文件的保存…`,
    folderCancelling: "正在取消保存…",
    folderCancelled: count => count ? `已取消保存，已完成的 ${count} 个文件保留在所选文件夹。` : "已取消保存。",
    folderDone: count => `已保存 ${count} 个文件到所选文件夹。`,
    folderPartial: (saved, failed) => `已保存 ${saved} 个文件，${failed} 个失败。`,
    folderError: "无法写入所选文件夹。",
    folderPermission: "浏览器无法访问所选文件夹，请检查写入权限。",
    folderNoSpace: "所选文件夹的磁盘空间不足。释放空间或选择其他磁盘后再试。",
    folderInterrupted: "文件传输中断，请重试。",
    download_cancelled: "下载已取消。",
    pack: "打包 ZIP",
    packing: "正在下载并打包…",
    saveZip: "保存 ZIP",
    zipReady: (saved, skipped) => skipped
      ? `ZIP 已就绪，包含 ${saved} 个文件，另有 ${skipped} 个未下载。详情见压缩包内的记录。`
      : `ZIP 已就绪，包含 ${saved} 个文件。`,
    invalid_url: "请输入完整的 HTTP 或 HTTPS 链接。",
    private_address: "域名或跳转目标解析到了非公网地址。请检查运行下载器的电脑的 DNS 或代理。",
    reserved_dns_address: "DNS 返回了 Fake-IP，下载器未取得来源的公网地址。请启动本机 HTTP 代理，再用自动代理模式重启下载器。",
    proxy_failed: "本机 HTTP 代理连接失败。请确认代理已开启，且端口正确。",
    proxy_dns_failed: "已连接本机代理，但通过代理查询公网 DNS 失败。",
    proxy_port_unsupported: "代理模式支持 HTTP 和 HTTPS 的标准端口。",
    dns_failed: "无法解析网站地址。请检查链接和运行电脑的网络连接。",
    upstream_failed: "读取网站或文件失败。请稍后重试。",
    upstream_status: status => status === 410
      ? "来源服务返回 HTTP 410，该地址当前不可用。"
      : `来源服务返回了 HTTP ${status}。`,
    page_too_large: "网页源文件过大。可以改用媒体文件直链。",
    unsupported_page: "这个地址未返回网页或支持的图片、视频文件。",
    redirect_failed: "链接重定向失败。请使用最终网页地址。",
    unsupported_encoding: "来源服务器使用了当前版本无法读取的传输编码。",
    unsupported_media: detail => detail?.received
      ? `准备${t(detail.expected)}时，来源返回了${detail.received === "text/html" ? "网页" : ` ${detail.received} 响应`}。`
      : "来源未返回所选类型的文件。请检查素材链接。",
    empty_media: "来源文件为空。",
    expired_scan: "此次查找的结果已过期。请重新查找素材。",
    too_large: limit => `文件超出了本次下载的容量上限${limit ? `（${limit} MiB）` : ""}。`,
    invalid_selection: "选择的文件或画质无效，请重新查找。",
    archive_empty: "所选文件均未能下载。",
    busy: "已有打包任务正在运行。请稍后重试。",
    requestError: "请求失败。请检查应用是否仍在运行。",
  },
  en: {
    noClipEncoder: "Preview and captions are available. To encode a video or audio clip, install FFmpeg on the computer running the service.",
    captionsOnly: "This quality needs FFmpeg to prepare the video. You can still search captions and export a VTT for the selected range.",
    stoppedEmpty: "Search stopped.",
    stopScan: "Stop waiting", stoppedScan: "Stopped waiting. Returned items are still available.", interruptedScan: "The connection ended early. Returned items are still available.",
    scanProgress: (done, count) => `Sources processed ${done} / ${count}`,
    collectStage: "Find media",
    prepareStage: "Prepare file",
    saveStage: "Save file",
    packStage: "Create ZIP",
    clipStage: "Export clip",
    serviceStatus: code => `The download service returned HTTP ${code}. Check that the service is running, then scan again.`,
    sourceCheckPage: "Open the source page and check that the item is publicly accessible.",
    sourceAuthenticate: "The site requires authentication. If the link only opens after sign-in, use a publicly accessible link.",
    sourceCheckFile: "Open the source page and check for an available public download.",
    sourceNewLink: "Copy a current media link from the source page.",
    sourceWait: "Try again later.",
    sourceRetryAfter: seconds => `The source returned a retry interval of ${seconds} seconds.`,
    sourceRateLimit: media => media ? `The source rate-limited requests for ${media.toLowerCase()} (HTTP 429).` : "The source temporarily rate-limited requests (HTTP 429).",
    sourceCaptionFallback: "You can select an original caption track or choose No embedded subtitles.",
    downloadOriginalCaptions: name => `Download with original ${name} captions`,
    downloadWithoutCaptions: "Download video and audio only",
    downloadWithLocalCaptions: "Use a local subtitle file (SRT / VTT)",
    captionTranslationFailed: "Could not translate the original English captions. You can import subtitles or choose the original track.",
    originalCaptionLimited: "The source also rate-limited the original English captions (HTTP 429). The selected translation could not be generated.",
    captionInvalid: "Choose a UTF-8 SRT or VTT subtitle file with valid timings.",
    captionTooLarge: "The subtitle file exceeds 2 MiB or the cue limit.",
    sourceRateRetrying: ({retryAfter, sourceStage}) => t("sourceRateLimit", sourceStageLabel(sourceStage)) +
      (retryAfter > 0 ? ` Retrying automatically in ${retryAfter} seconds.` : " Waiting to retry automatically."),
    folderRateLimited: (index, count, progress) => t("sourceRateRetrying", progress),
    noResultDetails: "No media was retrieved. See the link details below.",
    connectionChecking: "Checking the download service…",
    connectionFailed: "Could not read the service status. Check again.",
    connectionVersion: (version, mode) => `v${version} · ${t(mode)}`,
    connectionDirect: "Direct connection",
    connectionProxyReady: "Host proxy port reachable",
    connectionProxyDown: "The host's proxy port is unreachable. Check the proxy app and try again.",
    connectionProxyAlert: "Proxy port unreachable",
    connectionLanActive: "Connected over the local network",
    connectionPublic: "Connected over HTTPS",
    connectionLanHelp: "Join the same Wi-Fi on your phone and scan with its camera. Keep the download service running on the computer.",
    connectionPhoneTitle: "Open on your phone",
    connectionAccessTitle: "Workspace connection",
    connectionPhoneActive: "Connected to the computer running the download service. Paste links and save files on this device.",
    connectionLocalOnly: "This service is available on the computer only. On Windows, open Start-Windows.cmd, or start the service with --lan.",
    connectionNoAddress: "No local network address found. Connect to Wi-Fi or Ethernet and check again.",
    connectionNoQR: "QR code unavailable. Join the same Wi-Fi and enter the address on your phone.",
    connectionPublicHelp: "Open the current HTTPS address in your phone's browser.",
    connectionCopy: "Copy address",
    connectionCopied: "Address copied",
    connectionSelect: "Address selected. You can copy it manually.",
    connectionRefresh: "Check again",
    connectionAddress: "Address for your phone",
    connectionReady: "Available",
    connectionExtractorsMissing: names => `Missing ${names}. On Windows, the launcher can install the components.`,
    connectionFFmpegMissing: "FFmpeg unavailable. Install it for HD track merging, clips, and embedded subtitles.",
    connectionJSRequired: "Install Node.js 22+ or Deno 2.3+ and restart the service.",
    connectionCaptionsReady: tags => tags.map(tag => captionOptionLabel({targetLanguage: tag})).join(", "),
    connectionCaptionsMissing: (missing, ready) => `${ready.length ? "Ready: " + t("connectionCaptionsReady", ready) + ". " : ""}Missing ${t("connectionCaptionsReady", missing)}. See the project instructions for language packs.`,

    subtitle: "Subtitles",
    originalImage: "Original format",
    groupNone: "Single folder",
    groupType: "Media type",
    groupSite: "Source site",
    groupDate: "Date",
    imageDecode: "Your browser could not decode this image. Try the original format.",
    imageTooLarge: "This image exceeds the conversion limit. Download the original.",
    imageEncode: "Your browser cannot encode this image format.",
    measuring: "Reading missing image dimensions…",
    unknownCaptionLanguage: "Unknown language",
    attachSubtitle: "Embed subtitles",
    noEmbeddedSubtitle: "No embedded subtitles",
    subtitleEncoder: "Embedding subtitles requires FFmpeg",
    subtitleFormatUnavailable: "This format cannot embed subtitles",
    subtitle_merge_failed: "Could not embed the chosen subtitle. Choose another track or download without subtitles.",
    embeddingSubtitles: "Embedding subtitles…",
    translatingSubtitles: "Translating subtitles on the host computer…",
    groupedTruncated: (media, subtitles) => `${media} media items and ${subtitles} optional video subtitles are listed. Some results were omitted.`,

    clipAction: "Clip",
    closeClip: "Close editor",
    clipHelp: "Enter minutes:seconds or seconds. A clip can be up to 5 minutes. Export uses the quality chosen on the card.",
    clipStart: "Start",
    clipEnd: "End",
    markTime: "Use playhead",
    previewRange: "Play selection",
    exportVideo: "Export MP4",
    exportAudio: "Export audio",
    openingClip: "Preparing full video…",
    openingPreview: "Loading video preview…",
    exportingRange: "Reading and encoding the selected clip…",
    exportingClip: "Encoding clip…",
    clipDone: "Clip ready. Download requested.",
    clipManual: "Preview unavailable for this format. Enter timestamps to export.",
    clip_range: "Check both timestamps. Select up to 5 minutes within the source.",
    clip_failed: "Export failed. Check the format or shorten the range.",
    clip_no_audio: "This video contains no audio track.",
    clip_large: "Clip exceeds 128 MiB. Shorten the range.",
    clip_busy: "Another export is running. Try again shortly.",
    viewImage: "View image",
    previewImage: name => `Preview image · ${name}`,
    videoCoverName: name => `Video cover · ${name}`,
    sharedImagePreviewName: name => `Share preview image · ${name}`,
    audioPreviewName: name => `Public audio preview · ${name}`,
    previewLoading: "Loading image…",
    previewUnavailable: "Image preview unavailable. You can still try downloading the original.",
    previewThumbnail: "Showing a thumbnail. You can still try downloading the original.",
    closePreview: "Close preview",
    previousImage: "Previous",
    nextImage: "Next",
    downloadImage: "Download image",
    title: "Page Media Saver",
    heading: "Download videos, images and audio",
    urlLabel: "Paste links or shared text",
    linkHelp: "Add up to 8 links. Preview images, listen to audio or choose a video quality below.",
    scan: "Find media",
    scanning: "Reading the page…",
    noResults: "No downloadable files were found in these links.",
    collection: "Media collection",
    linkReports: count => `${count} links have processing notes`,
    linkIssue: (index, source, reason) => `Link ${index}${source ? ` · ${source}` : ""} · ${reason}`,
    too_many_links: max => `Enter 1 to ${max || 8} links at a time.`,
    collection_busy: "Other searches are running. Try again shortly.",
    provider_dependency: name => `Install ${name} on the computer running the app.`,
    provider_timeout: "The source took too long to respond. Try again shortly.",
    provider_failed: detail => `The extractor failed${detail ? ` (${detail})` : ""}.`,
    provider_start_failed: "Could not start the extractor process.",
    provider_process_failed: code => `The extractor exited with code ${code}.`,
    provider_output_invalid: "The extractor returned unreadable data.",
    source_verification: "The source requires human verification.",
    source_age_restricted: "The source requires age verification.",
    source_login_required: "The source requires sign-in or access permission.",
    source_region_restricted: "The source returned a regional access restriction.",
    source_unavailable: "The source reported that the video is unavailable.",
    source_certificate_failed: "Certificate verification failed when connecting to the source.",
    source_tls_failed: "The TLS handshake with the source failed.",
    source_timeout: "The connection to the source timed out.",
    source_connection_failed: "The connection to the source was interrupted or refused.",
    provider_javascript: "The extractor could not find a JavaScript runtime or the required scripts.",
    source_no_formats: "The source returned no downloadable video formats.",
    route_proxy: "Using local proxy",
    route_direct: "Using direct connection",
    no_media: "This link did not return any downloadable files.",
    stream_encrypted: "The source encrypts this stream. This version cannot be saved.",
    stream_unsupported: "This segmented stream format could not be saved.",
    ffmpeg_required: "Requires FFmpeg",
    quality: "Download quality",
    audioTrack: "Audio track",
    audioChannels: count => count === 1 ? "Mono" : count === 2 ? "Stereo" : `${count} channels`,
    drc: "Dynamic range compression",
    extractAudio: "Lossless extraction",
    audio_extract_failed: "Could not extract the selected audio track.",
    seekAudio: "Playback position", pauseAudio: "Pause", playAudio: "Play", muteAudio: "Mute", unmuteAudio: "Unmute", saveAudio: "Save audio",
    listen: "Listen",
    closeListen: "Close player",
    preparingAudio: "Preparing audio…",
    unsupportedAudio: "Your browser could not play this track. Download it to open it in a media player.",
    nativeExtractingAudio: "Extracting the original audio track",
    folderExtractingAudio: (index, count) => `Extracting the audio track for file ${index} of ${count}…`,
    ffmpegHint: "FFmpeg is needed to merge high-quality video and audio or extract an audio track from a video.",
    server_outdated: "The server is running an older version. Restart the Python service and find media again.",
    direct_video: "Video + audio",
    direct_source: "Direct video source",
    separate_audio: "Merge audio",
    video_only: "Video only",
    transcoded: "Re-encoded",
    merge_failed: "Could not combine the original video and audio tracks.",
    transcode_failed: "Could not generate the selected quality.",
    truncated: (shown, total) => `Found ${total} items. Showing the first ${shown}.`,
    filterLabel: "File type",
    all: "All",
    image: "Images",
    video: "Videos",
    audio: "Audio",
    file: "Files",
    filterEmpty: "There are no items of this type.",
    select: "Select visible items",
    clear: "Clear selection",
    selectItem: name => `Select ${name}`,
    selected: number => `${number} selected`,
    selectLimit: number => `Select up to ${number} files at a time.`,
    download: "Save",
    downloadItem: name => `Save ${name}`,
    downloadSelected: "Download selected",
    nativeQueued: "Waiting to download",
    nativePreparing: "Preparing download",
    refreshingSource: "Getting a fresh download URL for the selected quality",
    restartingSource: "The source changed during transfer. Preparing the selected quality from the beginning.",
    nativeDownloading: data => `Received ${sizeLabel(data.bytes)} from the source${data.segmentsTotal ? ` · ${data.segmentsDone} of ${data.segmentsTotal} segments` : ""}`,
    nativeMerging: "Combining video and audio",
    nativeTranscoding: "Converting quality",
    nativeReady: "File ready. Download requested from your browser.",
    nativeReadyTranslated: tag => `${captionOptionLabel({targetLanguage: tag})} subtitles translated on this computer. Browser download requested.`,
    taskReady: "File ready.",
    taskReadyTranslated: tag => `${captionOptionLabel({targetLanguage: tag})} subtitles translated on this computer. File ready.`,
    taskRemove: "Remove task",
    taskRetry: "Retry download",
    taskSave: "Download file",
    saveAgain: "Download again",
    download_expired: "This download has expired. Click the download button on the item again.",
    download_busy: "The download queue is full. Try again shortly.",
    disk_full: "The computer running the server is out of disk space.",
    source_changed: "The source file changed during recovery. Find media again.",
    saveFolder: "Save to folder",
    cancelFolder: "Cancel save",
    folderChoosing: "Choose a folder to save to.",
    retryFolder: "Retry failed files",
    retryChooseFolder: "Choose a folder and retry failed files",
    folderRetryBatch: (saved, count, active, failed) => `Retrying failed files · ${saved} of ${count} saved · ${active} in progress${failed ? ` · ${failed} failed` : ""}`,
    folderRetryDone: (saved, total) => `Saved ${saved} files on retry, ${total} saved in this batch.`,
    folderBatch: (saved, count, active, failed) => `${saved} of ${count} files saved · ${active} in progress${failed ? ` · ${failed} failed` : ""}`,
    folderQueued: "Queued",
    folderFileSaved: name => `Saved · ${name}`,
    folderRetry: "Connection interrupted. Retrying the file…",
    folderPreparing: (index, count) => `Preparing file ${index} of ${count}…`,
    folderDownloading: (index, count, { bytes, segmentsDone, segmentsTotal }) =>
      `Downloading file ${index} of ${count} from the source · ${sizeLabel(bytes)} received${segmentsTotal ? ` · ${segmentsDone} of ${segmentsTotal} segments` : ""}`,
    folderMerging: (index, count) => `Combining the video and audio for file ${index} of ${count}…`,
    folderTranscoding: (index, count) => `Re-encoding file ${index} of ${count} at the selected quality…`,
    folderReady: (index, count) => `Preparing to write file ${index} of ${count}…`,
    folderWriting: (index, count, { bytes, total }) =>
      `Writing file ${index} of ${count} · ${sizeLabel(bytes)}${total ? ` / ${sizeLabel(total)}` : ""}`,
    folderFinishing: (index, count) => `Finishing file ${index} of ${count}…`,
    folderCancelling: "Cancelling save…",
    folderCancelled: count => count ? `Save cancelled. ${count} completed files remain in the selected folder.` : "Save cancelled.",
    folderDone: count => `Saved ${count} files to the selected folder.`,
    folderPartial: (saved, failed) => `Saved ${saved} files, ${failed} failed.`,
    folderError: "Could not write to the selected folder.",
    folderPermission: "The browser cannot access the selected folder. Check its write permissions.",
    folderNoSpace: "Free some space on the destination drive or choose another drive.",
    folderInterrupted: "The file transfer was interrupted. Try again.",
    download_cancelled: "The download was cancelled.",
    pack: "Make ZIP",
    packing: "Downloading files and making the ZIP…",
    saveZip: "Save ZIP",
    zipReady: (saved, skipped) => skipped
      ? `ZIP ready with ${saved} files and ${skipped} skipped. See the notes in the ZIP.`
      : `ZIP ready with ${saved} files.`,
    invalid_url: "Enter a full HTTP or HTTPS link.",
    private_address: "The address or a redirect resolved to a non-public IP. Check DNS or proxy settings on the host computer.",
    reserved_dns_address: "DNS returned a Fake-IP address instead of a public address. Start your local HTTP proxy and restart the downloader in automatic proxy mode.",
    proxy_failed: "Could not connect through the local HTTP proxy. Check whether it is running and verify the port.",
    proxy_dns_failed: "The local proxy connected, but the public DNS lookup through it failed.",
    proxy_port_unsupported: "Proxy mode supports the standard HTTP and HTTPS ports.",
    dns_failed: "Could not resolve the address. Check the link and your host computer's connection.",
    upstream_failed: "Could not read the site or file. Try again shortly.",
    upstream_status: status => status === 410
      ? "The source returned HTTP 410. This address is currently unavailable."
      : `The source returned HTTP ${status}.`,
    page_too_large: "The page source is too large. Try using a direct media URL.",
    unsupported_page: "The address did not return a web page or a supported image or video.",
    redirect_failed: "Could not follow the link. Try using the final page address.",
    unsupported_encoding: "The source used an unsupported transfer encoding.",
    unsupported_media: detail => detail?.received
      ? `Expected ${t(detail.expected).toLowerCase()}. The source returned ${detail.received === "text/html" ? "a web page" : detail.received}.`
      : "The source did not return the selected media type. Check the media link.",
    empty_media: "The source file was empty.",
    expired_scan: "These results have expired. Find media again.",
    too_large: limit => `The file exceeded the download limit${limit ? ` (${limit} MiB)` : ""}.`,
    invalid_selection: "The file or quality selection is invalid. Find media again.",
    archive_empty: "None of the selected files could be saved.",
    busy: "Other ZIP requests are running. Try again shortly.",
    requestError: "The request failed. Check that the app is still running.",
  },
};

const element = id => document.getElementById(id);
const form = element("scan-form");
const scanStatus = element("scan-status");
const archiveStatus = element("archive-status");
const filters = [...document.querySelectorAll("[data-filter]")];
const selected = new Set();
const chosenFormats = new Map();
const chosenSubtitles = new Map();
const saveArchive = element("save-archive");
const folderButton = element("save-folder");
const folderTransfer = element("folder-transfer");
const folderStatus = element("folder-status");
const folderProgress = element("folder-progress");
const folderFiles = element("folder-files");
const cancelFolder = element("cancel-folder");
const retryFolder = element("retry-folder");
const downloadButton = element("download-selected");
const canPickFolder = typeof window.showDirectoryPicker === "function";
folderButton.hidden = !canPickFolder;
document.querySelector?.('.topnav a[href="#preferences"]')?.addEventListener("click", () => {
  element("preferences").open = true;
});
if (globalThis.location?.hash === "#preferences") element("preferences").open = true;
let language = "zh";
let view = "all";
let results = null;
let reports = [];
let networkRoute = "";
let archiveRequest = null;
let folderJob = null;
let folderFailures = null;
let isScanning = false;
let scanController = null;
let activeAudioPreview = null;
let previewedImage = null;

function t(key, ...args) {
  const value = strings[language][key] ?? strings[language].requestError;
  return typeof value === "function" ? value(...args) : value;
}

function sourceStageLabel(stage) {
  return ["subtitle", "video", "audio"].includes(stage) ? t(stage) : "";
}

function messageText(key, args, stage) {
  if (!key) return "";
  if (key === "upstream_status" && Number(args[0]) === 429) {
    const [, delay, sourceStage] = args;
    const prefix = stage ? t(stage) + " · " : "";
    if (sourceStage === "originalSubtitle") {
      return prefix + t("originalCaptionLimited") +
        (Number.isSafeInteger(delay) && delay >= 0 ? " " + t("sourceRetryAfter", delay) : "");
    }
    const caption = sourceStage === "subtitle" && stage !== "collectStage";
    const wait = Number.isSafeInteger(delay) && delay >= 0 ? t("sourceRetryAfter", delay) : caption ? "" : t("sourceWait");
    return prefix + [t("sourceRateLimit", sourceStageLabel(sourceStage)), wait, caption && t("sourceCaptionFallback")]
      .filter(Boolean).join(" ");
  }
  const reason = t(key, ...args);
  if (!stage) return reason;
  let hint;
  if (key === "upstream_status") {
    const code = Number(args[0]);
    if (code === 401) hint = "sourceAuthenticate";
    else if (code === 403) hint = stage === "collectStage" ? "sourceCheckPage" : "sourceCheckFile";
    else if (code === 404 || code === 410) hint = "sourceNewLink";
    else if (code >= 500) hint = "sourceWait";
  }
  const delay = args[1];
  if (key === "upstream_status" && Number(args[0]) === 503 && Number.isSafeInteger(delay) && delay >= 0) {
    return t(stage) + " · " + reason + " " + t("sourceRetryAfter", delay);
  }
  return t(stage) + " · " + reason + (hint ? " " + t(hint) : "");
}

function status(target, key, args = [], error = false, stage = "") {
  target.dataset.message = key || "";
  target.dataset.arguments = JSON.stringify(args);
  if (stage) target.dataset.stage = stage;
  else delete target.dataset.stage;
  target.textContent = messageText(key, args, stage);
  target.classList.toggle("error", error);
}

function issueArgs(issue) {
  if (issue?.sourceStage) return [issue.detail, issue.retryAfter ?? null, issue.sourceStage];
  return Number.isSafeInteger(issue?.retryAfter) ? [issue.detail, issue.retryAfter] : [issue?.detail];
}

function showError(target, error, stage = "prepareStage") {
  if (error?.error === "archive_empty" && error.detail?.error) {
    error = error.detail;
    stage = "prepareStage";
  }
  status(target, error?.error || "requestError", issueArgs(error), true, error?.stage || stage);
}

async function responseProblem(response) {
  const problem = await response.json().catch(() => null);
  return typeof problem?.error === "string" ? problem : {error: "serviceStatus", detail: response.status};
}

async function request(path, body, signal) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw await responseProblem(response);
  return response;
}

function resetArchive() {
  if (!saveArchive.hidden) URL.revokeObjectURL(saveArchive.href);
  saveArchive.removeAttribute("href");
  saveArchive.hidden = true;
  if (!archiveRequest) status(archiveStatus);
}

function attachedSubtitleIds() {
  return new Set(results.items.flatMap(item => item.kind === "video" ? item.subtitleIds || [] : []));
}

function visibleItems(attached = attachedSubtitleIds()) {
  const width = Number(element("min-width").value) || 0;
  const height = Number(element("min-height").value) || 0;
  return results.items.filter(item => (view === "all" ? item.kind !== "subtitle" || !attached.has(item.id) : item.kind === view)
    && ((!width && !height) || window.ImageTools.matchesSize(item, width, height)));
}

let dimensionJob = null;

function selectedImageFormat() {
  return element("image-format").value || "original";
}

async function convertedImageFile(item, format, signal, sourceUrl = fileUrl(item, 0)) {
  const response = await fetch(sourceUrl, { signal });
  if (!response.ok) throw await responseProblem(response);
  if (Number(response.headers.get("Content-Length")) > 64 * 1024 * 1024) throw {error: "imageTooLarge"};
  const blob = await window.ImageTools.convert(await response.blob(), format, signal);
  return {blob, name: window.ImageTools.filename(responseFilename(response), format)};
}

async function refreshImageFilter(keepCards = false) {
  dimensionJob?.abort();
  const info = element("dimension-status");
  status(info);
  if (!results) return;
  renderGallery(keepCards === true);
  if (!(Number(element("min-width").value) > 0 || Number(element("min-height").value) > 0)) return;
  const controller = new AbortController();
  dimensionJob = controller;
  const current = results;
  status(info, "measuring");
  try {
    await window.ImageTools.measureMissing(current.items, item => `/api/preview/${current.scan}/${item.id}`, controller.signal);
    if (!controller.signal.aborted && current === results) {
      renderGallery(true);
      const unknown = current.items.filter(item => item.kind === "image" && !(item.width && item.height)).length;
      status(info);
      if (unknown) info.textContent = language === "zh" ? `${unknown} 张图片尺寸未知，未计入筛选。` : `${unknown} images have unknown dimensions and are excluded.`;
    }
  } catch (error) {
    if (!controller.signal.aborted) showError(info, error);
  }
}

for (const id of ["min-width", "min-height"]) element(id).addEventListener("change", refreshImageFilter);

function canSave(format) {
  return results?.ffmpeg || (!format.merge && !format.transcode && !format.extractAudio);
}

function itemFormats(item) {
  return item.variants?.length ? item.variants : [item];
}

function formatIndex(item) {
  if (chosenFormats.has(item.id)) return chosenFormats.get(item.id);
  const formats = itemFormats(item);
  const original = formats.findIndex(format => !format.videoOnly && !format.transcode && canSave(format));
  return original >= 0 ? original : Math.max(0, formats.findIndex(canSave));
}

function downloadable(item) {
  return canSave(itemFormats(item)[formatIndex(item)]);
}

function fileUrl(item, index) {
  return `/api/file/${results.scan}/${item.id}?format=${index}`;
}

function selectedSubtitle(item, index) {
  const id = chosenSubtitles.get(item.id);
  if (results?.embeddedSubtitles && results.ffmpeg && item.kind === "video"
      && itemFormats(item)[index]?.subtitleFormat && item.subtitleIds?.includes(id)) return id;
}

const captionLanguageNames = {
  "zh-hans": {zh: "简体中文", en: "Chinese (Simplified)"},
  "zh-hant": {zh: "繁体中文", en: "Chinese (Traditional)"},
  dz: {zh: "宗卡语", en: "Dzongkha"},
  fj: {zh: "斐济语", en: "Fijian"},
  gaa: {zh: "加族语", en: "Ga"},
};

function captionLanguageTag(value) {
  if (typeof value !== "string") return "";
  // YouTube may append a source language and a video ID to a display language.
  const tag = value.trim().replace(/-orig$/i, "").replace(/-[A-Za-z0-9_-]{11}$/, "");
  return /^[A-Za-z]{2,3}(?:-[A-Za-z]{4})?(?:-(?:[A-Z]{2}|\d{3}))?(?=-|$)/.exec(tag)?.[0] || "";
}

function captionOptionLabel(track) {
  for (const value of [track.targetLanguage, track.language]) {
    const tag = captionLanguageTag(value);
    if (!tag || tag.toLowerCase() === "und") continue;
    const known = captionLanguageNames[tag.toLowerCase()]?.[language];
    if (known) return known;
    try {
      const name = new Intl.DisplayNames(language, {type: "language", fallback: "none", languageDisplay: "standard"}).of(tag);
      if (name && name.toLowerCase() !== tag.toLowerCase()) return name;
    } catch { /* Try the other source field if this is not a language tag. */ }
  }
  return t("unknownCaptionLanguage");
}

function captionChoices(tracks, selected) {
  const choices = new Map();
  const rank = track => String(track.id) === selected ? 0 : track.translated ? 3 : track.automatic ? 2 : 1;
  for (const track of tracks) {
    const label = captionOptionLabel(track);
    // A missing language name gives us no reason to merge those tracks.
    const key = label === t("unknownCaptionLanguage") ? track.id : label;
    const prior = choices.get(key);
    if (!prior || rank(track) < rank(prior.track)) choices.set(key, {label, track});
  }
  return Array.from(choices.values());
}

function updateSubtitlePicker(picker, item) {
  if (!picker) return;
  const captionIds = new Set(item.subtitleIds || []);
  const tracks = results.items.filter(track => track.kind === "subtitle" && captionIds.has(track.id));
  picker.hidden = !tracks.length;
  if (picker.hidden) return;
  const select = picker.lastElementChild;
  const index = formatIndex(item);
  const optionKey = !results.ffmpeg ? "subtitleEncoder" : !itemFormats(item)[index]?.subtitleFormat
    ? "subtitleFormatUnavailable" : "noEmbeddedSubtitle";
  const chosen = selectedSubtitle(item, index);
  const value = chosen === undefined ? "" : String(chosen);
  const signature = `${language}:${optionKey}:${value}:${tracks.map(track => track.id).join(",")}`;
  if (select.dataset.options !== signature) {
    select.dataset.options = signature;
    select.disabled = optionKey !== "noEmbeddedSubtitle";
    const none = document.createElement("option");
    none.value = "";
    none.defaultSelected = true;
    none.textContent = t(optionKey);
    select.replaceChildren(none);
    if (!select.disabled) {
      for (const {label, track} of captionChoices(tracks, value)) {
        const option = document.createElement("option");
        option.value = String(track.id);
        option.textContent = label;
        select.append(option);
      }
    }
  }
  if (select.value !== value) select.value = value;
}

function selectedFiles() {
  return results.items.filter(item => selected.has(item.id)).map(item => {
    const index = formatIndex(item);
    return { item, index, url: fileUrl(item, index) };
  });
}

function formatLabel(item, format) {
  if (item.kind === "audio") {
    let trackLanguage = format.language;
    if (trackLanguage && trackLanguage !== "und") {
      try { trackLanguage = new Intl.DisplayNames([language], { type: "language" }).of(trackLanguage); }
      catch { /* Keep a source-specific language tag as supplied. */ }
    } else {
      trackLanguage = "";
    }
    const codec = /^mp4a\.40\./i.test(format.codec) ? "AAC" : format.codec?.toUpperCase();
    return [
      trackLanguage, format.format || t("audioTrack"), codec && codec !== format.format && codec,
      format.bitrate && `${format.bitrate} kb/s`, format.audioChannels && t("audioChannels", format.audioChannels),
      format.drc && t("drc"), format.extractAudio && t("extractAudio"), !canSave(format) && t("ffmpeg_required"),
    ].filter(Boolean).join(" · ");
  }
  const quality = item.kind === "image" && format.width && format.height
    ? `${format.width} × ${format.height}` : item.kind === "video" && format.height ? `${format.height}p` : "";
  return [
    quality,
    format.format || t(item.kind),
    format.directSource && t("direct_source"),
    format.directSource && format.merge && t("separate_audio"),
    format.transcode && t("transcoded"),
    format.videoOnly && t("video_only"),
    format.direct && t("direct_video"),
    !canSave(format) && t("ffmpeg_required"),
  ].filter(Boolean).join(" · ");
}

function renderGallery(keepCards = false, preserveEditor = false) {
  if (!results) return;
  if (!keepCards) {
    if (!preserveEditor) closeClip();
    closeAudioPreview();
  }
  const attached = attachedSubtitleIds();
  const items = visibleItems(attached);
  const counts = { all: results.items.length - attached.size, image: 0, video: 0, audio: 0, subtitle: 0, file: 0 };
  for (const item of results.items) counts[item.kind]++;
  element("page-title").textContent = results.title || t("collection");
  for (const button of filters) {
    const key = button.dataset.filter;
    button.textContent = `${t(key)} ${counts[key]}`;
    button.setAttribute("aria-pressed", String(key === view));
  }
  const gallery = element("gallery");
  if (keepCards) {
    // New scan snapshots only append IDs. Keep existing players, buttons and focus intact.
    const visibleIds = new Set(items.map(item => item.id));
    const displayed = new Map([...gallery.children].map(card => [Number(card.dataset.assetId), card]));
    for (const [id, card] of displayed) if (!visibleIds.has(id)) card.remove();
    for (const item of items) {
      const card = displayed.get(item.id);
      if (!card) gallery.append(mediaCard(item));
      else if (item.kind === "video") updateSubtitlePicker(card.querySelector(".asset-subtitles"), item);
    }
  } else {
    gallery.replaceChildren(...items.map(mediaCard));
  }
  if (previewedImage) {
    if (items.includes(previewedImage)) renderImageViewer();
    else closeImageViewer(false);
  }
  element("filter-empty").hidden = items.length > 0;
  element("ffmpeg-hint").hidden = !items.some(item => itemFormats(item).some(format => !canSave(format)));
  updateSelection();
}

function imageTitle(item) {
  if (item.purpose === "image-preview") return t("sharedImagePreviewName", item.name);
  return item.purpose === "cover" ? t("videoCoverName", item.name) : item.name;
}

function renderImageViewer() {
  const item = previewedImage;
  const images = visibleItems().filter(entry => entry.kind === "image");
  const position = images.indexOf(item);
  const panel = element("image-viewer");
  panel.hidden = false;
  element("viewer-title").textContent = imageTitle(item);
  element("viewer-position").textContent = `${position + 1} / ${images.length}`;
  element("viewer-prev").hidden = element("viewer-next").hidden = images.length < 2;
  element("viewer-prev").disabled = position === 0;
  element("viewer-next").disabled = position === images.length - 1;
  for (const trigger of document.querySelectorAll(".image-trigger")) {
    trigger.setAttribute("aria-expanded", String(trigger.id === `image-trigger-${item.id}`));
  }
  const stage = element("viewer-image-stage");
  const path = `/api/preview/${results.scan}/${item.id}`;
  let image = stage.firstElementChild;
  const update = state => {
    if (stage.firstElementChild !== image) return;
    image.dataset.state = state;
    image.hidden = state !== "ready";
    element("viewer-status").textContent = state === "ready" ? (image.dataset.thumbnail ? t("previewThumbnail") : "")
      : t(state === "failed" ? "previewUnavailable" : "previewLoading");
    element("viewer-dimensions").textContent = state === "ready"
      ? `${image.naturalWidth} × ${image.naturalHeight}` : "";
  };
  if (image?.dataset.original === path) {
    image.alt = imageTitle(item);
    update(image.dataset.state);
    return;
  }
  image = document.createElement("img");
  image.dataset.original = path;
  image.alt = imageTitle(item);
  image.decoding = "async";
  image.addEventListener("load", () => update("ready"), { once: true });
  image.addEventListener("error", () => {
    if (stage.firstElementChild !== image) return;
    if (item.previewThumbnail && !image.dataset.thumbnail) {
      image.dataset.thumbnail = "true";
      image.src = path + "?thumbnail=1";
    } else {
      update("failed");
    }
  });
  stage.replaceChildren(image);
  update("loading");
  image.src = path;
}

function closeImageViewer(returnFocus) {
  if (!previewedImage) return;
  const trigger = element(`image-trigger-${previewedImage.id}`);
  previewedImage = null;
  element("image-viewer").hidden = true;
  const stage = element("viewer-image-stage");
  stage.firstElementChild?.removeAttribute("src");
  stage.replaceChildren();
  trigger?.setAttribute("aria-expanded", "false");
  if (returnFocus) trigger?.focus();
}

function moveImagePreview(offset) {
  const images = visibleItems().filter(item => item.kind === "image");
  const next = images[images.indexOf(previewedImage) + offset];
  if (next) {
    const control = document.activeElement;
    previewedImage = next;
    renderImageViewer();
    if (control?.disabled) element("image-viewer").focus({ preventScroll: true });
  }
}

element("viewer-prev").addEventListener("click", () => moveImagePreview(-1));
element("viewer-next").addEventListener("click", () => moveImagePreview(1));
element("viewer-close").addEventListener("click", () => closeImageViewer(true));
element("viewer-download").addEventListener("click", () => {
  const item = previewedImage;
  if (item) {
    const index = formatIndex(item);
    startBrowserDownloads([{ item, index, url: fileUrl(item, index) }]);
  }
});
element("image-viewer").addEventListener("keydown", event => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "Escape") closeImageViewer(true);
  else if (event.key === "ArrowLeft") moveImagePreview(-1);
  else if (event.key === "ArrowRight") moveImagePreview(1);
  else return;
  event.preventDefault();
});

function renderReports() {
  const affected = reports.filter(source => source.issues.length);
  element("link-reports").hidden = affected.length === 0;
  const summary = t("linkReports", affected.length);
  element("link-report-summary").textContent = networkRoute
    ? `${summary} · ${t(`route_${networkRoute}`)}` : summary;
  const entries = affected.flatMap(source => {
    const reasons = new Set(source.issues.map(issue => messageText(issue.error, issueArgs(issue), "collectStage")));
    return Array.from(reasons, reason => {
      const entry = document.createElement("li");
      entry.textContent = t("linkIssue", source.index, source.host, reason);
      return entry;
    });
  });
  element("link-report-list").replaceChildren(...entries);
}

function closeAudioPreview() {
  activeAudioPreview?.close();
}

function playbackTime(seconds) {
  if (!Number.isFinite(seconds)) return "–:––";
  const total = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(total / 60);
  const tail = String(total % 60).padStart(2, "0");
  return minutes >= 60 ? `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}:${tail}` : `${minutes}:${tail}`;
}

function audioTransport(player, onError) {
  const panel = document.createElement("div");
  panel.className = "audio-transport";
  const play = document.createElement("button");
  const mute = document.createElement("button");
  play.type = mute.type = "button";
  play.className = "audio-play";
  mute.className = "audio-mute";
  const time = document.createElement("span");
  time.className = "audio-time";
  const seek = document.createElement("input");
  seek.className = "audio-seek";
  seek.type = "range";
  seek.min = "0";
  seek.step = "1";
  seek.setAttribute("aria-label", t("seekAudio"));
  let scrubbing = false;
  function updateButtons() {
    const playing = !player.paused && !player.ended;
    play.textContent = playing ? "Ⅱ" : "▶";
    play.title = t(playing ? "pauseAudio" : "playAudio");
    play.setAttribute("aria-label", play.title);
    mute.textContent = t(player.muted ? "unmuteAudio" : "muteAudio");
  }
  function updatePosition() {
    const length = player.duration;
    seek.disabled = !Number.isFinite(length) || length <= 0;
    seek.max = String(seek.disabled ? 1 : Math.ceil(length));
    const position = scrubbing ? Number(seek.value) : player.currentTime || 0;
    if (!scrubbing) seek.value = String(Math.round(position));
    time.textContent = playbackTime(position) + " / " + playbackTime(length);
    seek.setAttribute("aria-valuetext", time.textContent);
  }
  play.addEventListener("click", () => {
    if (player.paused || player.ended) player.play().catch(error => { if (error.name !== "AbortError") onError(); });
    else player.pause();
  });
  mute.addEventListener("click", () => { player.muted = !player.muted; });
  seek.addEventListener("input", () => { scrubbing = true; updatePosition(); });
  seek.addEventListener("change", () => {
    if (!seek.disabled) player.currentTime = Math.min(Number(seek.value), player.duration);
    scrubbing = false;
    updatePosition();
  });
  for (const event of ["blur", "pointercancel"]) seek.addEventListener(event, () => { scrubbing = false; updatePosition(); });
  for (const event of ["loadedmetadata", "durationchange", "timeupdate", "seeked"]) player.addEventListener(event, updatePosition);
  for (const event of ["play", "pause", "ended", "volumechange"]) player.addEventListener(event, updateButtons);
  updatePosition();
  updateButtons();
  panel.append(play, time, mute, seek);
  return panel;
}

function audioPreviewButton(item, content) {
  const button = document.createElement("button");
  button.className = "quiet audio-listen";
  button.type = "button";
  const preview = document.createElement("div");
  preview.className = "audio-preview";
  preview.id = `audio-preview-${item.id}`;
  const message = document.createElement("p");
  message.className = "status audio-status";
  message.setAttribute("role", "status");
  preview.append(message);
  content.append(preview);
  button.setAttribute("aria-controls", preview.id);
  function toggle(expanded) {
    button.textContent = t(expanded ? "closeListen" : "listen");
    button.setAttribute("aria-label", `${button.textContent} · ${item.name}`);
    button.setAttribute("aria-expanded", String(expanded));
  }
  toggle(false);
  button.addEventListener("click", async () => {
    const alreadyOpen = activeAudioPreview?.itemId === item.id;
    closeAudioPreview();
    if (alreadyOpen) return;
    const controller = new AbortController();
    const player = document.createElement("audio");
    const controls = audioTransport(player, playbackError);
    controls.hidden = true;
    player.hidden = true;
    player.setAttribute("aria-label", `${t("audioTrack")} · ${item.name}`);
    preview.append(player, controls);
    let prepared;
    const session = { itemId: item.id, close() {
      activeAudioPreview = null;
      controller.abort();
      player.pause();
      player.removeAttribute("src");
      player.load();
      player.remove();
      controls.remove();
      void prepared?.release();
      toggle(false);
      status(message);
    } };
    activeAudioPreview = session;
    controls.addEventListener("keydown", event => {
      if (event.key === "Escape") { session.close(); button.focus(); }
    });
    toggle(true);
    status(message, "preparingAudio");
    function playbackError() {
      if (activeAudioPreview !== session) return;
      session.close();
      status(message, "unsupportedAudio", [], true);
    }
    try {
      prepared = await prepareDownload(fileUrl(item, formatIndex(item)), controller.signal, (stage, progress) => {
        if (!controller.signal.aborted && ["folderDownloading", "folderRateLimited"].includes(stage)) {
          status(message, nativeProgress[stage], [progress]);
        }
      });
      if (controller.signal.aborted) {
        void prepared.release();
        return;
      }
      player.addEventListener("error", playbackError, { once: true });
      controls.hidden = false;
      const url = new URL(prepared.url, location.href);
      url.searchParams.set("inline", "1");
      player.src = url.href;
      status(message);
      try { await player.play(); }
      catch (error) { if (error.name !== "NotAllowedError" && error.name !== "AbortError") playbackError(); }
    } catch (error) {
      if (controller.signal.aborted) return;
      session.close();
      showError(message, error);
    }
  });
  return button;
}

let clipSession = null;

function parseClipTime(text) {
  const parts = text.trim().split(":");
  if (parts.length > 3 || !parts.every((part, i) => (i === parts.length - 1
    ? /^\d{1,8}(?:\.\d{1,3})?$/ : /^\d{1,5}$/).test(part) && (i === 0 || Number(part) < 60))) return NaN;
  return Math.round(parts.reduce((total, part) => total * 60 + Number(part), 0) * 1000);
}

function markClipTime(seconds) {
  const ms = Math.round(seconds * 1000);
  const fraction = String(ms % 1000).padStart(3, "0").replace(/0+$/, "");
  return playbackTime(ms / 1000) + (fraction ? "." + fraction : "");
}

function closeClip(focus = false) {
  if (!clipSession) return;
  const session = clipSession;
  clipSession = null;
  window.ClipCaptions?.close();
  session.controller.abort();
  const player = element("clip-player");
  player.pause();
  player.onloadedmetadata = player.onerror = player.ontimeupdate = player.onpause = null;
  player.removeAttribute("src");
  player.load();
  session.prepared?.release();
  if (session.objectUrl) URL.revokeObjectURL(session.objectUrl);
  clearInterval(session.keepAlive);
  element("clip-editor").hidden = true;
  if (focus) session.trigger.focus();
}

function openClip(item, trigger) {
  closeClip();
  closeAudioPreview();
  const controller = new AbortController();
  const index = formatIndex(item), formats = itemFormats(item), format = formats[index];
  const session = { item, trigger, controller, format, source: fileUrl(item, index), ffmpeg: results.ffmpeg };
  clipSession = session;
  window.ClipCaptions?.open(item);
  const panel = element("clip-editor"), player = element("clip-player"), message = element("clip-state");
  panel.hidden = false;
  element("clip-title").textContent = item.name;
  element("clip-result").hidden = player.hidden = true;
  element("clip-start").value = "0:00";
  element("clip-end").value = "0:15";
  for (const id of ["clip-in", "clip-out", "clip-preview", "clip-video", "clip-audio"]) element(id).disabled = true;
  panel.scrollIntoView({block: "start"});
  element("clip-close").focus({preventScroll:true});
  session.noAudio = Boolean(format.videoOnly);
  session.canExport = Boolean(session.ffmpeg && canSave(format));
  element("clip-video").disabled = !session.canExport;
  element("clip-audio").disabled = !session.canExport || session.noAudio;
  player.onloadedmetadata = () => {
    if (clipSession !== session || !Number.isFinite(player.duration)) return;
    window.ClipCaptions?.seekWhenReady();
    if (element("clip-end").value === "0:15") element("clip-end").value = markClipTime(Math.min(15, player.duration));
    element("clip-in").disabled = element("clip-out").disabled = element("clip-preview").disabled = false;
    if (!session.exporting) status(message, session.ffmpeg ? null : "noClipEncoder");
  };
  player.ontimeupdate = () => {
    if (session.previewEnd != null && player.currentTime >= session.previewEnd) {
      const end = session.previewEnd;
      session.previewEnd = null;
      player.pause();
      player.currentTime = end;
    }
  };
  player.onpause = () => { session.previewEnd = null; };
  const preview = formats.map((quality, id) => ({ quality, id })).filter(({quality}) => quality.streamPreview)
    .sort((a, b) => Number(a.quality.videoOnly) - Number(b.quality.videoOnly)
      || Math.abs((a.quality.height || 360) - 360) - Math.abs((b.quality.height || 360) - 360)
      || Number(b.quality.format === "MP4") - Number(a.quality.format === "MP4"))[0];
  if (preview) {
    status(message, "openingPreview");
    player.onerror = () => {
      if (clipSession === session) void loadPreparedClipPreview(session);
    };
    player.hidden = false;
    player.src = fileUrl(item, preview.id).replace("/api/file/", "/api/clip-preview/");
  } else {
    return loadPreparedClipPreview(session);
  }
}

function prepareClipSession(session) {
  if (!session.preparing) {
    session.preparing = prepareDownload(session.source, session.controller.signal, (stage, progress) => {
      if (clipSession === session) status(element("clip-state"), nativeProgress[stage] || "openingClip", [progress]);
    }).then(prepared => {
      if (clipSession !== session) {
        void prepared.release();
        throw new DOMException("Clip closed", "AbortError");
      }
      session.prepared = prepared;
      session.keepAlive = setInterval(() => fetch(prepared.ticket, {signal: session.controller.signal}).catch(() => {}), 60000);
      return prepared;
    }).catch(error => {
      session.preparing = null;
      throw error;
    });
  }
  return session.preparing;
}

async function loadPreparedClipPreview(session) {
  const player = element("clip-player"), message = element("clip-state");
  player.onerror = null;
  player.removeAttribute("src");
  player.load();
  player.hidden = true;
  if (!canSave(session.format)) {
    if (!session.exporting) status(message, "captionsOnly");
    return;
  }
  if (!session.exporting) status(message, "openingClip");
  try {
    const prepared = await prepareClipSession(session);
    if (clipSession !== session) return;
    player.onerror = () => {
      for (const id of ["clip-in", "clip-out", "clip-preview"]) element(id).disabled = true;
      if (!session.exporting) status(message, "clipManual");
    };
    player.hidden = false;
    player.src = prepared.url + "?inline=1";
  } catch (error) {
    if (clipSession === session && !session.exporting) showError(message, error);
  }
}

function selectedClipRange() {
  const startMs = parseClipTime(element("clip-start").value);
  const endMs = parseClipTime(element("clip-end").value);
  const duration = element("clip-player").duration;
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs || endMs-startMs > 300000
      || (Number.isFinite(duration) && endMs > Math.ceil(duration*1000))) {
    status(element("clip-state"), "clip_range", [], true);
    return null;
  }
  return { startMs, endMs };
}

async function exportClip(mode) {
  const session = clipSession;
  if (!session?.canExport || session.exporting) return;
  const range = selectedClipRange();
  if (!range) return;
  const message = element("clip-state");
  session.exporting = true;
  element("clip-video").disabled = element("clip-audio").disabled = true;
  element("clip-result").hidden = true;
  status(message, "exportingClip");
  try {
    const {signal} = session.controller;
    let output;
    if (session.format.rangeClip && !session.preparing) {
      const selection = new URL(session.source, location.href);
      status(message, "exportingRange");
      try {
        const response = await request(selection.pathname.replace("/api/file/", "/api/clip-selection/"),
          { ...range, mode, format: Number(selection.searchParams.get("format") || 0) }, signal);
        output = {blob: await response.blob(), name: responseFilename(response)};
      } catch (error) {
        if (error?.error !== "clip_requires_prepare") throw error;
      }
    }
    if (!output) {
      status(message, "openingClip");
      const prepared = await prepareClipSession(session);
      status(message, "exportingClip");
      output = await requestClipExport(prepared, range, mode, signal);
    }
    const {blob, name} = output;
    if (clipSession !== session) return;
    if (session.objectUrl) URL.revokeObjectURL(session.objectUrl);
    session.objectUrl = URL.createObjectURL(blob);
    const link = element("clip-result");
    link.href = session.objectUrl;
    link.download = exportPath({item: session.item, rules: exportSettings(), ordinal: 1}, name).name;
    link.hidden = false;
    link.click();
    status(message, "clipDone");
  } catch (error) { if (clipSession === session) showError(message, error, "clipStage"); }
  finally {
    if (clipSession === session) {
      session.exporting = false;
      element("clip-video").disabled = false;
      element("clip-audio").disabled = session.noAudio;
    }
  }
}

async function requestClipExport(prepared, range, mode, signal) {
  const response = await request(prepared.ticket.replace("/api/prepared/", "/api/clip/"), { ...range, mode }, signal);
  return {blob: await response.blob(), name: responseFilename(response)};
}

element("clip-preview").addEventListener("click", async () => {
  const session = clipSession;
  if (!session) return;
  const range = selectedClipRange();
  if (!range) return;
  const player = element("clip-player");
  player.currentTime = range.startMs / 1000;
  session.previewEnd = range.endMs / 1000;
  try { await player.play(); } catch {
    if (clipSession === session) status(element("clip-state"), "clipManual");
  }
});

element("clip-close").addEventListener("click", () => closeClip(true));
for (const [button, field] of [["clip-in","clip-start"], ["clip-out","clip-end"]]) {
  element(button).addEventListener("click", () => { element(field).value = markClipTime(element("clip-player").currentTime); });
}
for (const mode of ["video", "audio"]) element("clip-" + mode).addEventListener("click", () => exportClip(mode));

function mediaCard(item) {
  const card = document.createElement("article");
  card.className = "asset";
  card.dataset.assetId = item.id;
  card.dataset.kind = item.kind;
  const isImage = item.kind === "image";
  const preview = document.createElement(isImage ? "button" : "div");
  preview.className = "asset-preview";
  const kind = document.createElement("span");
  kind.textContent = t(item.kind);
  kind.setAttribute("aria-hidden", "true");
  preview.append(kind);
  if (item.preview) {
    const image = document.createElement("img");
    image.alt = "";
    image.loading = "lazy";
    image.decoding = "async";
    const source = `/api/preview/${results.scan}/${item.posterImageId ?? item.id}`;
    let useThumbnail = isImage && item.previewThumbnail;
    image.addEventListener("error", () => {
      if (useThumbnail) {
        useThumbnail = false;
        image.src = source;
      } else {
        image.remove();
      }
    });
    image.src = useThumbnail ? source + "?thumbnail=1" : source;
    preview.append(image);
  }
  if (isImage) {
    preview.type = "button";
    preview.classList.add("image-trigger");
    preview.id = `image-trigger-${item.id}`;
    preview.setAttribute("aria-label", t("previewImage", imageTitle(item)));
    preview.setAttribute("aria-controls", "image-viewer");
    preview.setAttribute("aria-expanded", "false");
    const caption = document.createElement("span");
    caption.className = "preview-caption";
    caption.textContent = t("viewImage");
    preview.append(caption);
    preview.addEventListener("click", () => {
      if (previewedImage === item) {
        closeImageViewer(true);
        return;
      }
      previewedImage = item;
      renderImageViewer();
      const panel = element("image-viewer");
      panel.focus({ preventScroll: true });
      panel.scrollIntoView({ block: "start" });
    });
  }

  const label = document.createElement("label");
  label.className = "select-asset";
  const box = document.createElement("input");
  box.type = "checkbox";
  const captionName = item.kind === "subtitle" ? captionOptionLabel(item) : "";
  const captionSuffix = captionName && item.language ? ` - ${item.language}` : "";
  const title = captionSuffix && item.name.endsWith(captionSuffix) ? item.name.slice(0, -captionSuffix.length) : item.name;
  const accessibleTitle = captionName ? `${title} · ${captionName}` : item.name;
  box.setAttribute("aria-label", t("selectItem", accessibleTitle));
  box.dataset.item = item.id;
  box.addEventListener("change", () => {
    if (box.checked && selected.size >= results.maxBatch) {
      box.checked = false;
      status(archiveStatus, "selectLimit", [results.maxBatch]);
      return;
    }
    if (box.checked) selected.add(item.id);
    else selected.delete(item.id);
    resetArchive();
    updateSelection();
  });
  label.append(box);

  const content = document.createElement("div");
  content.className = "asset-content";
  const name = document.createElement("p");
  name.className = "asset-name";
  name.textContent = item.purpose === "audio-preview" ? t("audioPreviewName", item.name)
    : isImage ? imageTitle(item) : title;
  name.title = name.textContent;
  const host = document.createElement("p");
  host.className = "asset-host";
  host.textContent = [item.kind === "audio" && t("audioTrack"), captionName,
    item.kind === "subtitle" && item.format, item.platform || item.host].filter(Boolean).join(" · ");
  host.title = item.host;
  const footer = document.createElement("div");
  footer.className = "asset-footer";
  const save = document.createElement("button");
  save.className = "save-file";
  save.type = "button";
  save.addEventListener("click", () => {
    const index = formatIndex(item);
    startBrowserDownloads([{ item, index, url: fileUrl(item, index) }]);
  });
  const formats = itemFormats(item);
  const index = formatIndex(item);
  content.append(name, host);
  if (formats.length > 1) {
    const quality = document.createElement("select");
    quality.className = "quality";
    quality.setAttribute("aria-label", `${t(item.kind === "audio" ? "audioTrack" : "quality")} · ${item.name}`);
    for (const [index, format] of formats.entries()) {
      const option = document.createElement("option");
      option.value = String(index);
      option.textContent = formatLabel(item, format);
      option.disabled = !canSave(format);
      quality.append(option);
    }
    quality.value = String(index);
    quality.addEventListener("change", () => {
      const index = Number(quality.value);
      if (activeAudioPreview?.itemId === item.id) closeAudioPreview();
      if (clipSession?.item.id === item.id) closeClip();
      chosenFormats.set(item.id, index);
      updateFormat(index);
      if (!canSave(formats[index])) selected.delete(item.id);
      resetArchive();
      updateSelection();
    });
    content.append(quality);
  } else {
    const format = document.createElement("span");
    format.className = "asset-type";
    format.textContent = formatLabel(item, formats[index]);
    if (item.kind === "audio") content.append(format);
    else footer.append(format);
  }

  let subtitlePicker;
  if (item.kind === "video" && results.embeddedSubtitles) {
    subtitlePicker = document.createElement("label");
    subtitlePicker.className = "asset-subtitles";
    const text = document.createElement("span");
    text.textContent = t("attachSubtitle");
    const choice = document.createElement("select");
    choice.className = "quality";
    choice.autocomplete = "off";
    choice.addEventListener("change", () => {
      const candidate = choice.value === "" ? undefined : Number(choice.value);
      if (item.subtitleIds?.includes(candidate)) chosenSubtitles.set(item.id, candidate);
      else chosenSubtitles.delete(item.id);
      resetArchive();
      updateNamePreview();
    });
    subtitlePicker.append(text, choice);
    content.append(subtitlePicker);
  }

  let clip;
  if (item.kind === "video" && results.clipExport) {
    clip = document.createElement("button");
    clip.className = "quiet";
    clip.type = "button";
    clip.textContent = t("clipAction");
    clip.addEventListener("click", () => openClip(item, clip));
    if (clipSession?.item === item) clipSession.trigger = clip;
    footer.append(clip);
  }
  let device = null;
  if (["video", "audio"].includes(item.kind) && window.DeviceTools && (window.AudioContext || window.webkitAudioContext)) {
    device = document.createElement("button");
    device.className = "quiet"; device.type = "button";
    device.textContent = language === "zh" ? "在此设备处理" : "Process on device";
    device.addEventListener("click", () => window.DeviceTools.open(item, fileUrl(item, formatIndex(item)),
      Boolean(results.ffmpeg && results.clipExport)));
    footer.append(device);
  }
  const listen = item.kind === "audio" ? audioPreviewButton(item, content) : null;
  if (listen) footer.append(listen);
  function updateFormat(index) {
    const enabled = canSave(formats[index]);
    box.dataset.canSave = String(enabled);
    if (listen) listen.disabled = !enabled;
    if (device) device.disabled = !enabled;
    updateSubtitlePicker(subtitlePicker, item);
    save.textContent = enabled && listen ? t("saveAudio") : t(enabled ? "download" : "ffmpeg_required");
    save.disabled = !enabled;
    if (enabled) {
      save.setAttribute("aria-label", t("downloadItem", accessibleTitle));
      save.removeAttribute("aria-disabled");
    } else {
      save.setAttribute("aria-disabled", "true");
    }
  }

  updateFormat(index);
  footer.append(save);
  content.append(footer);
  card.append(preview, label, content);
  return card;
}

function updateSelection() {
  updateNamePreview();
  folderButton.disabled = Boolean(folderJob) || !results || selected.size === 0;
  if (!results) return;
  for (const box of document.querySelectorAll("[data-item]")) {
    box.checked = selected.has(Number(box.dataset.item));
    box.disabled = box.dataset.canSave === "false";
  }
  element("selected-count").textContent = t("selected", selected.size);
  const canSelect = visibleItems().some(item => downloadable(item) && !selected.has(item.id));
  element("select-all").disabled = !canSelect || selected.size >= results.maxBatch;
  element("clear").disabled = selected.size === 0;
  downloadButton.disabled = selected.size === 0;
  element("archive").disabled = Boolean(archiveRequest) || selected.size === 0;
  const preferFolder = canPickFolder && selected.size > 1;
  folderButton.className = preferFolder ? "primary" : "quiet";
  downloadButton.className = preferFolder ? "quiet" : "primary";
  element("archive").hidden = !saveArchive.hidden;
}

function setLanguage() {
  const button = element("language");
  button.textContent = language === "zh" ? "English" : "简体中文";
  button.lang = language === "zh" ? "en" : "zh-CN";
  document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
  document.title = t("title");
  for (const item of document.querySelectorAll("[data-text]")) item.textContent = t(item.dataset.text);
  element("filters").setAttribute("aria-label", t("filterLabel"));
  for (const target of document.querySelectorAll("[data-message]")) {
    const key = target.dataset.message;
    if (key) target.textContent = messageText(key, JSON.parse(target.dataset.arguments), target.dataset.stage);
  }
  renderGallery(false, true);
  if (clipSession) window.ClipCaptions?.changeLanguage();
  renderReports();
}

element("language").addEventListener("click", () => {
  language = language === "zh" ? "en" : "zh";
  setLanguage();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (isScanning) return;
  const urls = readLinks(element("url").value);
  if (urls.length < 1 || urls.length > 8) {
    status(scanStatus, "too_many_links", [8], true);
    return;
  }
  isScanning = true;
  scanController = new AbortController();
  element("cancel-scan").hidden = false;
  closeClip();
  closeAudioPreview();
  element("scan-button").disabled = true;
  archiveRequest?.abort();
  archiveRequest = null;
  resetArchive();
  selected.clear();
  chosenFormats.clear();
  chosenSubtitles.clear();
  closeImageViewer(false);
  dimensionJob?.abort();
  results = null;
  reports = [];
  networkRoute = "";
  element("link-reports").open = false;
  renderReports();
  view = "all";
  element("results").hidden = true;
  element("gallery").replaceChildren();
  status(scanStatus, "scanning");
  try {
    const stream = typeof ReadableStream === "function" && typeof TextDecoder === "function";
    const response = await request("/api/collect", {urls, stream}, scanController.signal);
    if (response.headers.get("Content-Type")?.includes("application/x-ndjson")) {
      await readScanStream(response, showScanSnapshot);
    } else {
      showScanSnapshot({...await response.json(), done: true});
    }
  } catch (error) {
    if (scanController.signal.aborted) status(scanStatus, results ? "stoppedScan" : "stoppedEmpty");
    else if (results) status(scanStatus, "interruptedScan", [], true);
    else showError(scanStatus, error, "collectStage");
  } finally {
    scanController = null;
    element("cancel-scan").hidden = true;
    isScanning = false;
    element("scan-button").disabled = false;
  }
});

element("cancel-scan").addEventListener("click", () => scanController?.abort());
window.addEventListener("pagehide", () => scanController?.abort());

async function readScanStream(response, onSnapshot) {
  let complete = false;
  function parseLine(line) {
    if (!line.trim()) return;
    const snapshot = JSON.parse(line);
    if (snapshot.error) throw snapshot;
    onSnapshot(snapshot);
    complete = snapshot.done === true;
  }
  // Some embedded browsers expose fetch but can only deliver the complete response body.
  if (!response.body?.getReader) {
    for (const line of (await response.text()).split("\n")) {
      parseLine(line);
      if (complete) return;
    }
    throw {error: "interruptedScan"};
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (!complete) {
      const {value, done} = await reader.read();
      pending += decoder.decode(value, {stream: !done});
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        parseLine(line);
        if (complete) break;
      }
      if (done) {
        if (!complete) parseLine(pending);
        if (!complete) throw {error: "interruptedScan"};
        break;
      }
    }
  } finally {
    if (!complete) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function showScanSnapshot(data) {
  reports = data.sources;
  networkRoute = ["proxy", "direct"].includes(data.networkRoute) ? data.networkRoute : "";
  if (reports.some(source => !source.count && source.issues.length)) element("link-reports").open = true;
  renderReports();
  if (data.items.length) {
    if (results) {
      // Preserve dimensions measured on-device and objects referenced by active previews.
      for (let i = 0; i < results.items.length; i++) {
        const updated = data.items[i];
        if (updated.subtitleIds) results.items[i].subtitleIds = updated.subtitleIds;
      }
      results.items.push(...data.items.slice(results.items.length));
      if (clipSession) window.ClipCaptions?.update(clipSession.item);
      Object.assign(results, {title: data.title, total: data.total, sources: reports});
    } else {
      results = data;
    }
    const source = reports.length === 1 ? reports[0].host : "";
    element("source-host").textContent = data.title === source ? "" : source;
    element("results").hidden = false;
    renderGallery(true);
  }
  if (!data.done) {
    status(scanStatus, "scanProgress", [data.completedSources, data.sourceCount]);
  } else if (!data.items.length) {
    status(scanStatus, reports.some(report => report.issues.some(issue => issue.error !== "no_media")) ? "noResultDetails" : "noResults");
  } else {
    const needsRestart = data.sharedPreparations !== true || data.audioTracks !== true || data.embeddedSubtitles !== true
      || data.items.some(item => !Array.isArray(item.variants));
    const linkedCaptions = attachedSubtitleIds().size;
    const message = needsRestart ? "server_outdated" : data.total > data.items.length
      ? linkedCaptions ? "groupedTruncated" : "truncated" : null;
    const args = linkedCaptions ? [data.items.length - linkedCaptions, linkedCaptions] : [data.items.length, data.total];
    status(scanStatus, message, args, needsRestart);
    if (Number(element("min-width").value) > 0 || Number(element("min-height").value) > 0) refreshImageFilter(true);
  }
}

function readLinks(value) {
  const matches = value.match(/https?:\/\/[^\s<>"'，。；！？]+/gi) || [];
  return [...new Set(matches.map(url => url.replace(/[)）】,。]+$/u, "")))];
}

for (const button of filters) {
  button.addEventListener("click", () => {
    view = button.dataset.filter;
    renderGallery();
  });
}

element("select-all").addEventListener("click", () => {
  const remaining = visibleItems().filter(item => downloadable(item) && !selected.has(item.id));
  const room = results.maxBatch - selected.size;
  resetArchive();
  for (const item of remaining.slice(0, room)) selected.add(item.id);
  if (remaining.length > room) status(archiveStatus, "selectLimit", [results.maxBatch]);
  updateSelection();
});

element("clear").addEventListener("click", () => {
  selected.clear();
  resetArchive();
  updateSelection();
});

downloadButton.addEventListener("click", () => {
  if (results && selected.size) startBrowserDownloads(selectedFiles());
});

const nativeProgress = {
  embeddingSubtitles: "embeddingSubtitles",
  translatingSubtitles: "translatingSubtitles",
  folderRateLimited: "sourceRateRetrying",
  folderExtractingAudio: "nativeExtractingAudio",
  restartingSource: "restartingSource",
  refreshingSource: "refreshingSource",
  folderPreparing: "nativePreparing", folderDownloading: "nativeDownloading",
  folderMerging: "nativeMerging", folderTranscoding: "nativeTranscoding", folderReady: "nativePreparing",
};
const browserFiles = new Map();
const browserQueue = [];
let activeBrowserFiles = 0;
let localCaptionJob = 0;
const taskStoragePrefix = "pms.download.";
const taskStorageAge = 6 * 60 * 60 * 1000;

function rememberedTasks() {
  try {
    const storage = window.localStorage;
    const files = [];
    for (const key of Object.keys(storage)) {
      if (!key.startsWith(taskStoragePrefix)) continue;
      const id = key.slice(taskStoragePrefix.length);
      let record;
      try { record = JSON.parse(storage.getItem(key)); } catch { /* Remove the unreadable record. */ }
      if (!/^[A-Za-z0-9_-]{22}$/.test(id) || !record?.item?.name || !Number.isFinite(record.created)
          || Date.now() - record.created >= taskStorageAge
          || !/^\/api\/file\/[A-Za-z0-9_-]{22}\/\d{1,3}\?format=\d{1,2}$/.test(record.url)) {
        storage.removeItem(key);
        continue;
      }
      files.push({...record, task: {id, destination: record.destination}, restored: true});
    }
    return files.sort((a, b) => a.created - b.created);
  } catch {
    return [];
  }
}

function rememberTask(file, destination) {
  if (file.task && !file.task.removed) return file.task;
  if (!file.recoverable || file.localCaption || file.imageFormat !== "original") return undefined;
  try {
    const {id: itemId, name, kind, host, platform} = file.item;
    const {url, index, rules, ordinal, subtitle, caption, originalSubtitle, localCaptionImport} = file;
    const id = btoa(String.fromCharCode(...window.crypto.getRandomValues(new Uint8Array(16))))
      .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    window.localStorage.setItem(taskStoragePrefix + id, JSON.stringify({
      url, index, rules, ordinal, subtitle, caption, originalSubtitle, localCaptionImport, destination,
      item: {id: itemId, name, kind, host, platform}, label: downloadJobLabel(file), created: Date.now(),
      recoverable: true, imageFormat: "original",
    }));
    return {id, destination};
  } catch {
    return undefined;
  }
}

function releaseTicket(ticket) {
  return fetch(ticket, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", keepalive: true,
  }).catch(() => {});
}

function forgetTask(task) {
  task.removed = true;
  try { window.localStorage.removeItem(taskStoragePrefix + task.id); } catch { /* Storage may be disabled. */ }
  return releaseTicket("/api/prepared/" + task.id);
}

async function prepareDownload(url, signal, report, subtitle, localCaption, task, retry) {
  const source = new URL(url, location.href);
  const body = {format: Number(source.searchParams.get("format") || 0)};
  if (localCaption) body.localCaption = localCaption;
  else if (Number.isInteger(subtitle)) body.subtitle = subtitle;
  if (task) body.task = task.id;
  const response = await request(source.pathname.replace("/api/file/", "/api/prepare/"), body);
  const { ticket } = await response.json();
  let cleanup;
  const release = () => cleanup ??= !task || task.removed ? releaseTicket(ticket) : Promise.resolve();
  signal.addEventListener("abort", release, { once: true });
  try {
    signal.throwIfAborted();
    if (task && retry) await request(ticket, {retry: true}, signal);
    let retries = 0;
    let pollDelay = 200;
    while (true) {
      signal.throwIfAborted();
      let progress;
      try {
        const state = await fetch(ticket, { signal, cache: "no-store" });
        if (!state.ok) throw await responseProblem(state);
        progress = await state.json();
        retries = 0;
      } catch (error) {
        signal.throwIfAborted();
        if (error?.error || ++retries >= 3) throw error;
      }
      if (progress?.state === "ready") return { ...progress, ticket, release };
      if (progress) report(folderStages[progress.stage] || "folderPreparing", progress);
      await new Promise(resolve => setTimeout(resolve, pollDelay));
      pollDelay = Math.min(pollDelay * 2, 900);
    }
  } catch (error) {
    await release();
    throw error;
  } finally {
    signal.removeEventListener("abort", release);
  }
}

function exportSettings() {
  return typeof ExportRules === "undefined" ? null : ExportRules.snapshot(
    element("name-template")?.value, element("archive-by")?.value || "none");
}

function snapshotExports(files) {
  const rules = exportSettings();
  const format = typeof selectedImageFormat === "function" ? selectedImageFormat() : "original";
  return files.map((file, index) => {
    const subtitle = selectedSubtitle(file.item, file.index);
    const caption = Number.isInteger(subtitle) ? results.items.find(track => track.id === subtitle) : undefined;
    const originals = Number.isInteger(subtitle) ? results.items.filter(track => track.kind === "subtitle"
      && track.id !== subtitle && !track.translated && file.item.subtitleIds.includes(track.id)) : [];
    const originalSubtitle = originals.find(track => track.originalAutomatic) || originals.find(track => !track.automatic);
    return { ...file, rules, ordinal: index + 1, subtitle, caption, originalSubtitle,
      recoverable: results?.recoverableDownloads === true,
      localCaptionImport: results?.localCaptionImport === true,
      imageFormat: file.item.kind === "image" ? format : "original" };
  });
}

function exportPath(file, original) {
  return file.rules ? ExportRules.output(file.rules, file.item, file.ordinal, original) : {name: original, folder: ""};
}

function downloadJobLabel({item, index, subtitle, localCaption}) {
  const format = item.kind === "video" && itemFormats(item)[index];
  if (!format) return item.name;
  const quality = format.height ? `${format.height}p` : "";
  const container = (Number.isInteger(subtitle) || localCaption) && format.subtitleFormat
    ? format.subtitleFormat : format.format;
  return [quality, container, item.name].filter(Boolean).join(" · ");
}

function updateNamePreview() {
  const preview = element("name-preview"), rules = exportSettings();
  if (!preview || !rules) return;
  const item = results?.items?.find(i => selected.has(i.id)) || results?.items?.[0] ||
    {name: "photo.jpg", kind: "image", host: "example.org"};
  let name = item.name;
  const converted = item.kind === "image" && typeof selectedImageFormat === "function" && selectedImageFormat();
  const index = formatIndex(item);
  const selectedFormat = itemFormats(item)[index];
  const subtitleId = selectedSubtitle(item, index);
  const caption = subtitleId === undefined ? undefined : results.items.find(track => track.id === subtitleId);
  const ext = converted && converted !== "original" ? (converted === "jpeg" ? "jpg" : converted)
    : String((caption ? selectedFormat.subtitleFormat : selectedFormat?.format) || "").toLowerCase();
  if (caption) {
    const languageTag = /^[A-Za-z0-9-]{1,40}$/.test(caption.language || "") ? "-" + caption.language : "";
    const tag = " - captions" + languageTag;
    const stem = Array.from(selectedFormat.subtitleStem || item.name).slice(0, 60 - tag.length).join("");
    name = stem + tag + "." + ext;
  } else if (ext && ext !== "hls" && !name.toLowerCase().endsWith("." + ext)) {
    name = name.replace(/\.[A-Za-z0-9]{1,5}$/, "") + "." + ext;
  }
  const path = ExportRules.output(rules, item, 1, name);
  preview.textContent = [path.folder, path.name].filter(Boolean).join("/");
}

for (const [id, event] of [["name-template", "input"], ["archive-by", "change"], ["image-format", "change"]]) {
  element(id)?.addEventListener(event, () => {
    archiveRequest?.abort();
    archiveRequest = null;
    updateNamePreview();
    resetArchive();
    if (results) updateSelection();
  });
}

async function prepareExport(file, signal, report) {
  try {
    if (file.imageFormat && file.imageFormat !== "original") {
      const output = await convertedImageFile(file.item, file.imageFormat, signal, file.url);
      signal.throwIfAborted();
      const url = URL.createObjectURL(output.blob);
      return { url, name: output.name, size: output.blob.size, local: true,
        release: async () => URL.revokeObjectURL(url) };
    }
    return await prepareDownload(file.url, signal, report, file.subtitle, file.localCaption, file.task, file.retry);
  } catch (issue) {
    signal.throwIfAborted();
    throw {error: issue?.error || "requestError", detail: issue?.detail, retryAfter: issue?.retryAfter,
      sourceStage: issue?.sourceStage, stage: "prepareStage"};
  }
}

const browserExportLeases = new Set();
function clearBrowserExports() {
  for (const release of browserExportLeases) release().catch(() => {});
  browserExportLeases.clear();
}

async function readLocalCaption(file) {
  const maxBytes = 2 * 1024 * 1024;
  if (file.size > maxBytes) throw {error: "captionTooLarge"};
  if (!/\.(srt|vtt)$/i.test(file.name)) throw {error: "captionInvalid"};
  const raw = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
  const cues = CaptionTools.parse(raw);
  if (!cues.length) throw {error: "captionInvalid"};
  const end = cues.reduce((last, cue) => Math.max(last, cue.endMs), 0);
  const vtt = CaptionTools.sliceVtt(cues, 0, end);
  if (new TextEncoder().encode(vtt).byteLength > maxBytes) throw {error: "captionTooLarge"};
  return vtt;
}

function addLocalCaptionAction(job) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".srt,.vtt";
  input.hidden = true;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet";
  button.dataset.text = "downloadWithLocalCaptions";
  button.textContent = t(button.dataset.text);
  button.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    button.disabled = true;
    try {
      const localCaption = await readLocalCaption(file);
      if (job.row.isConnected) queueBrowserDownloads([{
        ...job, task: undefined, caption: undefined, label: undefined, retry: false, subtitle: undefined, localCaption,
      }]);
    } catch (error) {
      showError(job.message, {error: error?.error || "captionInvalid"});
    } finally {
      button.disabled = false;
    }
  });
  job.actions.append(" ", button, input);
}

function addCaptionDownloadActions(job, error) {
  const rateLimited = error?.error === "upstream_status" && error.detail === 429
    && ["subtitle", "originalSubtitle"].includes(error.sourceStage);
  if ((!rateLimited && error?.error !== "captionTranslationFailed") || !Number.isInteger(job.subtitle)) return;
  const addAction = (label, subtitle) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    button.textContent = label;
    button.addEventListener("click", () => {
      button.disabled = true;
      const caption = Number.isInteger(subtitle) ? job.originalSubtitle : undefined;
      queueBrowserDownloads([{ ...job, task: undefined, label: undefined, retry: false, subtitle, caption }]);
    }, { once: true });
    job.actions.append(" ", button);
  };
  if (error.sourceStage !== "originalSubtitle" && job.originalSubtitle && job.originalSubtitle.id !== job.subtitle) {
    addAction(t("downloadOriginalCaptions", captionOptionLabel(job.originalSubtitle)), job.originalSubtitle.id);
  }
  addAction(t("downloadWithoutCaptions"), undefined);
  if (job.localCaptionImport && typeof CaptionTools !== "undefined") addLocalCaptionAction(job);
}

async function saveBrowserFile(job) {
  job.actions.replaceChildren();
  try {
    const prepared = await prepareExport(job, job.controller.signal, (stage, progress) => {
      status(job.message, nativeProgress[stage], [progress]);
    });
    job.controller.signal.throwIfAborted();
    const link = document.createElement("a");
    const original = prepared.name || job.item.name;
    const { name } = exportPath(job, original);
    const automatic = !job.restored && job.task?.destination !== "folder";
    link.download = name;
    link.href = prepared.local || name === original ? prepared.url : prepared.url + "?name=" + encodeURIComponent(name);
    if (prepared.local) browserExportLeases.add(prepared.release);
    link.className = "quiet";
    link.dataset.text = automatic ? "saveAgain" : "taskSave";
    link.textContent = t(link.dataset.text);
    link.addEventListener("click", async event => {
      if (!event.isTrusted || prepared.local) return;
      event.preventDefault();
      try {
        const check = await fetch(link.href, { method: "HEAD" });
        if (!check.ok) throw { error: "serviceStatus", detail: check.status };
        link.click();
      } catch (error) {
        showError(job.message, error, "saveStage");
      }
    });
    job.actions.append(" ", link);
    if (job.task?.destination === "folder" && canPickFolder) addTaskFolderSave(job);
    if (prepared.captionTranslation) {
      status(job.message, automatic ? "nativeReadyTranslated" : "taskReadyTranslated", [prepared.captionTranslation]);
    } else {
      status(job.message, automatic ? "nativeReady" : "taskReady");
    }
    if (automatic) link.click();
  } catch (error) {
    if (!job.controller.signal.aborted) {
      showError(job.message, error, "saveStage");
      if (job.task) {
        const retry = taskButton("taskRetry");
        retry.addEventListener("click", () => {
          if (browserFiles.has(job.key)) return;
          job.retry = true;
          job.controller = new AbortController();
          enqueueBrowserJob(job);
          runBrowserQueue();
        });
        job.actions.append(retry);
      }
      addCaptionDownloadActions(job, error);
    }
  } finally {
    browserFiles.delete(job.key);
    activeBrowserFiles--;
    runBrowserQueue();
  }
}

function taskButton(text) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet";
  button.dataset.text = text;
  button.textContent = t(text);
  return button;
}

function addTaskFolderSave(job) {
  const button = taskButton("saveFolder");
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const folder = await window.showDirectoryPicker({mode: "readwrite"});
      if (job.task.removed) return;
      const writer = {controller: job.controller, reservedNames: new Map()};
      const filename = await writeDownload(folder, job, writer, (stage, progress) => {
        if (stage === "folderWriting") status(job.message, stage, [1, 1, progress]);
      });
      void forgetTask(job.task);
      status(job.message, "folderFileSaved", [filename]);
      job.actions.replaceChildren();
    } catch (error) {
      if (error.name !== "AbortError") status(job.message, folderSaveError(error), issueArgs(error), true, "saveStage");
    } finally {
      button.disabled = false;
    }
  });
  job.actions.append(" ", button);
}

function enqueueBrowserJob(job) {
  status(job.message, "nativeQueued");
  browserFiles.set(job.key, job);
  browserQueue.push(job);
}

function runBrowserQueue() {
  while (browserQueue.length && activeBrowserFiles < 3) {
    const job = browserQueue.shift();
    if (job.controller.signal.aborted) {
      browserFiles.delete(job.key);
      continue;
    }
    activeBrowserFiles++;
    void saveBrowserFile(job);
  }
}

function startBrowserDownloads(files) {
  if (results?.preparedDownloads !== true) {
    status(archiveStatus, "server_outdated", [], true);
    return;
  }
  queueBrowserDownloads(snapshotExports(files));
}

function queueBrowserDownloads(files) {
  if (!files.length) return;
  const list = element("browser-downloads");
  element("download-task-panel").hidden = false;
  list.hidden = false;
  if (!browserFiles.size) {
    clearBrowserExports();
    list.replaceChildren(...Array.from(list.children).filter(row => row.dataset.taskId));
  }
  for (const file of files) {
    const { url } = file;
    const captionKey = file.localCaption ? `local-caption-${++localCaptionJob}` : file.subtitle ?? "";
    const key = file.restored && file.task ? file.task.id : `${url}#${captionKey}`;
    if (browserFiles.has(key)) continue;
    const task = rememberTask(file, "browser");
    const row = document.createElement("p");
    row.className = "status download-task";
    const message = document.createElement("span");
    message.className = "status native-file-status";
    message.setAttribute("role", "status");
    const title = document.createElement("strong");
    title.className = "download-task-title";
    title.textContent = [file.label || downloadJobLabel(file), file.caption && captionOptionLabel(file.caption)]
      .filter(Boolean).join(" · ");
    const actions = document.createElement("span");
    actions.className = "download-task-actions";
    row.append(title, message, actions);
    list.append(row);
    const job = { ...file, task, key, row, message, actions, controller: new AbortController() };
    if (task) {
      row.dataset.taskId = task.id;
      const remove = taskButton("taskRemove");
      remove.addEventListener("click", () => {
        void forgetTask(task);
        job.controller.abort();
        row.remove();
        element("download-task-panel").hidden = list.children.length === 0;
      });
      row.append(remove);
    }
    enqueueBrowserJob(job);
  }
  runBrowserQueue();
}

window.addEventListener("pagehide", event => {
  closeClip();
  closeAudioPreview();
  clearBrowserExports();
  if (!event?.persisted) {
    browserQueue.length = 0;
    for (const job of browserFiles.values()) job.controller.abort();
  }
});

function responseFilename(response) {
  const header = response.headers.get("Content-Disposition") || "";
  const encoded = header.match(/filename\*=UTF-8''([^;]+)/i);
  const fallback = header.match(/filename="([^"]+)"/i);
  if (encoded) {
    try { return decodeURIComponent(encoded[1]); } catch { /* Use the plain filename. */ }
  }
  return fallback?.[1] || "media";
}

async function createFolderFile(folder, name, signal, reservedNames) {
  const safe = name.replace(/[<>:"/\\|?*\x00-\x1f\x7f]/g, "_").replace(/^[ .]+|[ .]+$/g, "") || "media";
  const dot = safe.lastIndexOf(".");
  const stem = dot > 0 ? safe.slice(0, dot) : safe;
  const suffix = dot > 0 ? safe.slice(dot) : "";
  for (let sequence = 1; ; sequence++) {
    signal.throwIfAborted();
    const candidate = sequence === 1 ? safe : `${stem}-${sequence}${suffix}`;
    const key = candidate.normalize("NFC").toLowerCase();
    if (reservedNames.has(key)) continue;
    try {
      await folder.getFileHandle(candidate);
    } catch (error) {
      if (error.name === "TypeMismatchError") continue;
      if (error.name !== "NotFoundError") throw error;
      signal.throwIfAborted();
      if (reservedNames.has(key)) continue;
      reservedNames.add(key);
      try {
        return await folder.getFileHandle(candidate, { create: true });
      } catch (error) {
        reservedNames.delete(key);
        throw error;
      }
    }
  }
}

function sizeLabel(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

const folderStages = {
  embeddingSubtitles: "embeddingSubtitles",
  translatingSubtitles: "translatingSubtitles",
  rateLimited: "folderRateLimited",
  extractingAudio: "folderExtractingAudio",
  restarting: "restartingSource",
  refreshing: "refreshingSource",
  preparing: "folderPreparing",
  downloading: "folderDownloading",
  merging: "folderMerging",
  transcoding: "folderTranscoding",
  sending: "folderReady",
};

async function fetchFolderPart(url, offset, signal, etag) {
  const headers = offset ? { Range: "bytes=" + offset + "-" } : {};
  if (offset && etag) headers["If-Range"] = etag;
  let response;
  try {
    response = await fetch(url, { headers, signal });
  } catch {
    signal.throwIfAborted();
    throw { error: "folderInterrupted" };
  }
  if (!response.ok) throw await responseProblem(response);
  if (!response.body) throw { error: "folderInterrupted" };
  return response;
}

async function writeDownload(folder, entry, job, report) {
  const signal = job.controller.signal;
  const prepared = await prepareExport(entry, signal, report);
  let file;
  let writable;
  let group = "";
  let received = 0;
  let total = 0;
  let etag;
  let nextReport = 0;
  let chunks = [];
  let buffered = 0;

  async function flushChunks() {
    if (!buffered) return;
    const block = chunks.length === 1 ? chunks[0] : new Blob(chunks);
    await writable.write(block);
    received += buffered;
    chunks = [];
    buffered = 0;
  }

  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      let reader;
      try {
        signal.throwIfAborted();
        const response = await fetchFolderPart(prepared.url, received, signal, etag);
        reader = response.body.getReader();
        if (response.status === 206) {
          const range = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get("Content-Range") || "");
          if (!total || !range || Number(range[1]) !== received || Number(range[2]) !== total - 1
              || Number(range[3]) !== total || (etag && response.headers.get("ETag") !== etag)) {
            throw { error: "folderInterrupted" };
          }
        } else {
          total = Number(response.headers.get("Content-Length"));
          etag = response.headers.get("ETag");
          if (received) {
            await writable.truncate(0);
            await writable.seek(0);
            received = 0;
          }
        }
        if (!file) {
          const path = exportPath(entry, prepared.name || responseFilename(response));
          group = path.folder;
          if (group) folder = await folder.getDirectoryHandle(group, {create: true});
          const key = group.toLowerCase();
          if (!job.reservedNames.has(key)) job.reservedNames.set(key, new Set());
          file = await createFolderFile(folder, path.name, signal, job.reservedNames.get(key));
          writable = await file.createWritable({ mode: "exclusive" });
        }
        report("folderWriting", { bytes: received, total });
        while (true) {
          signal.throwIfAborted();
          const { done, value } = await reader.read().catch(() => { throw { error: "folderInterrupted" }; });
          if (done) break;
          chunks.push(value);
          buffered += value.byteLength;
          if (total && received + buffered > total) throw { error: "folderInterrupted" };
          if (buffered >= 1024 * 1024) await flushChunks();
          const now = performance.now();
          if (now >= nextReport) {
            report("folderWriting", { bytes: received + buffered, total });
            nextReport = now + 250;
          }
        }
        if (received + buffered === 0 || (total && received + buffered !== total)) throw { error: "folderInterrupted" };
        await flushChunks();
        break;
      } catch (error) {
        if (reader) await reader.cancel().catch(() => {});
        signal.throwIfAborted();
        if (attempt || error?.error !== "folderInterrupted" || (total && received + buffered >= total)) throw error;
        await flushChunks();
        report("folderRetry");
      } finally {
        reader?.releaseLock();
      }
    }
    signal.throwIfAborted();
    report("folderFinishing", { bytes: received, total });
    await writable.close();
    return group ? group + "/" + file.name : file.name;
  } catch (error) {
    if (writable) await writable.abort().catch(() => {});
    if (file && error?.name !== "NoModificationAllowedError") {
      try {
        if ((await file.getFile()).size === 0) await folder.removeEntry(file.name);
      } catch { /* The folder may no longer be available. */ }
    }
    throw error;
  } finally {
    prepared.release().catch(() => {});
  }
}

function folderSaveError(error) {
  if (error?.error) return error.error;
  if (error?.name === "QuotaExceededError") return "folderNoSpace";
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError") return "folderPermission";
  return error?.name === "TypeError" ? "folderInterrupted" : "folderError";
}

function stopFolder(cancelTasks) {
  if (!folderJob || folderJob.controller.signal.aborted) return;
  if (cancelTasks) {
    for (const file of folderJob.files) if (file.task && !file.task.removed) void forgetTask(file.task);
  }
  folderJob.controller.abort();
  cancelFolder.disabled = true;
  status(folderStatus, "folderCancelling");
}

cancelFolder.addEventListener("click", () => stopFolder(true));
window.addEventListener("pagehide", () => stopFolder(false));

async function folderDestination(retry) {
  const options = { mode: "readwrite" };
  if (retry && !retry.reselect) {
    try {
      if (!retry.folder.queryPermission || await retry.folder.queryPermission(options) === "granted") return retry.folder;
    } catch { /* The saved handle may no longer be accessible. */ }
    retry.reselect = true;
  }
  return window.showDirectoryPicker(options);
}

folderButton.addEventListener("click", () => {
  if (!results || !selected.size || folderJob || !canPickFolder) return;
  folderTransfer.hidden = false;
  folderFiles.replaceChildren();
  folderFiles.hidden = true;
  folderFailures = null;
  retryFolder.hidden = true;
  if (!results.preparedDownloads) {
    status(folderStatus, "server_outdated", [], true);
    return;
  }
  return saveFolderFiles(selectedFiles());
});

retryFolder.addEventListener("click", () => {
  if (!folderFailures || folderJob) return;
  return saveFolderFiles(folderFailures.files, folderFailures);
});

async function saveFolderFiles(files, retry = null) {
  const controller = new AbortController();
  if (!retry) files = snapshotExports(files);
  const job = { controller, files, reservedNames: new Map() };
  folderJob = job;
  retryFolder.hidden = true;
  folderTransfer.classList.add("active");
  status(folderStatus, retry && !retry.reselect ? "folderRetryBatch" : "folderChoosing", [0, files.length, 0, 0]);
  updateSelection();
  const previousSaved = retry?.saved ?? 0;
  const stillFailed = new Set(retry ? files : []);
  let folder;
  let reselect = false;
  let saved = 0;
  let failed = 0;
  let active = 0;
  let next = 0;

  function updateTotals() {
    if (controller.signal.aborted) return;
    status(folderStatus, retry ? "folderRetryBatch" : "folderBatch", [saved, files.length, active, failed]);
    if (files.length > 1) {
      folderProgress.max = files.length;
      folderProgress.value = saved + failed;
    }
  }

  async function worker(folder) {
    while (next < files.length && !controller.signal.aborted) {
      const index = next++;
      const file = files[index];
      const { url, state } = file;
      active++;
      updateTotals();
      const report = (key, { bytes = 0, total = 0, segmentsDone = 0, segmentsTotal = 0, retryAfter, sourceStage } = {}) => {
        if (controller.signal.aborted) return;
        status(state, key, [index + 1, files.length, { bytes, total, segmentsDone, segmentsTotal, retryAfter, sourceStage }]);
        if (files.length > 1) return;
        if (total || segmentsTotal) {
          folderProgress.max = total || segmentsTotal;
          folderProgress.value = total ? bytes : segmentsDone;
        } else {
          folderProgress.removeAttribute("value");
        }
      };
      report("folderPreparing");
      try {
        const name = await writeDownload(folder, file, job, report);
        if (file.task) void forgetTask(file.task);
        saved++;
        stillFailed.delete(file);
        status(state, "folderFileSaved", [name]);
      } catch (error) {
        if (controller.signal.aborted) {
          status(state, "download_cancelled");
        } else {
          failed++;
          stillFailed.add(file);
          const code = folderSaveError(error);
          if (code === "folderPermission") reselect = true;
          status(state, code, issueArgs(error), true, error?.stage || "saveStage");
        }
      } finally {
        active--;
        updateTotals();
      }
    }
  }

  try {
    folder = await folderDestination(retry);
    controller.signal.throwIfAborted();
    for (const file of files) {
      file.task = rememberTask(file, "folder");
      file.retry = Boolean(retry);
      if (!file.state) {
        const row = document.createElement("li");
        const name = document.createElement("span");
        name.className = "folder-file-name";
        name.textContent = downloadJobLabel(file);
        name.title = name.textContent;
        file.state = document.createElement("span");
        file.state.className = "folder-file-state";
        row.append(name, file.state);
        folderFiles.append(row);
      }
      status(file.state, "folderQueued");
    }
    folderFiles.hidden = false;
    cancelFolder.hidden = false;
    cancelFolder.disabled = false;
    folderProgress.hidden = false;
    const workers = Math.min(files.length, 3);
    await Promise.all(Array.from({ length: workers }, () => worker(folder)));
    controller.signal.throwIfAborted();
    if (failed) status(folderStatus, "folderPartial", [previousSaved + saved, failed], true);
    else if (retry) status(folderStatus, "folderRetryDone", [saved, previousSaved + saved]);
    else status(folderStatus, "folderDone", [saved]);
  } catch (error) {
    if (controller.signal.aborted || error.name === "AbortError") {
      if (folder) {
        for (const file of files.slice(next)) {
          if (file.state) status(file.state, "download_cancelled");
        }
      }
      status(folderStatus, "folderCancelled", [previousSaved + saved]);
    } else {
      status(folderStatus, folderSaveError(error), issueArgs(error), true, "saveStage");
    }
  } finally {
    folderFailures = stillFailed.size ? {
      files: files.filter(file => stillFailed.has(file)), folder: folder || retry.folder,
      saved: previousSaved + saved, reselect: folder ? reselect : retry.reselect,
    } : null;
    retryFolder.hidden = !folderFailures;
    retryFolder.dataset.text = folderFailures?.reselect ? "retryChooseFolder" : "retryFolder";
    retryFolder.textContent = t(retryFolder.dataset.text);
    folderJob = null;
    folderTransfer.classList.remove("active");
    folderProgress.hidden = true;
    cancelFolder.hidden = true;
    updateSelection();
  }
}

async function customArchive(files, signal, report = () => {}) {
  const entries = [], skipped = [];
  let remaining = ExportRules.ZIP_LIMIT;
  for (const file of files) {
    signal.throwIfAborted();
    let prepared;
    try {
      prepared = await prepareExport(file, signal, report);
      if (!Number.isFinite(prepared.size) || prepared.size > remaining) throw {error: "too_large", detail: 80};
      const response = await fetch(prepared.url, {signal});
      if (!response.ok) throw await responseProblem(response);
      const blob = await response.blob();
      if (blob.size !== prepared.size) throw {error: "folderInterrupted"};
      entries.push({...exportPath(file, prepared.name || responseFilename(response)), blob});
      remaining -= blob.size;
    } catch (error) {
      signal.throwIfAborted();
      const key = error?.error || "requestError";
      skipped.push({name: file.item.name, error: key, detail: error?.detail, retryAfter: error?.retryAfter,
        sourceStage: error?.sourceStage, stage: error?.stage || "packStage"});
      if (files.length === 1) throw error;
    } finally { if (prepared) await prepared.release().catch(() => {}); }
  }
  if (!entries.length) throw {error: "archive_empty", detail: skipped[0]};
  const saved = entries.length;
  if (skipped.length) entries.push({name: "PAGE-MEDIA-SKIPPED.txt", folder: "",
    blob: new Blob([skipped.map(f => f.name + " · " + messageText(f.error, issueArgs(f), f.stage)).join("\n")])});
  return {blob: await ExportRules.zip(entries, signal), saved, skipped: skipped.length};
}

element("archive").addEventListener("click", async () => {
  if (!results || !selected.size || archiveRequest) return;
  const files = snapshotExports(selectedFiles());
  const controller = new AbortController();
  archiveRequest = controller;
  resetArchive();
  status(archiveStatus, "packing");
  updateSelection();
  try {
    const custom = files.some(f => f.rules && (f.rules.template !== "{name}" || f.rules.group !== "none")
      || f.imageFormat !== "original");
    let blob, saved, skipped;
    if (custom) {
      ({blob, saved, skipped} = await customArchive(files, controller.signal, (stage, progress) => {
        if (archiveRequest !== controller) return;
        if (stage === "folderRateLimited") status(archiveStatus, "sourceRateRetrying", [progress]);
        else if (archiveStatus.dataset.message !== "packing") status(archiveStatus, "packing");
      }));
    } else {
      const subtitles = files.filter(file => file.subtitle !== undefined).map(file => [file.item.id, file.subtitle]);
      const response = await request(`/api/archive/${results.scan}`, {
        items: files.map(({item}) => item.id),
        formats: Object.fromEntries(files.map(({item, index}) => [item.id, index])),
        ...(subtitles.length ? {subtitles: Object.fromEntries(subtitles)} : {}),
      }, controller.signal);
      blob = await response.blob();
      saved = Number(response.headers.get("X-Saved-Count"));
      skipped = Number(response.headers.get("X-Skipped-Count"));
    }
    if (archiveRequest !== controller) return;
    saveArchive.href = URL.createObjectURL(blob);
    saveArchive.hidden = false;
    status(archiveStatus, "zipReady", [saved, skipped]);
  } catch (error) {
    if (archiveRequest === controller) showError(archiveStatus, error, "packStage");
  } finally {
    if (archiveRequest === controller) {
      archiveRequest = null;
      updateSelection();
    }
  }
});

updateNamePreview();
queueBrowserDownloads(rememberedTasks());
