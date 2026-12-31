(function () {
  const familyLabels = {
    text: "Текст",
    vision: "Зрение",
    image: "Генерация",
    whisper: "Речь",
  };

  function $(id) {
    return document.getElementById(id);
  }

  function fillSelect(select, rows, selected, emptyLabel) {
    if (!select) return;
    const current = selected || "";
    select.innerHTML = "";
    if (emptyLabel) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = emptyLabel;
      select.appendChild(opt);
    }
    (rows || []).forEach((row) => {
      const opt = document.createElement("option");
      opt.value = row.id;
      const extra = row.ready === false ? " — неполная" : "";
      opt.textContent = (row.label || row.id) + extra;
      opt.disabled = row.ready === false && row.id !== current;
      select.appendChild(opt);
    });
    if ([...select.options].some((opt) => opt.value === current)) {
      select.value = current;
    }
  }

  function setScale(id, valueId, value) {
    const input = $(id);
    const label = $(valueId);
    if (!input) return;
    input.value = String(value);
    if (label) label.textContent = Number(value).toFixed(2);
  }

  async function fetchCatalog() {
    const res = await fetch("/api/selection");
    const json = await res.json();
    if (!json.ok) throw new Error(json.error || "Не удалось получить список моделей");
    return json;
  }

  function renderCatalog(data, families) {
    const models = data.models || {};
    const loras = data.loras || {};
    const selection = data.selection || {};
    (families || ["text", "vision", "image", "whisper"]).forEach((family) => {
      fillSelect($("model-" + family), models[family] || [], selection[family]);
    });
    fillSelect($("lora-media"), loras.media || [], selection.lora_media, "без LoRA");
    fillSelect($("lora-text"), loras.text || [], selection.lora_text, "без LoRA");
    setScale("lora-media-scale", "lora-media-scale-val", selection.lora_media_scale ?? 0.8);
    setScale("lora-text-scale", "lora-text-scale-val", selection.lora_text_scale ?? 1);
    const mediaEmpty = $("lora-media-empty");
    const textEmpty = $("lora-text-empty");
    if (mediaEmpty) {
      mediaEmpty.textContent = (loras.media || []).length
        ? ""
        : (loras.empty && loras.empty.media) || "Положите LoRA в папку loras/media";
    }
    if (textEmpty) {
      textEmpty.textContent = (loras.text || []).length
        ? ""
        : (loras.empty && loras.empty.text) || "Положите адаптер в папку loras/text";
    }
    const status = $("model-status");
    if (status) {
      status.textContent =
        "Текст: " + (selection.text || "—") +
        " · Зрение: " + (selection.vision || "—") +
        " · Фото: " + (selection.image || "—");
    }
  }

  async function saveSelection(partial) {
    const res = await fetch("/api/selection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(partial),
    });
    const json = await res.json();
    if (!json.ok) throw new Error(json.error || "Не удалось сохранить выбор");
    return json;
  }

  function bindControls(families) {
    const status = $("model-status");
    async function refresh() {
      const data = await fetchCatalog();
      renderCatalog(data, families);
      return data;
    }
    (families || []).forEach((family) => {
      const el = $("model-" + family);
      if (!el) return;
      el.addEventListener("change", async () => {
        try {
          if (status) status.textContent = "Переключаю модель…";
          const data = await saveSelection({ [family]: el.value });
          renderCatalog(data, families);
        } catch (err) {
          if (status) status.textContent = String(err.message || err);
          refresh().catch(() => {});
        }
      });
    });
    ["lora-media", "lora-text"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", async () => {
        try {
          if (status) status.textContent = "Применяю выбор LoRA…";
          const payload = {};
          payload[id.replace("-", "_")] = el.value;
          const data = await saveSelection(payload);
          renderCatalog(data, families);
        } catch (err) {
          if (status) status.textContent = String(err.message || err);
        }
      });
    });
    [
      ["lora-media-scale", "lora-media-scale-val", "lora_media_scale"],
      ["lora-text-scale", "lora-text-scale-val", "lora_text_scale"],
    ].forEach(([id, valueId, key]) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        const label = $(valueId);
        if (label) label.textContent = Number(el.value).toFixed(2);
      });
      el.addEventListener("change", async () => {
        try {
          const payload = {};
          payload[key] = Number(el.value);
          const data = await saveSelection(payload);
          renderCatalog(data, families);
        } catch (err) {
          if (status) status.textContent = String(err.message || err);
        }
      });
    });
    const refreshBtn = $("models-refresh");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => {
        refresh().catch((err) => {
          if (status) status.textContent = String(err.message || err);
        });
      });
    }
    refresh().catch((err) => {
      if (status) status.textContent = String(err.message || err);
    });
  }

  window.LocalMediaControls = { bindControls, familyLabels };
})();
