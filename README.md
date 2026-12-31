# localy AI manager

Local Media AI for Mac: a native Swift app that manages local models, LoRA adapters, media tools, and a chat agent. Models and the Python environment stay on the external disk. The `.dmg` contains only the Mac app shell.

Локальный менеджер моделей для Mac: нативное Swift-приложение для выбора моделей, LoRA, студии медиа и чат-агента. Веса и Python-среда лежат на внешнем диске. В `.dmg` только оболочка приложения.

License / Лицензия: [MIT](LICENSE)

---

## English

### What you need

- Mac with Apple Silicon, macOS 13 or newer
- About 8 GB RAM for the current 4-bit text models (7–8B is the practical ceiling)
- External disk for models and the Python environment
- Internet on first setup, to download models

This machine uses a FAT32 disk named `1_8 T`. Python must not live on FAT32, because macOS creates `._*` files that break imports. The runnable environment is an APFS sparsebundle on that same disk:

- disk: `/Volumes/1_8 T`
- image: `/Volumes/1_8 T/LocalMediaAI.sparsebundle`
- project after mount: `/Volumes/LocalMediaAI/local-media-ai`

If the volume is not mounted:

```bash
"/Volumes/1_8 T/mount-local-media-ai.sh"
```

Do not eject `1_8 T` while the app is running.

### Install from the .dmg

1. Download `LocalMediaAI-1.6.0.dmg` from the GitHub Release.
2. Open the `.dmg`.
3. Drag **Local Media AI** onto the **Applications** shortcut.
4. Keep the external disk connected. The app mounts the sparsebundle, starts the local server, and opens one window.

First launch: if macOS blocks an unsigned/ad-hoc build, right-click the app and choose Open. The first model load can take several minutes because weights are read from the external disk.

You can also start the web UI without the Mac app:

```bash
"/Volumes/1_8 T/start-local-media-ai.sh"
```

