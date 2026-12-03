# Page Media Saver · 原画质媒体下载器

## v0.7 快速开始

Windows 装好 Python 3.10 或更新版本后，双击 `Start-Windows.cmd`。启动器检查组件，有缺项时会在项目的 `.venv` 里安装，然后打开工作台。保持启动窗口开启。默认端口为 8766，若该端口正由其他服务或旧版本使用，会选可用端口。再次双击会打开同目录、同版本、同配置的运行实例。

- **手机扫码**　电脑和手机连同一个 Wi-Fi，在工作台展开「手机连接与状态」，用手机相机扫二维码。有多个地址时可切换，或复制地址手动打开。站点解析和 FFmpeg 处理由电脑完成，手机可浏览并保存文件。
- **查看服务状态**　「手机连接与状态」会显示实际连接方式、代理端口连通性、解析组件、FFmpeg、YouTube JavaScript 运行时和本机字幕语言包。调整电脑的网络后可点「重新检查」更新地址。

- **边查边下**　一次粘贴最多 8 条链接。一个来源先返回，就可以预览、选画质或保存其文件。点「停止等待」后，已经出现的素材仍可下载。
- **按字幕剪辑**　在视频卡片点「截取片段」→「按字幕找片段」，选择该视频的字幕语言，或从设备导入 UTF-8 的 SRT / WebVTT。搜索一句台词，点它即可定位画面并填入起止时间。微调选段后点「导出选段字幕 · VTT」可得到独立字幕文件，起点从片段零点计算。导入的字幕在浏览器内处理，单文件上限 2 MiB、2 万条。导出 MP4 或 M4A 片段需要 FFmpeg。
- **恢复下载**　保持服务运行，刷新或重新打开同一个浏览器地址可在「下载任务」找回任务。文件准备完成后可以下载。原来选了「保存到文件夹」的任务会允许重新选目录。
- **查看平台实测**　从工作台页脚进入独立的「平台实测记录」页（`/compatibility`）。可按平台、素材类型、HTTP 错误码或结果查找记录，也可复制示例链接到工作台复测当前网络。
- **排查本机环境**　运行 `python app.py --doctor --proxy auto` 可查看依赖和实际连接方式。Windows 检测到 Fake-IP DNS 时，自动模式可复用系统保存且仍可用的本机 HTTP 代理端口。

## 素材工作台

「网页链接」用于查找素材，「本机文件」用于处理设备上的文件。直接从素材卡片选画质并下载。「下载选项」默认折叠，可用于筛选图片尺寸、转换图片格式、修改文件名和设置批量保存的子文件夹。

- **字幕**　默认列表将关联字幕收进对应的视频卡片。选画质后可选一条字幕随视频下载，播放器里可以显示或关闭。内嵌字幕需要 FFmpeg。保留源视频和音轨编码，选择站点生成的画质时仍按对应画质设置转码。也可以在「字幕」分类中单独下载字幕文件。可用语言取决于来源。
- **图片**　按最小宽度、高度筛选，可查看大图，保留原格式或在浏览器转换为 PNG、JPEG、WebP。没有尺寸记录时会尝试加载原图测量。图片转换输出单帧，JPEG 透明区域填白。单图转换限 64 MiB、4000 万像素。
- **设备处理**　选入本机文件可转换图片、播放音视频或导出片段，文件留在浏览器。浏览器视频编码按分辨率提高目标码率，支持时跟随源视频帧，导出时请保持页面在前台。网页视频在「在此设备处理」中准备好所选画质后，默认由运行下载器的电脑用 FFmpeg 编码 MP4，也可选择浏览器编码。仅音频导出为 WAV，输入上限为 64 MiB、15 分钟，选段最长 5 分钟。
- **规则命名**　例如 `{date}_{site}_{index}_{name}`。可使用名称、来源、日期、类型和批内序号。扩展名随实际输出格式自动添加。保存到文件夹或 ZIP 可按类型、来源或日期创建子目录。普通下载由浏览器选择保存位置。

