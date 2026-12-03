import Foundation

@main
struct SmokeTests {
    static func main() async throws {
        let page = URL(string: "https://example.test/gallery/index.html")!
        let html = #"""
        <base href="/media/">
        <meta property="og:image" content="poster.jpg">
        <meta property="og:video" content="https://example.test/player/123">
        <!-- <img src="comment.jpg"> -->
        <script>const hidden = '<img src="script.jpg">';</script>
        <video poster="poster.jpg">
            <source src='movie?sig=a&amp;track=1' type="video/mp4" label="1080p">
            <source src="video.m3u8">
            <track src="captions.vtt" label="English">
        </video>
        <audio><source src="track.mp3" type="audio/mpeg"></audio>
        <img src="thumbnail.png" srcset="small.png 100w, original.png 1200w" alt="原图 &amp; 细节">
        <a href="handout.zip">下载</a>
        """#
        let assets = PageMediaCatalog.find(in: html, at: page)
        precondition(assets.map(\.kind) == [.video, .audio, .image, .image, .subtitle, .file])
        precondition(assets.first?.url.absoluteString == "https://example.test/media/movie?sig=a&track=1")
        precondition(assets.first?.title == "1080p")
        precondition(assets[2].preview && assets[2].url.lastPathComponent == "poster.jpg")
        precondition(assets[3].url.lastPathComponent == "original.png" && assets[3].title == "原图 & 细节")
        precondition(SourceLink.first(in: "分享：（https://example.test/clip.mp4）。")?.path == "/clip.mp4")
        precondition(SourceLink.resolve("javascript:alert(1)", at: page) == nil)
        precondition(SourceLink.resolve("https://user:pass@example.test/a.mp4") == nil)

        let misleading = HTTPURLResponse(url: page.appendingPathComponent("video.mp4"),
                                         statusCode: 200, httpVersion: nil,
                                         headerFields: ["Content-Type": "text/html"])!
        precondition(MediaFormat.forResponse(misleading) == nil)
        precondition(MediaFormat.forMIME("audio/webm")?.kind == .audio)
        let longName = MobileMediaClient.outputName(String(repeating: "标题🎬", count: 80) + ".mp4",
                                                    format: MediaFormat.forName("file.mp4")!)
        precondition(longName.utf8.count <= 224 && longName.hasSuffix(".mp4") && longName.hasPrefix("标题🎬"))
        print("Share links, HTML media, previews, and response checks passed")

        if let sampleURL = CommandLine.arguments.dropFirst().first {
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
            defer { try? FileManager.default.removeItem(at: directory) }
            let client = MobileMediaClient()
            let assets = try await client.scan(sampleURL)
            precondition(assets.count == 1 && assets[0].kind == .video)
            let file = try await client.download(assets[0], into: directory)
            let duplicate = try await client.download(assets[0], into: directory)
            let original = try Data(contentsOf: file)
            let second = try Data(contentsOf: duplicate)
            precondition(file != duplicate && original == second && original.count == 1_128_375)
            precondition(original[4..<8] == Data("ftyp".utf8))
            print("Downloaded \(file.lastPathComponent) completely (\(original.count) bytes); saved a second copy safely")

            let examples: [(String, MediaKind, [UInt8])] = [
                ("https://interactive-examples.mdn.mozilla.net/media/cc0-images/grapefruit-slice-332-332.jpg", .image, [0xff, 0xd8]),
                ("https://interactive-examples.mdn.mozilla.net/media/cc0-audio/t-rex-roar.mp3", .audio, []),
            ]
            for (source, kind, signature) in examples {
                let matches = try await client.scan(source)
                precondition(matches.count == 1 && matches[0].kind == kind)
                let saved = try await client.download(matches[0], into: directory)
                let bytes = try Data(contentsOf: saved)
                precondition(!bytes.isEmpty && bytes.prefix(signature.count) == Data(signature))
                print("Downloaded \(saved.lastPathComponent) completely (\(bytes.count) bytes)")
            }
        }
    }
}