Then open [http://127.0.0.1:7860](http://127.0.0.1:7860). Chat is the same window: [http://127.0.0.1:7860/?tab=chat](http://127.0.0.1:7860/?tab=chat).

### Where models live

Weights are **not** inside the `.dmg` or this repository. After download they stay in:

`/Volumes/LocalMediaAI/local-media-ai/cache/huggingface/hub`

Default stack on this Mac:

- text: `mlx-community/Josiefied-Qwen3-8B-abliterated-v1-4bit`
- text fallbacks: 3B and 1.5B Josiefied Qwen 4-bit
- vision: `mlx-community/Qwen2.5-VL-3B-Instruct-abliterated-4bit`
- image: `stable-diffusion-v1-5/stable-diffusion-v1-5`
- speech: `mlx-community/whisper-base-mlx`

On 8 GB RAM the app unloads one heavy model before loading another. Do not keep vision, 8B text, and Stable Diffusion in memory together.

### Pick a model and LoRA

In the studio window, use the model lists at the top: text, vision, image generator, Whisper. Only snapshots already on disk can be selected. Incomplete downloads stay visible but disabled. The choice is stored in `cache/settings.json`.

LoRA folders:

- image generator: `loras/media/` — `.safetensors`
- text model: `loras/text/` — mlx-lm adapter folder with `adapter_config.json` and `adapters.safetensors`

After copying files, click **Обновить список**. Empty folders show a hint and a “no LoRA” option.

### Chat tab

Chat is a tab in the same window, next to Analyze / Generate / and the other studio tabs. In the native app the left sidebar is **Студия**, **Чат**, **Модели**, **Навыки**. The Window menu switches the same sections. Chat does not open a second macOS window.

In Chat you can attach files and ask the agent to describe media, write and run code, search the web, inspect project files, read a Netscape `cookies.txt` or JSON cookie file you attached, inspect page/element HTML, or learn a skill from documentation.

Cookie files: attach the file or give a path under the project / `agent_workspace` / uploads. Values from those files are shown in full. The app does not scan Safari, Chrome, or Firefox cookie databases and does not read Keychain.

### Build the Mac app and .dmg

```bash
zsh "/Volumes/LocalMediaAI/local-media-ai/macos/build-app.sh"
zsh "/Volumes/LocalMediaAI/local-media-ai/macos/build-dmg.sh"
```

The image is written to `/Volumes/LocalMediaAI/dist/LocalMediaAI-1.6.0.dmg`.

---

## Русский

### Что нужно

- Mac на Apple Silicon, macOS 13 или новее
- около 8 ГБ памяти для текущих 4-bit текстовых моделей (практический потолок 7–8B)
- внешний диск для моделей и Python-среды
- интернет при первой установке, чтобы скачать модели

На этой машине диск называется `1_8 T` и отформатирован в FAT32. Python нельзя держать на FAT32: macOS создаёт файлы `._*` и ломает импорт. Рабочая среда лежит в APFS-образе на том же диске:

- диск: `/Volumes/1_8 T`
- образ: `/Volumes/1_8 T/LocalMediaAI.sparsebundle`
- проект после монтирования: `/Volumes/LocalMediaAI/local-media-ai`

Если том не открыт:

```bash
"/Volumes/1_8 T/mount-local-media-ai.sh"
```

Не извлекайте диск `1_8 T`, пока программа работает.

### Установка из .dmg

1. Скачайте `LocalMediaAI-1.6.0.dmg` со страницы GitHub Release.
2. Откройте `.dmg`.
3. Перетащите **Local Media AI** на ярлык **Applications**.
4. Оставьте внешний диск подключённым. Приложение само монтирует образ, запускает локальный сервер и открывает одно окно.

Первый запуск: если macOS блокирует ad-hoc сборку, откройте приложение через правый клик → Открыть. Первая загрузка модели может занять несколько минут: веса читаются с внешнего диска.

Веб-интерфейс без Mac-приложения:

```bash
"/Volumes/1_8 T/start-local-media-ai.sh"
```

Затем откройте [http://127.0.0.1:7860](http://127.0.0.1:7860). Чат в том же окне: [http://127.0.0.1:7860/?tab=chat](http://127.0.0.1:7860/?tab=chat).

### Где лежат модели

Веса **не** входят в `.dmg` и в этот репозиторий. После скачивания они хранятся здесь:

`/Volumes/LocalMediaAI/local-media-ai/cache/huggingface/hub`

Стек по умолчанию:

- текст: `mlx-community/Josiefied-Qwen3-8B-abliterated-v1-4bit`
- запасной текст: Josiefied Qwen 3B и 1.5B 4-bit
- зрение: `mlx-community/Qwen2.5-VL-3B-Instruct-abliterated-4bit`
- генерация фото: `stable-diffusion-v1-5/stable-diffusion-v1-5`
- речь: `mlx-community/whisper-base-mlx`

На 8 ГБ программа выгружает одну тяжёлую модель перед загрузкой другой. Не держите одновременно зрение, текст 8B и Stable Diffusion.

### Как выбрать модель и LoRA

Вверху окна студии списки моделей: текст, зрение, генератор фото, Whisper. Выбрать можно только уже скачанный снимок. Неполная загрузка видна, но недоступна. Выбор пишется в `cache/settings.json`.

Папки LoRA:

- генератор фото: `loras/media/` — файл `.safetensors`
- текстовая модель: `loras/text/` — папка адаптера mlx-lm с `adapter_config.json` и `adapters.safetensors`

После копирования нажмите **Обновить список**. Если папка пустая, интерфейс подскажет путь и пункт «без LoRA».

### Вкладка Чат

Чат — вкладка того же окна, рядом с Анализом, Генерацией и остальными разделами студии. В нативном приложении слева панель **Студия**, **Чат**, **Модели**, **Навыки**. Меню «Окно» переключает те же разделы. Отдельного окна macOS для чата нет.

Во вкладке Чат можно приложить файлы и попросить агента описать медиа, написать и запустить код, поискать в интернете, разобрать файлы проекта, прочитать Netscape `cookies.txt` или JSON cookie, который вы сами дали, посмотреть HTML страницы или элемента, либо выучить навык по документации.

Файлы cookie: приложите файл или укажите путь внутри проекта / `agent_workspace` / загрузок. Значения из таких файлов показываются целиком. Программа не сканирует базы cookie Safari, Chrome и Firefox и не читает Keychain.

### Сборка приложения и .dmg

```bash
zsh "/Volumes/LocalMediaAI/local-media-ai/macos/build-app.sh"
zsh "/Volumes/LocalMediaAI/local-media-ai/macos/build-dmg.sh"
```

Образ появится в `/Volumes/LocalMediaAI/dist/LocalMediaAI-1.6.0.dmg`.

---

## Command line / Командная строка

```bash
"/Volumes/1_8 T/media-ai" info
"/Volumes/1_8 T/media-ai" describe "/path/to/photo.jpg"
"/Volumes/1_8 T/media-ai" chat "Help me write a short video idea"
```

Results go to `/Volumes/LocalMediaAI/local-media-ai/output`. Agent files go to `agent_workspace/`.