把链接或一段分享文字粘进网页。一次可查找 8 条链接，从同一批结果筛选图片、视频、音频和文件。每个视频显示一张卡片，可选画质后直接下载。勾选多项后，可以逐个下载、保存到所选文件夹，或打包 ZIP。保存到文件夹需要支持目录访问的浏览器，例如电脑上的 Chrome 或 Edge，通过本机地址或 HTTPS 使用。

在「图片」里点缩略图，可直接在结果区查看大图、切换上一张或下一张，也可以下载原图。视频来源提供的封面会标为「视频封面」。从带缩略图的网页查找时，列表优先载入小图；单张图片的预览上限为 12 MiB，下载仍可获取来源提供的原图。

在「音频」里选择音轨，点击「试听」或「下载」。来源提供多条音轨时，可按实际可用的语言、格式和码率选择。来源只有音画合一的版本、且解析器能确认支持的音频编码时，会提供「无损提取」，由本机 FFmpeg 拷贝音轨。

在视频卡片点击「截取片段」，可以播放视频，分别在起点和终点点「取当前时间」，也可以手填时间，例如 `1:12.500`。点「播放选段」可以先检查这段内容。支持在线播放的直连档位会优先用于预览，通常选接近 360p 的档位。导出仍使用视频卡片指定的画质。单文件 MP4 可在来源支持字节范围和稳定文件校验信息时按需读取选段，其他来源会准备完整文件。导出文件名带起止时间，媒体备注中记录来源和时间范围。FFmpeg 以高质量 H.264 编码，保留所选画质的分辨率，遇到奇数像素边长时补齐一个像素。每段最长 5 分钟，导出文件上限 128 MiB。

保存到文件夹时，最多同时处理三个文件。哪个先写完，哪个就先出现在所选文件夹里。每个文件单独显示下载、音画合并、写入和完成状态。一项失败后，其他项会继续。「只重试失败项」沿用原画质和所选文件夹。可以在保存时浏览、改选素材或查找新链接，取消时已经保存的文件会保留。

点击视频卡片的「下载」后，页面会准备所选画质。文件就绪后，浏览器会用视频标题和扩展名保存它。同一次查找中，「下载」和「保存到文件夹」共享同一画质的准备进度，也会复用仍在临时缓存中的成品。只取消其中一项时，另一项会继续。来源中断或合并失败时，页面会显示对应文件的原因。

「下载任务」记住网页下载的画质、字幕和命名设置。在同一浏览器重新打开页面时取回任务，已经就绪的文件可手动保存。重试中断的单文件时，有效的字节范围和来源校验信息可用于续传。来源文件改变时重新读取。就绪任务空闲 2 小时后过期，也可能因磁盘空间不足提前清理。重启服务后需要重新查找。浏览器转换和临时导入本机字幕使用当前页面的会话。

选择简体中文或荷兰语时，下载器先请求 YouTube 提供的翻译字幕。若来源返回 HTTP 429，已安装语言包的下载器会读取同一视频对应的英语原字幕，在运行服务的电脑上翻译，再按原时间轴合并。播放器字幕轨会标明本机机器翻译。单独保存字幕、保存到文件夹和 ZIP 也可以复用这份译文。手机连接到这台电脑即可使用。

新电脑可在项目目录安装本机字幕翻译。两份语言包共约 136 MiB，下载后按 SHA-256 校验。模型来自 Argos Open Tech，保留包内 OPUS-MT 的作者与许可说明。

```console
python -m pip install -r requirements-captions.txt
python caption_translation.py install
```

原字幕也受限、语言包缺失或选择其他翻译语言时，来源仍可能返回 429。「下载」任务可以导入自己的 UTF-8 SRT 或 WebVTT，或选择可用的原始字幕。等待时间只在来源提供 `Retry-After` 时显示。

