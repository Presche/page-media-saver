import CoreFoundation
import Foundation

enum MediaKind: String, CaseIterable {
    case video, audio, image, subtitle, file

    var title: String {
        switch self {
        case .video: return "视频"
        case .audio: return "音频"
        case .image: return "图片"
        case .subtitle: return "字幕"
        case .file: return "文件"
        }
    }

    var symbol: String {
        switch self {
        case .video: return "film"
        case .audio: return "waveform"
        case .image: return "photo"
        case .subtitle: return "captions.bubble"
        case .file: return "doc"
        }
    }
}

struct MediaFormat {
    let suffix: String
    let mime: String
    let kind: MediaKind

    private static let formats: [MediaFormat] = [
        .init(suffix: "mp4", mime: "video/mp4", kind: .video),
        .init(suffix: "mov", mime: "video/quicktime", kind: .video),
        .init(suffix: "webm", mime: "video/webm", kind: .video),
        .init(suffix: "mkv", mime: "video/x-matroska", kind: .video),
        .init(suffix: "ogv", mime: "video/ogg", kind: .video),
        .init(suffix: "mp3", mime: "audio/mpeg", kind: .audio),
        .init(suffix: "m4a", mime: "audio/mp4", kind: .audio),
        .init(suffix: "aac", mime: "audio/aac", kind: .audio),
        .init(suffix: "wav", mime: "audio/wav", kind: .audio),
        .init(suffix: "ogg", mime: "audio/ogg", kind: .audio),
        .init(suffix: "opus", mime: "audio/opus", kind: .audio),
        .init(suffix: "flac", mime: "audio/flac", kind: .audio),
        .init(suffix: "webm", mime: "audio/webm", kind: .audio),
        .init(suffix: "jpg", mime: "image/jpeg", kind: .image),
        .init(suffix: "png", mime: "image/png", kind: .image),
        .init(suffix: "gif", mime: "image/gif", kind: .image),
        .init(suffix: "webp", mime: "image/webp", kind: .image),
        .init(suffix: "avif", mime: "image/avif", kind: .image),
        .init(suffix: "heic", mime: "image/heic", kind: .image),
        .init(suffix: "svg", mime: "image/svg+xml", kind: .image),
        .init(suffix: "vtt", mime: "text/vtt", kind: .subtitle),
        .init(suffix: "srt", mime: "application/x-subrip", kind: .subtitle),
        .init(suffix: "pdf", mime: "application/pdf", kind: .file),
        .init(suffix: "zip", mime: "application/zip", kind: .file),
    ]

    static func forName(_ name: String) -> MediaFormat? {
        let suffix = (name as NSString).pathExtension.lowercased()
        let aliases = ["jpeg": "jpg", "m4v": "mp4", "oga": "ogg", "wave": "wav"]
        return formats.first { $0.suffix == (aliases[suffix] ?? suffix) }
    }

    static func forMIME(_ mime: String?) -> MediaFormat? {
        let aliases = ["audio/x-wav": "audio/wav", "audio/x-m4a": "audio/mp4",
                       "audio/x-flac": "audio/flac", "application/ogg": "audio/ogg",
                       "application/x-zip-compressed": "application/zip"]
        let type = mime?.lowercased().split(separator: ";").first?.trimmingCharacters(in: .whitespaces) ?? ""
        return formats.first { $0.mime == (aliases[type] ?? type) }
    }

    static func forResponse(_ response: HTTPURLResponse, asset: MediaAsset? = nil) -> MediaFormat? {
        if let format = forMIME(response.mimeType) { return format }
        let available = forName(response.suggestedFilename ?? "")
            ?? forName(response.url?.lastPathComponent ?? "") ?? asset?.format
        switch response.mimeType?.lowercased() {
        case nil, "application/octet-stream", "binary/octet-stream": return available
        case "text/plain" where available?.kind == .subtitle: return available
        default: return nil
        }
    }
}

struct MediaAsset: Identifiable {
    let url: URL
    let kind: MediaKind
    let format: MediaFormat?
    let title: String
    let page: URL?
    var preview = false

    var id: URL { url }
}

