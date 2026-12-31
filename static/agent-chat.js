(function () {
  const log = document.getElementById("agent-log");
  const filesBox = document.getElementById("agent-files");
  const message = document.getElementById("agent-message");
  const picker = document.getElementById("agent-picker");
  const panel = document.getElementById("chat");
  if (!log || !filesBox || !message || !picker || !panel) return;

  let attached = [];
  let history = [];

  function attachMedia(div, media) {
    (media || []).forEach((item) => {
      if (!item || !item.url) return;
      if (/\.(png|jpe?g|webp|gif)$/i.test(item.path || item.url)) {
        const img = document.createElement("img");
        img.src = item.url;
        div.appendChild(img);
      } else if (/\.(mp4|webm|mov)$/i.test(item.path || item.url)) {
        const video = document.createElement("video");
        video.src = item.url;
        video.controls = true;
        div.appendChild(video);
      } else {
        const link = document.createElement("a");
        link.href = item.url;
        link.download = item.name || "";
        link.target = "_blank";
        link.rel = "noopener";
        link.textContent = "Скачать " + (item.name || item.url);
        div.appendChild(link);
      }
    });
  }

  function addMsg(role, text, media) {
    const div = document.createElement("div");
    div.className = "msg " + role;
    div.textContent = text || "";
    attachMedia(div, media);
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  function stepTitle(step) {
    const call = step.call || {};
    const result = step.result || {};
    const tool = call.tool || "tool";
    if (tool === "web_search") return "Поиск: " + (call.query || call.arg || "");
    if (tool === "web_fetch") return "Страница: " + (call.url || call.arg || result.url || "");
    if (tool === "code_write") return "Записан файл: " + (result.path || call.path || "");
    if (tool === "code_run") return "Запуск кода" + (call.path ? ": " + call.path : "");
    if (tool === "file_list") return "Список файлов: " + (call.path || call.arg || "");
    if (tool === "file_read") return "Чтение файла: " + (call.path || call.arg || "");
    if (tool === "inspect_url") return "Страница: " + (call.url || call.arg || result.url || "");
    if (tool === "inspect_element") return "Элемент: " + (call.selector || call.query || call.arg || "");
    if (tool === "explain_cookies") return "Cookie ответа: " + (call.url || call.arg || "");
    if (tool === "read_cookies") return "Файл cookie: " + (call.path || result.path || call.arg || "");
    if (tool === "skill_search") return "Поиск документации: " + (call.query || call.arg || "");
    if (tool === "skill_fetch") return "Чтение документации: " + (call.url || call.arg || result.url || "");
    if (tool === "skill_save") return "Сохранение навыка: " + (result.path || call.path || "");
    if (tool === "skill_load") return "Загрузка навыка: " + (call.arg || "");
    if (tool === "skill_list") return "Список навыков";
    if (tool === "skill_show") return "Просмотр навыка: " + (call.arg || "");
    if (tool === "skill_forget") return "Удаление навыка: " + (call.arg || "");
    if (step.label) return step.label;
    return "Шаг: " + tool;
  }

  function addStep(step) {
    const result = step.result || {};
    const detail = String(result.text || "").trim();
    const short = detail.length > 700 ? detail.slice(0, 700) + "…" : detail;
    const media = [];
    if (result.url) media.push({ url: result.url, path: result.path, name: (result.file && result.file.name) || "" });
    else if (result.file && result.file.url) media.push(result.file);
    addMsg("tool", stepTitle(step) + (short ? "\n" + short : ""), media);
  }

  function renderFiles() {
    filesBox.innerHTML = attached.map((f, i) => `<span class="chip">${i}: ${f.name}</span>`).join("");
  }

  function addFiles(list) {
    attached = attached.concat(Array.from(list || []));
    renderFiles();
  }

  document.getElementById("agent-attach").addEventListener("click", () => picker.click());
  picker.addEventListener("change", () => addFiles(picker.files));
  document.getElementById("agent-clear").addEventListener("click", () => {
    attached = [];
    history = [];
    log.innerHTML = "";
    renderFiles();
  });

  panel.addEventListener("dragover", (e) => {
    e.preventDefault();
    panel.classList.add("drag");
  });
  panel.addEventListener("dragleave", () => panel.classList.remove("drag"));
  panel.addEventListener("drop", (e) => {
    e.preventDefault();
    panel.classList.remove("drag");
    addFiles(e.dataTransfer.files);
  });

  async function send() {
    const text = message.value.trim();
    if (!text && !attached.length) return;
    addMsg("user", text || "Смотри файлы", []);
    history.push({ role: "user", content: text || "Смотри файлы" });
    message.value = "";
    const learnLike = /научись|обучись|получи навык|learn to|study how|список навыков|покажи навык|забудь навык/i.test(text);
    addMsg("tool", learnLike ? "Агент учится: ищет документацию, читает источники и сохраняет навык…" : "Агент работает локально, подождите…", []);
    const pending = log.lastChild;
    const data = new FormData();
    data.set("message", text);
    data.set("history", JSON.stringify(history.slice(0, -1)));
    attached.forEach((file) => data.append("files", file));
    attached = [];
    renderFiles();
    try {
      const res = await fetch("/api/agent", { method: "POST", body: data });
      const json = await res.json();
      pending.remove();
      if (!json.ok) throw new Error(json.error || "Ошибка агента");
      (json.result.steps || []).forEach((step) => addStep(step));
      addMsg("bot", json.result.text || "", json.result.files || []);
      history.push({ role: "assistant", content: json.result.text || "" });
    } catch (err) {
      pending.remove();
      addMsg("bot", String(err.message || err), []);
    }
  }

  document.getElementById("agent-send").addEventListener("click", send);
  message.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  });
})();
