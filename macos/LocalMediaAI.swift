import Cocoa
import WebKit

private let diskPath = "/Volumes/1_8 T"
private let rootPath = "/Volumes/LocalMediaAI/local-media-ai"
private let appURL = URL(string: "http://127.0.0.1:7860")!
private let healthURL = URL(string: "http://127.0.0.1:7860/api/health")!

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var statusLabel: NSTextField!
    private var serverProcess: Process?
    private var startedServer = false
    private var backendReady = false
    var pendingChatTab = false
    var currentSection = "studio"
    var contentHost: NSView!
    var modelsText: NSTextView!
    var skillsText: NSTextView!
    var statusItem: NSTextField!
    var sideButtons: [String: NSButton] = [:]

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        buildMenu()
        buildWindow()
        NSApp.activate(ignoringOtherApps: true)
        startBackendThenLoad()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if startedServer, let process = serverProcess, process.isRunning {
            process.terminate()
        }
    }

    private func buildMenu() {
        let mainMenu = NSMenu()

        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "О Local Media AI", action: #selector(showAbout), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Скрыть Local Media AI", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = NSMenuItem(
            title: "Скрыть остальные",
            action: #selector(NSApplication.hideOtherApplications(_:)),
            keyEquivalent: "h"
        )
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(hideOthers)
        appMenu.addItem(withTitle: "Показать все", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Завершить Local Media AI", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let fileItem = NSMenuItem()
        mainMenu.addItem(fileItem)
        let fileMenu = NSMenu(title: "Файл")
        fileMenu.addItem(withTitle: "Обновить страницу", action: #selector(reloadPage), keyEquivalent: "R")
        fileMenu.addItem(withTitle: "Открыть чат", action: #selector(openChatTab), keyEquivalent: "t")
        fileMenu.addItem(withTitle: "Модели", action: #selector(showModels), keyEquivalent: "m")
        fileMenu.addItem(withTitle: "Обновить модели", action: #selector(refreshModels), keyEquivalent: "r")
        fileMenu.addItem(withTitle: "Открыть папку результатов", action: #selector(openOutputFolder), keyEquivalent: "o")
        fileItem.submenu = fileMenu

        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "Правка")
        editMenu.addItem(withTitle: "Отменить", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Вырезать", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Копировать", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Вставить", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Выбрать все", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        let windowItem = NSMenuItem()
        mainMenu.addItem(windowItem)
        let windowMenu = NSMenu(title: "Окно")
        windowMenu.addItem(withTitle: "Студия", action: #selector(showStudio), keyEquivalent: "1")
        windowMenu.addItem(withTitle: "Чат", action: #selector(openChatTab), keyEquivalent: "2")
        windowMenu.addItem(withTitle: "Модели", action: #selector(showModels), keyEquivalent: "3")
        windowMenu.addItem(withTitle: "Навыки", action: #selector(showSkills), keyEquivalent: "4")
        windowMenu.addItem(NSMenuItem.separator())
        windowMenu.addItem(withTitle: "Свернуть", action: #selector(NSWindow.miniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Масштабировать", action: #selector(NSWindow.zoom(_:)), keyEquivalent: "")
        windowItem.submenu = windowMenu
        NSApp.windowsMenu = windowMenu

        NSApp.mainMenu = mainMenu
    }

    private func buildWindow() {
        let rect = NSRect(x: 0, y: 0, width: 1280, height: 860)
        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "Local Media AI"
        window.minSize = NSSize(width: 980, height: 700)
        window.center()
        window.setFrameAutosaveName("LocalMediaAIMainWindow")
        installShell()

        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        webView = WKWebView(frame: rect, configuration: config)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = false

        statusLabel = NSTextField(labelWithString: "Запускаю локальный сервер…")
        statusLabel.alignment = .center
        statusLabel.font = .systemFont(ofSize: 16, weight: .medium)
        statusLabel.translatesAutoresizingMaskIntoConstraints = false

        attachWebView(webView, status: statusLabel)
        window.makeKeyAndOrderFront(nil)
    }

    private func startBackendThenLoad() {
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                try self.ensureDiskAndVolume()
                if !self.isHealthy() {
                    try self.startServer()
                    self.startedServer = true
                    try self.waitUntilHealthy(timeout: 25)
                }
                DispatchQueue.main.async {
                    self.backendReady = true
                    self.statusLabel.isHidden = true
                    self.setServerStatus("Сервер: 127.0.0.1:7860")
                    self.webView.load(URLRequest(url: appURL))
                }
            } catch {
                DispatchQueue.main.async {
                    self.statusLabel.stringValue = error.localizedDescription
                    self.showError(error.localizedDescription)
                }
            }
        }
    }

    private func ensureDiskAndVolume() throws {
        let fm = FileManager.default
        if !fm.fileExists(atPath: diskPath) {
            throw AppError.message("Подключите диск 1_8 T и откройте приложение снова.")
        }
        if !fm.fileExists(atPath: rootPath) {
            let mount = Process()
            mount.executableURL = URL(fileURLWithPath: "/bin/zsh")
            mount.arguments = ["\(diskPath)/mount-local-media-ai.sh"]
            try mount.run()
            mount.waitUntilExit()
        }
        if !fm.fileExists(atPath: rootPath) {
            throw AppError.message("Не удалось открыть том LocalMediaAI на диске 1_8 T.")
        }
    }

    private func startServer() throws {
        let logDir = URL(fileURLWithPath: rootPath).appendingPathComponent("cache")
        try FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        let logURL = logDir.appendingPathComponent("app-launch.log")
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
        }
        let logHandle = try FileHandle(forWritingTo: logURL)
        logHandle.seekToEndOfFile()

        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/zsh")
        process.arguments = [
            "-lc",
            "source \"\(rootPath)/env.sh\" && cd \"\(rootPath)\" && exec python -m app.cli ui",
        ]
        process.standardOutput = logHandle
        process.standardError = logHandle
        try process.run()
        serverProcess = process
    }

    private func isHealthy() -> Bool {
        let semaphore = DispatchSemaphore(value: 0)
        var ok = false
        var request = URLRequest(url: healthURL)
        request.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: request) { _, response, _ in
            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                ok = true
            }
            semaphore.signal()
        }.resume()
        _ = semaphore.wait(timeout: .now() + 2)
        return ok
    }

    private func waitUntilHealthy(timeout: TimeInterval) throws {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if isHealthy() { return }
            Thread.sleep(forTimeInterval: 0.35)
        }
        throw AppError.message("Сервер не запустился. Смотрите cache/app-launch.log")
    }

    @objc private func reloadPage() {
        webView.reload()
    }

    @objc func openChatTab() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        showChatTab()
    }

    func showChatTab() {
        markSidebar("chat")
        showWeb()
        guard backendReady else {
            pendingChatTab = true
            return
        }
        pendingChatTab = false
        webView.evaluateJavaScript(
            "window.LocalMediaShowTab && window.LocalMediaShowTab('chat')",
            completionHandler: nil
        )
    }

    @objc private func openOutputFolder() {
        NSWorkspace.shared.open(URL(fileURLWithPath: "\(rootPath)/output"))
    }

    @objc private func showAbout() {
        let alert = NSAlert()
        alert.messageText = "Local Media AI"
        alert.informativeText = "Приложение для локальных моделей на Mac.\nСтудия, чат и список моделей в одном окне.\nФайлы лежат на диске 1_8 T."
        alert.runModal()
    }

    private func showError(_ text: String) {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Local Media AI"
        alert.informativeText = text
        alert.runModal()
    }

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        let host = webView.window ?? self.window!
        panel.beginSheetModal(for: host) { result in
            completionHandler(result == .OK ? panel.urls : nil)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if pendingChatTab {
            showChatTab()
        }
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            if url.path == "/chat" || url.query?.contains("tab=chat") == true {
                showChatTab()
            } else {
                webView.load(URLRequest(url: url))
            }
        }
        return nil
    }
}

enum AppError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self {
        case .message(let text): return text
        }
    }
}