部分视频在同一分辨率下既提供 HLS 分片，也提供可直接读取的视频轨。画质菜单会列出匹配的直连视频轨及最终文件格式。需要另取音轨时，程序会自动用 FFmpeg 合并。

## 启动

需要 Python 3.10 或更新版本。在解压后的 `page-media-saver` 目录运行。

```powershell
# Windows
python -m pip install -r requirements.txt
python app.py --lan
```

```sh
# macOS / Linux
python3 -m pip install -r requirements.txt
python3 app.py --lan
```

上述手动命令默认监听 8765 端口。电脑打开 [http://127.0.0.1:8765](http://127.0.0.1:8765)。手机或平板连相同 Wi-Fi 后，打开启动窗口列出的局域网地址。若电脑有多个地址，选择与手机处于同一网段的地址。

同一个视频的原生档位会显示在画质菜单。部分高清档需要用 FFmpeg 合并视频和音轨，合并会保留原始轨道。若来源缺少 1080p 或 720p，且有更高档位，可选择标为「转码生成」的档位。Windows 的 Python 依赖包含 FFmpeg，应用也可以使用运行电脑 `PATH` 中的 FFmpeg。部分视频站的解析还需 Node 22 或 Deno 2.3 及以上版本。[yt-dlp 运行时说明](https://github.com/yt-dlp/yt-dlp/wiki/ejs)

## 在自己的网络复测一条链接

保持下载器窗口运行，在同一项目目录另外打开 PowerShell。例如，复测之前报错的 YouTube 链接可以用下面的命令。

```powershell
python check_download.py "https://youtu.be/iJHafIscEFM" --kind video
```

命令会在当前网络完成素材识别、选原生档位、准备文件、读取完整文件和 FFmpeg 解码，列出各阶段用时以及失败原因。也可以指定 `--kind image` 或 `--kind audio`。默认连接启动器的 8766 端口，手动启动为 8765 时加 `--base http://127.0.0.1:8765`。下载的测试文件会自动清理。仅收全字节、未完成解码时会单独提示。

## Docker

镜像包含解析依赖、Node 和 FFmpeg。以下方式把服务开放给运行电脑，适合本机访问或在其前面配置反向代理。

```sh
docker build -t page-media-saver .
docker run --rm -p 127.0.0.1:8765:8765 page-media-saver
```

要在镜像内预装两份字幕翻译语言包，构建时加 `--build-arg LOCAL_CAPTIONS=1`。

## 使用系统代理

如果浏览器依靠本机 HTTP 代理上网，关闭当前的下载器进程，再在原来的项目目录运行。

```powershell
python app.py --port 8766 --proxy auto
```

`--proxy system` 要求系统代理已开启，`--proxy direct` 强制直连。自动模式仍遇到 Fake-IP 时，可用 `--proxy http://127.0.0.1:7890` 指定代理客户端的 HTTP 或混合端口，把 7890 换成实际端口。启动信息会显示实际连接方式和 FFmpeg 路径。使用代理时，系统 DNS 解析失败或返回 Fake-IP 后，下载器会通过该代理查询公网 DNS，并校验取得的地址。

## 跨网络使用

可把同一应用运行在有固定 HTTPS 域名的服务器上。启动时在服务器环境中设置 `PAGE_MEDIA_PASSWORD`，并传入实际域名。

```sh
python3 app.py --public-origin https://media.example.com
```

将 HTTPS 反向代理指向 `127.0.0.1:8765`，保留原始 Host 请求头，登录用户名为 `media`。各端使用同一个 HTTPS 地址。使用 Docker 时可用 `-e PAGE_MEDIA_PASSWORD` 从宿主机传入密码，并在镜像名之后加 `--lan --public-origin https://media.example.com`。在反向代理上为大文件下载保留足够的读取超时。

## 媒体和画质

- 程序会尝试匹配站点提取器。Pornhub 和 XVideos 有对应提取器，本项目上轮实测的视频页和图集页在当前网络返回 HTTP 403。普通公开网页可解析图片、视频、音频和常见嵌入式播放器，也支持媒体、PDF 和 ZIP 直链。来源返回 HTTP 410 时，界面会显示该地址当前不可用。[视频站点](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) · [图集站点](https://github.com/mikf/gallery-dl/blob/master/docs/supportedsites.md)
- 图集保存提取器返回的源图。普通网页优先取明确标注的原图或最大 `srcset` 候选。视频按可提取的分辨率、帧率和码率选档，界面显示已知的分辨率。
- 画质取决于来源实际提供的文件。站点只提供压缩后版本时，保存的是当前可获取的最高档。支持直链和部分公开、无加密的 HLS 与 DASH 点播格式。
- 单文件默认上限为 8 GiB，可在启动前用环境变量 `PAGE_MEDIA_MAX_FILE_MIB` 指定 MiB 数。多轨视频需要临时空间存放原始音视频轨和合并结果。ZIP 每批最多 20 个文件，共 80 MiB。大视频可直接下载或保存到文件夹。

## English

On Windows, install Python 3.10 or later and open `Start-Windows.cmd`. The launcher checks dependencies, installs missing components in the project's `.venv`, and opens the workspace. It reuses a matching workspace or selects an available port when 8766 is occupied. Expand **Phone & service status** to scan the same-Wi-Fi QR code or check the network route, FFmpeg, and local subtitle packs. Run `python app.py --doctor --proxy auto` for command-line diagnostics.

Search results appear as each site finishes. You can download the first file while other sites are still loading. Stop waiting to keep the results already shown. The home page lists measured outcomes by platform and media type. Its sample buttons add a short video or original image to the link box for a local check. For a diagnostic with timings, run `python check_download.py URL --kind video` while the service is running. It downloads a temporary file, validates its full contents with FFmpeg, and removes the test file. In a video’s clip editor, open **Find a clip by its captions**, select a matching track or import a local UTF-8 SRT/VTT, and click a cue to set the clip range. Save the selection as a separate VTT with timestamps relative to the clip.

The workspace combines web imports and on-device processing. Filter images by minimum dimensions, convert images to PNG/JPEG/WebP, export available VTT/SRT captions, and organize folder or ZIP exports using filename templates and date, site or media-type subfolders. Local file processing uses the browser. Audio and video capture requires a supported encoder and a foreground tab.

If YouTube rate-limits a Simplified Chinese or Dutch translation, the host can translate the video's matching English captions and preserve their timings. To enable this on a new host, run `python -m pip install -r requirements-captions.txt` and `python caption_translation.py install`. The two verified Argos packages include their OPUS-MT attribution. Prepared downloads identify locally translated subtitles in the player.

Select Images and click a thumbnail to view it in the results, browse the gallery, or download the original. Available video covers appear here as well. Select Audio to preview or save a track in its source format. When only a combined video is available and its audio codec is supported, FFmpeg can extract the audio without re-encoding.

Choose **Clip** on a video card to preview, mark the start and end, and export an MP4 video or M4A audio clip at the selected quality. The editor streams a compatible source for preview and reads the needed byte ranges for suitable MP4 exports. Other sources use complete file preparation. Exports carry the source and time range in their metadata and are limited to five minutes and 128 MiB per clip.

Reopen the same browser address while the service is running to recover tasks from **Downloads**. Single-file retries can resume with a valid source validator. Prepared tasks expire after two hours of inactivity and the cache can release files under disk pressure. A service restart requires a new scan.

Install the dependencies with `python -m pip install -r requirements.txt` and run `python app.py --lan`. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) locally or the host computer's Wi-Fi address on mobile. Docker includes FFmpeg for lossless stream merging and Node for sites that need a JavaScript runtime. The HTTPS origin option supports the same browser workflow across networks.
