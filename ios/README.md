# 网页素材下载器 · iPhone 预览版

App 在 iPhone 上读取公开网页和媒体直链，下载原文件到「文件 → 在我的 iPhone → 网页素材下载器 → Downloads」。支持通过网页的图片、音视频、字幕标签和文件链接发现素材。下载用 iOS 的文件传输接口，电脑关机后手机仍可使用。

预览版支持公开网页暴露的单文件素材。YouTube 等站点的专用解析、HLS/DASH 合并和后台下载仍待适配。下载时保持 App 在前台。

## 在 iPhone 上试用

预览版面向 iOS 16 及以上。从 [iPhone 构建记录](https://github.com/Presche/page-media-saver/actions?query=branch%3Aios-preview) 打开成功的构建，下载 `PageMediaSaver-iPhone`，在「文件」中解压取得 `PageMediaSaver-iPhone.ipa`。

使用 Windows 时，可以按 [AltStore Classic 官方指南](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows) 安装 AltServer，再把 AltStore 安装到 iPhone。在 iPhone 的 AltStore 中进入 **My Apps**，点击 **＋** 并选择刚下载的 IPA。AltStore 会用你的 Apple 账号进行个人签名，免费签名需要定期刷新。

使用 Mac 时，在 Xcode 打开 `PageMediaSaver.xcodeproj`，在 **Signing & Capabilities** 选你的团队，再选择已连接的 iPhone 运行。按手机提示开启 [开发者模式](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)。

打开 App，粘贴 [MDN 的视频样例](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4)，点击「查找素材」和「下载」。重复下载会用不同文件名保存。

## English

This preview runs on iOS 16+ and downloads original files from direct links and public page markup. It saves to **Files → On My iPhone → 网页素材下载器 → Downloads**. Keep the app in the foreground during the transfer. Platform-specific extraction and audio/video stream merging are pending.

Download the `PageMediaSaver-iPhone` artifact from a successful [iPhone build](https://github.com/Presche/page-media-saver/actions?query=branch%3Aios-preview), unzip it, and sign the IPA with AltStore Classic. Alternatively, open `PageMediaSaver.xcodeproj` in Xcode and run it with your own signing team.
