// apple_translate.swift
// Mac標準の翻訳エンジン（Apple Translation）を Python から使うための補助プログラム。
// 端末内で翻訳するので、無料・回数制限なし・ネット不要。
//
// やり取りのしかた（1行に1つのJSON）:
//   Python → {"id": 1, "texts": ["Hello", "Start Game"]}
//   ここ   → {"id": 1, "results": ["こんにちは", "ゲームを開始"]}
//
// ビルド: swiftc -O apple_translate.swift -o apple_translate

import AppKit
import SwiftUI
import Translation

func reply(_ obj: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: obj),
       let line = String(data: data, encoding: .utf8) {
        print(line)
        fflush(stdout)
    }
}

final class Bridge: ObservableObject {
    @Published var config: TranslationSession.Configuration?
}

// macOS 15 では、翻訳の窓口（TranslationSession）は画面部品からしか受け取れない。
// そのため、見えない1ピクセルのウィンドウを作って受け取る。
struct HelperView: View {
    @ObservedObject var bridge: Bridge

    var body: some View {
        Color.clear
            .frame(width: 1, height: 1)
            .translationTask(bridge.config) { session in
                await serve(session)
            }
    }
}

func serve(_ session: TranslationSession) async {
    reply(["ready": true])
    do {
        for try await line in FileHandle.standardInput.bytes.lines {
            guard let data = line.data(using: .utf8),
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let texts = obj["texts"] as? [String] else { continue }
            let id = obj["id"] ?? 0
            do {
                let requests = texts.enumerated().map { index, text in
                    TranslationSession.Request(sourceText: text, clientIdentifier: String(index))
                }
                let responses = try await session.translations(from: requests)
                var results = Array(repeating: "", count: texts.count)
                for response in responses {
                    if let key = response.clientIdentifier, let i = Int(key), i < results.count {
                        results[i] = response.targetText
                    }
                }
                reply(["id": id, "results": results])
            } catch {
                reply(["id": id, "error": "\(error)"])
            }
        }
    } catch {
        // 入力が閉じられた
    }
    exit(0)  // Python 側が終わったら一緒に終わる
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)  // Dockに出さない

let bridge = Bridge()
bridge.config = TranslationSession.Configuration(
    source: Locale.Language(identifier: "en"),
    target: Locale.Language(identifier: "ja")
)

let window = NSWindow(
    contentRect: NSRect(x: -3000, y: -3000, width: 1, height: 1),
    styleMask: [.borderless],
    backing: .buffered,
    defer: false
)
window.contentView = NSHostingView(rootView: HelperView(bridge: bridge))
window.orderFrontRegardless()

app.run()