enum MediaError: LocalizedError {
    case linkRequired, upstreamStatus(Int), unsupportedSource, noFiles, unexpectedFile, incompleteFile

    var errorDescription: String? {
        switch self {
        case .linkRequired: return "请粘贴一个网页地址、分享链接或文件直链。"
        case .upstreamStatus(let status): return "来源网站返回 HTTP \(status)。"
        case .unsupportedSource: return "这个地址没有提供可识别的单文件素材。"
        case .noFiles: return "页面没有公开的文件直链。部分网站需要单独适配解析。"
        case .unexpectedFile: return "来源返回了页面或其他格式，未保存为所选素材。"
        case .incompleteFile: return "文件为空或传输不完整，请重试。"
        }
    }
}

enum SourceLink {
    private static let pattern = try! NSRegularExpression(pattern: #"https?://[^\s<>"'“”「」、，。；！]+"#, options: .caseInsensitive)

    static func first(in text: String) -> URL? {
        for match in pattern.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
            guard let span = Range(match.range, in: text) else { continue }
            var candidate = text[span].trimmingCharacters(in: CharacterSet(charactersIn: ".,;!）】"))
            if candidate.hasSuffix(")"), candidate.filter({ $0 == ")" }).count > candidate.filter({ $0 == "(" }).count {
                candidate.removeLast()
            }
            if let url = resolve(candidate) { return url }
        }
        return nil
    }

    static func resolve(_ text: String, at base: URL? = nil) -> URL? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let url = URL(string: trimmed, relativeTo: base)?.absoluteURL,
              var components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let scheme = components.scheme?.lowercased(), ["http", "https"].contains(scheme),
              let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil else { return nil }
        components.fragment = nil
        return components.url
    }
}

