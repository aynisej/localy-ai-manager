import Cocoa
import WebKit

extension AppDelegate: NSToolbarDelegate {
    func installShell() {
        window.subtitle = "Локальные модели на диске 1_8 T"
        window.minSize = NSSize(width: 1040, height: 720)
        window.toolbar = makeToolbar()

        let sidebar = NSView()
        sidebar.translatesAutoresizingMaskIntoConstraints = false

        let brand = NSTextField(labelWithString: "Local Media AI")
        brand.font = .systemFont(ofSize: 16, weight: .semibold)
        brand.translatesAutoresizingMaskIntoConstraints = false
        let brandHint = NSTextField(wrappingLabelWithString: "Студия, чат и модели в одном окне.")
        brandHint.font = .systemFont(ofSize: 12)
        brandHint.textColor = .secondaryLabelColor
        brandHint.translatesAutoresizingMaskIntoConstraints = false

        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 6
        stack.translatesAutoresizingMaskIntoConstraints = false
        for item in [("studio", "Студия"), ("chat", "Чат"), ("models", "Модели"), ("skills", "Навыки")] {
            let button = NSButton(title: item.1, target: self, action: #selector(sidebarClicked(_:)))
            button.identifier = NSUserInterfaceItemIdentifier(item.0)
            button.bezelStyle = .rounded
            button.font = .systemFont(ofSize: 13, weight: .medium)
            button.translatesAutoresizingMaskIntoConstraints = false
            button.widthAnchor.constraint(equalToConstant: 176).isActive = true
            sideButtons[item.0] = button
            stack.addArrangedSubview(button)
        }

        statusItem = NSTextField(wrappingLabelWithString: "Сервер запускается…")
        statusItem.font = .systemFont(ofSize: 11)
        statusItem.textColor = .secondaryLabelColor
        statusItem.translatesAutoresizingMaskIntoConstraints = false

        sidebar.addSubview(brand)
        sidebar.addSubview(brandHint)
        sidebar.addSubview(stack)
        sidebar.addSubview(statusItem)
        NSLayoutConstraint.activate([
            brand.topAnchor.constraint(equalTo: sidebar.topAnchor, constant: 18),
            brand.leadingAnchor.constraint(equalTo: sidebar.leadingAnchor, constant: 16),
            brand.trailingAnchor.constraint(equalTo: sidebar.trailingAnchor, constant: -12),
            brandHint.topAnchor.constraint(equalTo: brand.bottomAnchor, constant: 4),
            brandHint.leadingAnchor.constraint(equalTo: brand.leadingAnchor),
            brandHint.trailingAnchor.constraint(equalTo: brand.trailingAnchor),
            stack.topAnchor.constraint(equalTo: brandHint.bottomAnchor, constant: 18),
            stack.leadingAnchor.constraint(equalTo: sidebar.leadingAnchor, constant: 14),
            statusItem.leadingAnchor.constraint(equalTo: sidebar.leadingAnchor, constant: 16),
            statusItem.trailingAnchor.constraint(equalTo: sidebar.trailingAnchor, constant: -12),
            statusItem.bottomAnchor.constraint(equalTo: sidebar.bottomAnchor, constant: -16),
        ])

        contentHost = NSView()
        contentHost.translatesAutoresizingMaskIntoConstraints = false

        modelsText = makeTextView("Загружаю список моделей…")
        skillsText = makeTextView("Загружаю навыки…")
        let modelsScroll = modelsText.enclosingScrollView!
        let skillsScroll = skillsText.enclosingScrollView!
        modelsScroll.translatesAutoresizingMaskIntoConstraints = false
        skillsScroll.translatesAutoresizingMaskIntoConstraints = false
        modelsScroll.isHidden = true
        skillsScroll.isHidden = true
        contentHost.addSubview(modelsScroll)
        contentHost.addSubview(skillsScroll)
        NSLayoutConstraint.activate([
            modelsScroll.leadingAnchor.constraint(equalTo: contentHost.leadingAnchor, constant: 16),
            modelsScroll.trailingAnchor.constraint(equalTo: contentHost.trailingAnchor, constant: -16),
            modelsScroll.topAnchor.constraint(equalTo: contentHost.topAnchor, constant: 16),
            modelsScroll.bottomAnchor.constraint(equalTo: contentHost.bottomAnchor, constant: -16),
            skillsScroll.leadingAnchor.constraint(equalTo: modelsScroll.leadingAnchor),
            skillsScroll.trailingAnchor.constraint(equalTo: modelsScroll.trailingAnchor),
            skillsScroll.topAnchor.constraint(equalTo: modelsScroll.topAnchor),
            skillsScroll.bottomAnchor.constraint(equalTo: modelsScroll.bottomAnchor),
        ])

        let split = NSSplitView()
        split.isVertical = true
        split.dividerStyle = .thin
        split.translatesAutoresizingMaskIntoConstraints = false
        sidebar.widthAnchor.constraint(equalToConstant: 210).isActive = true
        split.addArrangedSubview(sidebar)
        split.addArrangedSubview(contentHost)
        split.setHoldingPriority(.defaultHigh, forSubviewAt: 0)

        let root = NSView()
        root.addSubview(split)
        NSLayoutConstraint.activate([
            split.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            split.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            split.topAnchor.constraint(equalTo: root.topAnchor),
            split.bottomAnchor.constraint(equalTo: root.bottomAnchor),
        ])
        window.contentView = root
        markSidebar("studio")
    }

    func attachWebView(_ view: WKWebView, status: NSTextField) {
        view.translatesAutoresizingMaskIntoConstraints = false
        status.translatesAutoresizingMaskIntoConstraints = false
        contentHost.addSubview(view, positioned: .below, relativeTo: nil)
        contentHost.addSubview(status)
        NSLayoutConstraint.activate([
            view.leadingAnchor.constraint(equalTo: contentHost.leadingAnchor),
            view.trailingAnchor.constraint(equalTo: contentHost.trailingAnchor),
            view.topAnchor.constraint(equalTo: contentHost.topAnchor),
            view.bottomAnchor.constraint(equalTo: contentHost.bottomAnchor),
            status.centerXAnchor.constraint(equalTo: contentHost.centerXAnchor),
            status.centerYAnchor.constraint(equalTo: contentHost.centerYAnchor),
        ])
    }

    private func makeToolbar() -> NSToolbar {
        let toolbar = NSToolbar(identifier: "LocalMediaAIToolbar")
        toolbar.delegate = self
        toolbar.displayMode = .iconAndLabel
        toolbar.allowsUserCustomization = false
        return toolbar
    }

    private func makeTextView(_ text: String) -> NSTextView {
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        let textView = NSTextView()
        textView.isEditable = false
        textView.isSelectable = true
        textView.font = .monospacedSystemFont(ofSize: 13, weight: .regular)
        textView.string = text
        textView.textContainerInset = NSSize(width: 12, height: 12)
        textView.autoresizingMask = [.width, .height]
        scroll.documentView = textView
        return textView
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, NSToolbarItem.Identifier("status"), .flexibleSpace]
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, NSToolbarItem.Identifier("status")]
    }

    func toolbar(
        _ toolbar: NSToolbar,
        itemForItemIdentifier itemIdentifier: NSToolbarItem.Identifier,
        willBeInsertedIntoToolbar flag: Bool
    ) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: itemIdentifier)
        item.label = "Статус"
        item.paletteLabel = "Статус"
        let label = NSTextField(labelWithString: "Local Media AI 1.6")
        label.font = .systemFont(ofSize: 12, weight: .medium)
        label.textColor = .secondaryLabelColor
        item.view = label
        return item
    }

    @objc func sidebarClicked(_ sender: NSButton) {
        switch sender.identifier?.rawValue {
        case "chat": openChatTab()
        case "models": showModels()
        case "skills": showSkills()
        default: showStudio()
        }
    }

    func markSidebar(_ key: String) {
        currentSection = key
        for (name, button) in sideButtons {
            button.contentTintColor = name == key ? .controlAccentColor : .labelColor
            button.font = .systemFont(ofSize: 13, weight: name == key ? .bold : .medium)
        }
    }

    func setServerStatus(_ text: String) {
        statusItem?.stringValue = text
    }

    @objc func showStudio() {
        markSidebar("studio")
        showWeb()
        webView.evaluateJavaScript("window.LocalMediaShowTab && window.LocalMediaShowTab('analyze')", completionHandler: nil)
    }

    @objc func showModels() {
        markSidebar("models")
        showPanel("models")
        refreshModels()
    }

    @objc func showSkills() {
        markSidebar("skills")
        showPanel("skills")
        refreshSkills()
    }

    func showWeb() {
        webView.isHidden = false
        modelsText.enclosingScrollView?.isHidden = true
        skillsText.enclosingScrollView?.isHidden = true
    }

    private func showPanel(_ name: String) {
        webView.isHidden = true
        statusLabel.isHidden = true
        modelsText.enclosingScrollView?.isHidden = name != "models"
        skillsText.enclosingScrollView?.isHidden = name != "skills"
    }

    @objc func refreshModels() {
        guard let modelsText else { return }
        modelsText.string = "Загружаю список моделей…"
        fetchJSON(path: "/api/selection") { [weak self] data in
            DispatchQueue.main.async {
                self?.modelsText.string = Self.formatCatalog(data)
            }
        }
    }

    @objc func refreshSkills() {
        guard let skillsText else { return }
        skillsText.string = "Загружаю навыки…"
        fetchJSON(path: "/api/skills") { [weak self] data in
            DispatchQueue.main.async {
                self?.skillsText.string = Self.formatSkills(data)
            }
        }
    }

    private func fetchJSON(path: String, done: @escaping (Any?) -> Void) {
        guard let url = URL(string: "http://127.0.0.1:7860" + path) else {
            done(nil)
            return
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 8
        URLSession.shared.dataTask(with: request) { data, _, _ in
            guard let data, let json = try? JSONSerialization.jsonObject(with: data) else {
                done(nil)
                return
            }
            done(json)
        }.resume()
    }

    private static func formatCatalog(_ raw: Any?) -> String {
        guard let dict = raw as? [String: Any], (dict["ok"] as? Bool) == true else {
            return "Не удалось получить список моделей. Сервер должен быть запущен на 127.0.0.1:7860."
        }
        let selection = dict["selection"] as? [String: Any] ?? [:]
        let models = dict["models"] as? [String: Any] ?? [:]
        let loras = dict["loras"] as? [String: Any] ?? [:]
        var lines = [
            "Выбранные модели",
            "Текст: \(selection["text"] ?? "—")",
            "Зрение: \(selection["vision"] ?? "—")",
            "Фото: \(selection["image"] ?? "—")",
            "Речь: \(selection["whisper"] ?? "—")",
            "LoRA текста: \((selection["lora_text"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "без LoRA")",
            "LoRA фото: \((selection["lora_media"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "без LoRA")",
            "",
            "Что лежит на диске",
        ]
        for family in ["text", "vision", "image", "whisper"] {
            lines.append("")
            lines.append(family.uppercased())
            let rows = models[family] as? [[String: Any]] ?? []
            if rows.isEmpty {
                lines.append("  нет")
            }
            for row in rows {
                let ready = (row["ready"] as? Bool) == true ? "готова" : "неполная"
                lines.append("  \(row["id"] ?? "?") — \(ready)")
            }
        }
        let empty = loras["empty"] as? [String: Any] ?? [:]
        lines.append("")
        lines.append("LoRA")
        lines.append(empty["media"] as? String ?? "Медиа LoRA: см. loras/media")
        lines.append(empty["text"] as? String ?? "Текстовая LoRA: см. loras/text")
        lines.append("")
        lines.append("Смена модели также есть в верхней панели студии и чата.")
        return lines.joined(separator: "\n")
    }

    private static func formatSkills(_ raw: Any?) -> String {
        guard let dict = raw as? [String: Any], (dict["ok"] as? Bool) == true else {
            return "Не удалось получить навыки."
        }
        let skills = dict["skills"] as? [[String: Any]] ?? []
        if skills.isEmpty {
            return "Пока нет навыков. Во вкладке Чат напишите: научись проводить код ревью на C++"
        }
        return skills.map { item in
            "\(item["id"] ?? "?"): \(item["name"] ?? "")\n\(item["path"] ?? "")"
        }.joined(separator: "\n\n")
    }
}
