import SwiftUI

@main
@MainActor
struct PageMediaSaver: App {
    var body: some Scene {
        WindowGroup {
            WorkspaceView()
                .tint(.indigo)
        }
    }
}

@MainActor
private final class MediaWorkspace: ObservableObject {
    @Published var input = ""
    @Published private(set) var results: [MediaAsset] = []
    @Published private(set) var saved: [URL] = []
    @Published private(set) var working: String?
    @Published private(set) var message: String?
    @Published private(set) var failure = false

    private let downloader = MobileMediaClient()
    private var task: Task<Void, Never>?
    private let folder = URL.documentsDirectory.appendingPathComponent("Downloads", isDirectory: true)

    func scan() {
        let text = input
        perform("正在查找素材") {
            self.results = []
            self.results = try await self.downloader.scan(text)
        }
    }

    func download(_ asset: MediaAsset) {
        perform("正在下载 \(asset.title)") {
            let file = try await self.downloader.download(asset, into: self.folder)
            self.refreshFiles()
            self.message = "已保存 \(file.lastPathComponent)"
        }
    }

    func cancel() { task?.cancel() }

    func refreshFiles() {
        let files = (try? FileManager.default.contentsOfDirectory(at: folder,
            includingPropertiesForKeys: [.isRegularFileKey, .contentModificationDateKey],
            options: .skipsHiddenFiles)) ?? []
        saved = files.compactMap { url -> (URL, Date)? in
            guard let properties = try? url.resourceValues(forKeys: [.isRegularFileKey, .contentModificationDateKey]),
                  properties.isRegularFile == true else { return nil }
            return (url, properties.contentModificationDate ?? .distantPast)
        }.sorted { $0.1 > $1.1 }.map { $0.0 }
    }

    private func perform(_ title: String, operation: @escaping () async throws -> Void) {
        guard task == nil else { return }
        working = title
        failure = false
        message = nil
        task = Task {
            defer {
                working = nil
                task = nil
            }
            do {
                try await operation()
            } catch {
                failure = !Task.isCancelled
                message = failure ? error.localizedDescription : "操作已取消。"
            }
        }
    }
}

@MainActor
private struct WorkspaceView: View {
    @StateObject private var workspace = MediaWorkspace()
    @FocusState private var editingLink: Bool
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        NavigationStack {
            List {
                Section("素材链接") {
                    TextField("粘贴网页链接、分享文字或文件直链", text: $workspace.input, axis: .vertical)
                        .lineLimit(2...4)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .focused($editingLink)
                    HStack {
                        Button {
                            editingLink = false
                            workspace.scan()
                        } label: {
                            Label("查找素材", systemImage: "magnifyingglass")
                        }
                        .buttonStyle(.borderedProminent)
                        .disabled(workspace.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                                  || workspace.working != nil)
                        Spacer()
                        PasteButton(payloadType: String.self) { items in
                            workspace.input = items.joined(separator: "\n")
                        }
                        .labelStyle(.iconOnly)
                        .accessibilityLabel("粘贴链接")
                    }
                }

                if let working = workspace.working {
                    Section {
                        HStack {
                            ProgressView()
                            Text(working).lineLimit(2)
                            Spacer()
                            Button("取消", role: .cancel, action: workspace.cancel)
                                .buttonStyle(.borderless)
                        }
                    }
                } else if let message = workspace.message {
                    Section {
                        Label(message, systemImage: workspace.failure ? "exclamationmark.circle" : "checkmark.circle")
                            .foregroundStyle(workspace.failure ? Color.red : Color.secondary)
                    }
                }

                if !workspace.results.isEmpty {
                    Section("找到 \(workspace.results.count) 个素材") {
                        ForEach(workspace.results) { asset in
                            HStack {
                                Label {
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(asset.title).lineLimit(2)
                                        Text(detail(for: asset)).font(.caption).foregroundStyle(.secondary)
                                    }
                                } icon: {
                                    Image(systemName: asset.kind.symbol).foregroundStyle(Color.indigo)
                                }
                                Spacer()
                                Button("下载") { workspace.download(asset) }
                                    .buttonStyle(.bordered)
                                    .disabled(workspace.working != nil)
                                    .accessibilityLabel("下载 \(asset.title)")
                            }
                        }
                    }
                }

                if !workspace.saved.isEmpty {
                    Section {
                        ForEach(workspace.saved, id: \.self) { file in
                            ShareLink(item: file) {
                                Label(file.lastPathComponent, systemImage: "square.and.arrow.up")
                                    .lineLimit(2)
                            }
                        }
                    } header: {
                        Text("已保存")
                    } footer: {
                        Text("文件 → 在我的 iPhone → 网页素材下载器 → Downloads")
                    }
                }
            }
            .navigationTitle("网页素材下载器")
            .scrollDismissesKeyboard(.interactively)
            .onAppear(perform: workspace.refreshFiles)
            .onChange(of: scenePhase) { phase in
                if phase == .active { workspace.refreshFiles() }
            }
        }
    }

    private func detail(for asset: MediaAsset) -> String {
        [asset.preview ? "预览图片" : asset.kind.title,
         asset.format?.suffix.uppercased(), asset.url.host].compactMap { $0 }.joined(separator: " · ")
    }
}