enum PageMediaCatalog {
    private static let markup = try! NSRegularExpression(pattern: #"<!--.*?(?:-->|\z)|<(script|style|template|textarea)(?=[\s>])(?:[^<>"']|"[^"]*"|'[^']*')*>.*?(?:</\1\s*>|\z)|<(/?)(base|meta|video|audio|track|source|picture|img|a)(?=[\s/>])((?:[^<>"']|"[^"]*"|'[^']*')*)>"#, options: [.caseInsensitive, .dotMatchesLineSeparators])
    private static let attribute = try! NSRegularExpression(pattern: #"([^\s/<>="']+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s<>]+))"#)
    private static let entity = try! NSRegularExpression(pattern: #"&(#x[0-9a-f]{1,6}|#[0-9]{1,7}|amp|lt|gt|quot|apos|nbsp);"#, options: .caseInsensitive)

    private struct Tag {
        let name: String
        let attributes: [String: String]
        let closing: Bool

        subscript(_ key: String) -> String? { attributes[key] }
    }

    static func find(in html: String, at page: URL) -> [MediaAsset] {
        let tags = parseTags(html)
        let base = tags.lazy.filter { $0.name == "base" }.compactMap { $0["href"].flatMap { SourceLink.resolve($0, at: page) } }.first ?? page
        var assets: [MediaAsset] = []
        var positions: [URL: Int] = [:]
        var trackKind: MediaKind?
        var picture: String?
        var inPicture = false

        func add(_ raw: String?, kind: MediaKind? = nil, mime: String? = nil, title: String? = nil, preview: Bool = false) {
            guard let raw, let url = SourceLink.resolve(raw, at: base), url != page,
                  !["mpd", "m3u8", "m3u"].contains(url.pathExtension.lowercased()) else { return }
            let format = MediaFormat.forMIME(mime) ?? MediaFormat.forName(url.lastPathComponent)
            guard let kind = kind ?? format?.kind, format == nil || format?.kind == kind else { return }
            let label = shortLabel(title) ?? shortLabel(url.lastPathComponent) ?? kind.title
            let asset = MediaAsset(url: url, kind: kind, format: format, title: label, page: page, preview: preview)
            if let index = positions[url] {
                if assets[index].preview && !preview { assets[index] = asset }
            } else {
                positions[url] = assets.count
                assets.append(asset)
            }
        }

        for tag in tags {
            if tag.closing {
                if tag.name == "video" || tag.name == "audio" { trackKind = nil }
                if tag.name == "picture" {
                    inPicture = false
                    picture = nil
                }
                continue
            }
            switch tag.name {
            case "video", "audio":
                trackKind = tag.name == "video" ? .video : .audio
                add(tag["data-src"] ?? tag["src"], kind: trackKind, title: tag["title"])
                add(tag["poster"], kind: .image, preview: true)
            case "source":
                if let trackKind {
                    add(tag["data-src"] ?? tag["src"], kind: trackKind, mime: tag["type"], title: tag["label"])
                } else if inPicture && picture == nil {
                    picture = bestSource(tag["data-srcset"] ?? tag["srcset"])
                }
            case "track":
                add(tag["src"], kind: .subtitle, title: tag["label"])
            case "picture":
                inPicture = true
                picture = nil
            case "img":
                let original = tag["data-original"] ?? tag["data-full-url"]
                let srcset = bestSource(tag["data-srcset"] ?? tag["srcset"])
                add(original ?? srcset ?? picture ?? tag["data-src"] ?? tag["src"], kind: .image, title: tag["alt"])
            case "a":
                add(tag["href"], mime: tag["type"], title: tag["download"])
            case "meta":
                let key = (tag["property"] ?? tag["name"] ?? "").lowercased()
                switch key {
                case "og:image", "og:image:url", "og:image:secure_url", "twitter:image":
                    add(tag["content"], kind: .image, preview: true)
                case "og:video", "og:video:url", "og:video:secure_url", "og:audio", "og:audio:url", "twitter:player:stream":
                    if let raw = tag["content"], let url = SourceLink.resolve(raw, at: base),
                       let format = MediaFormat.forName(url.lastPathComponent), [.video, .audio].contains(format.kind) {
                        add(raw, kind: format.kind)
                    }
                default: break
                }
            default: break
            }
        }
        return MediaKind.allCases.flatMap { kind in assets.filter { $0.kind == kind } }
    }

    private static func parseTags(_ html: String) -> [Tag] {
        markup.matches(in: html, range: NSRange(html.startIndex..., in: html)).compactMap { match in
            guard let name = Range(match.range(at: 3), in: html),
                  let attributeSpan = Range(match.range(at: 4), in: html) else { return nil }
            let raw = String(html[attributeSpan])
            var attributes: [String: String] = [:]
            for pair in attribute.matches(in: raw, range: NSRange(raw.startIndex..., in: raw)) {
                let key = String(raw[Range(pair.range(at: 1), in: raw)!]).lowercased()
                if let value = (2...4).compactMap({ Range(pair.range(at: $0), in: raw) }).first {
                    attributes[key] = decodeEntities(String(raw[value])).trimmingCharacters(in: .whitespacesAndNewlines)
                }
            }
            return Tag(name: html[name].lowercased(), attributes: attributes, closing: match.range(at: 2).length > 0)
        }
    }

    private static func decodeEntities(_ value: String) -> String {
        var result = value
        let names = ["amp": "&", "lt": "<", "gt": ">", "quot": "\"", "apos": "'", "nbsp": " "]
        for match in entity.matches(in: value, range: NSRange(value.startIndex..., in: value)).reversed() {
            let key = value[Range(match.range(at: 1), in: value)!].lowercased()
            let scalar = key.hasPrefix("#x") ? UInt32(key.dropFirst(2), radix: 16) : UInt32(key.dropFirst())
            let decoded = names[key] ?? scalar.flatMap(UnicodeScalar.init).map(String.init)
            if let decoded, let span = Range(match.range, in: result) {
                result.replaceSubrange(span, with: decoded)
            }
        }
        return result
    }

    private static func bestSource(_ srcset: String?) -> String? {
        srcset?.split(separator: ",").compactMap { candidate -> (String, Double)? in
            let parts = candidate.split(whereSeparator: \.isWhitespace)
            guard let raw = parts.first, !raw.hasPrefix("data:") else { return nil }
            let density = parts.dropFirst().first.flatMap { Double($0.dropLast()) } ?? 1
            return (String(raw), density)
        }.max { $0.1 < $1.1 }?.0
    }

    private static func shortLabel(_ value: String?) -> String? {
        let label = value?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return label.isEmpty ? nil : String(label.prefix(160))
    }
}

struct MobileMediaClient {
    var session: URLSession = .shared

    func scan(_ text: String) async throws -> [MediaAsset] {
        guard let url = SourceLink.first(in: text) else { throw MediaError.linkRequired }
        let (body, response) = try await session.bytes(for: URLRequest(url: url))
        defer { body.task.cancel() }
        let http = try checked(response)
        let page = http.url ?? url
        if let format = MediaFormat.forResponse(http) {
            return [.init(url: page, kind: format.kind, format: format,
                          title: http.suggestedFilename ?? page.lastPathComponent, page: nil)]
        }
        guard let mime = http.mimeType?.lowercased(), ["text/html", "application/xhtml+xml"].contains(mime) else {
            throw MediaError.unsupportedSource
        }
        var data = Data()
        for try await byte in body {
            data.append(byte)
            if data.count >= 2 * 1024 * 1024 { break }
        }
        let charset = http.textEncodingName.map { CFStringConvertIANACharSetNameToEncoding($0 as CFString) }
        let encoding = charset.map { String.Encoding(rawValue: CFStringConvertEncodingToNSStringEncoding($0)) }
        let html = encoding.flatMap { String(data: data, encoding: $0) } ?? String(decoding: data, as: UTF8.self)
        let matches = PageMediaCatalog.find(in: html, at: page)
        if matches.isEmpty { throw MediaError.noFiles }
        return matches
    }

    func download(_ asset: MediaAsset, into folder: URL) async throws -> URL {
        var request = URLRequest(url: asset.url)
        if let page = asset.page, let host = page.host {
            var referer = URLComponents()
            referer.scheme = page.scheme
            referer.host = host
            referer.port = page.port
            referer.path = "/"
            request.setValue(referer.string, forHTTPHeaderField: "Referer")
        }
        let (temporaryFile, response) = try await session.download(for: request)
        let files = FileManager.default
        defer { try? files.removeItem(at: temporaryFile) }
        let http = try checked(response)
        guard let format = MediaFormat.forResponse(http, asset: asset), format.kind == asset.kind else {
            throw MediaError.unexpectedFile
        }
        let size = try temporaryFile.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        let contentEncoding = http.value(forHTTPHeaderField: "Content-Encoding")?.lowercased()
        let comparableLength = contentEncoding == nil || contentEncoding == "identity"
        guard size > 0, !comparableLength || http.expectedContentLength < 0 || Int64(size) == http.expectedContentLength else {
            throw MediaError.incompleteFile
        }
        try Task.checkCancellation()
        try files.createDirectory(at: folder, withIntermediateDirectories: true)
        let filename = Self.outputName(http.suggestedFilename ?? asset.url.lastPathComponent, format: format)
        var destination = folder.appendingPathComponent(filename, isDirectory: false)
        var copy = 2
        while files.fileExists(atPath: destination.path) {
            let stem = (filename as NSString).deletingPathExtension
            destination = folder.appendingPathComponent("\(stem) (\(copy)).\(format.suffix)", isDirectory: false)
            copy += 1
        }
        try files.moveItem(at: temporaryFile, to: destination)
        return destination
    }

    static func outputName(_ name: String, format: MediaFormat) -> String {
        let unsafe = CharacterSet(charactersIn: "/\\:*?\"<>|").union(.controlCharacters)
        let stem = (name as NSString).deletingPathExtension.components(separatedBy: unsafe).joined(separator: "_")
            .trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: ".")))
        // Leave space for the extension and the suffix used when saving another copy.
        var remaining = 220
        let safe = stem.prefix { character in
            remaining -= String(character).utf8.count
            return remaining >= 0
        }
        return "\(safe.isEmpty ? format.kind.title : String(safe)).\(format.suffix)"
    }

    private func checked(_ response: URLResponse) throws -> HTTPURLResponse {
        guard let http = response as? HTTPURLResponse else { throw MediaError.unsupportedSource }
        guard http.statusCode == 200 else { throw MediaError.upstreamStatus(http.statusCode) }
        return http
    }
}
