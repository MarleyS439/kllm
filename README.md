<div align="center">
  <img src="data/io.github.marleys439.kllm.svg" width="96" height="96" alt="KLLM icon" />
  <h1>KLLM</h1>
  <p><strong>Chat with AI models that run on your own computer, right from KDE Plasma</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Desktop-KDE%20Plasma%206-1D99F3.svg" alt="KDE Plasma 6" />
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/Qt-PySide6-41CD52.svg" alt="PySide6" />
    <img src="https://img.shields.io/badge/Engines-Ollama%20%7C%20Llamafile-555555.svg" alt="Ollama and Llamafile" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-Proprietary%2C%20free%20to%20use-lightgrey.svg" alt="License: proprietary, free to use" /></a>
  </p>
  <p>
    <a href="https://marleys439.github.io/kllm/"><strong>Website</strong></a> ·
    <a href="#install"><strong>Install</strong></a> ·
    <a href="README.pt-BR.md">Português (Brasil)</a> ·
    <a href="https://marleys439.github.io/">More apps</a>
  </p>
</div>

---

**KLLM** is a native **KDE Plasma** chat client (**Python / PySide6 / Breeze**) for local AI models served by **[Ollama](https://ollama.com)** or by a **[llamafile](https://github.com/Mozilla-Ocho/llamafile)**, and, if you want, online models from Gemini, Cloudflare Workers AI or any OpenAI-compatible API. Answers stream in as they are written, code comes highlighted and ready to copy, and your chats are saved only on your computer.

The interface follows the system language: **English** or **Brazilian Portuguese**.

## Screenshots

<p align="center">
  <img src="docs/screenshots/chat.png" width="49%" alt="A chat with a local model, with a highlighted code block" />
  <img src="docs/screenshots/chat-dark.png" width="49%" alt="The same chat in Breeze Dark" />
  <img src="docs/screenshots/parameters.png" width="49%" alt="Model parameters, connections and system prompt" />
  <img src="docs/screenshots/parameters-dark.png" width="49%" alt="Model parameters in Breeze Dark" />
</p>

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/MarleyS439/kllm/main/install.sh | bash
```

The installer works for the current user only and never runs `sudo`. It shows what it is going to do and asks before doing it. It copies the app to `~/.local/lib/kllm`, creates the `kllm` command in `~/.local/bin`, and adds the menu entry, the icon, the AppStream metadata and the compiled translations under `~/.local/share`. Running it again updates KLLM in place.

If Python 3.10+, PySide6, requests or Pygments are missing, it prints the exact command for your distribution (Arch and derivatives, Debian/Ubuntu, Fedora, openSUSE) and stops. For example, on Arch:

```bash
sudo pacman -S --needed pyside6 python-requests python-pygments
```

Options (after `| bash -s --`, or with `./install.sh` from a checkout):

| Option | What it does |
| --- | --- |
| `--dry-run` | Shows what would be done and changes nothing |
| `--yes` | Does not ask for confirmation |
| `--uninstall` | Removes KLLM; your chats and settings are kept |
| `--venv` | Puts missing Python packages in a private virtual environment instead of asking for system packages (PySide6 from PyPI may not use the Breeze style) |
| `--prefix DIR` | Installs under `DIR` instead of `~/.local` |

**You also need a model server.** KLLM talks to [Ollama](https://ollama.com/download) (on Arch: `sudo pacman -S ollama && sudo systemctl enable --now ollama`, then for example `ollama pull qwen2.5:3b-instruct`) or to a [llamafile](https://github.com/Mozilla-Ocho/llamafile).

## Features

1. **Engines**
   * *Ollama:* lists the installed models with their size, parameter count and whether they reason or see images, and streams answers from the Ollama API (default `http://localhost:11434`, configurable).
   * *Llamafile:* finds `*.llamafile` files in your home folder, your Downloads folder (also when it has a localized name), `~/Applications`, `~/.llamafile`, `~/llamafile` and `~/models` (one folder deep), or any file you add with **Add Llamafile**. **Start** runs the server on the port you choose and KLLM waits until the model is loaded. A llamafile that is already running on that port is detected as well. On systems where Wine claims Windows-style executables, KLLM starts the llamafile through the APE loader or `/bin/sh` instead. Pick another llamafile and **Switch** (or **Models → Switch Llamafile**) stops the running one and starts the new one; newer llamafiles (0.10 and later) are supported too.
   * *Online services:* **Models → Online Services** (or **Add Online Service** in the engine list) sets up **Gemini**, **Cloudflare Workers AI** or an **OpenAI-compatible** API (OpenAI, OpenRouter, Groq, a local LM Studio...). Paste a key, or use the one the [Kepler](https://github.com/MarleyS439/kepler) assistant already saved: keys are stored in **KWallet**, never in a file, and each one is tested before it is kept. The service then appears as an engine with its chat models and its **image models**: Gemini image models (they can also edit the picture you attach or the last one they made) and Imagen, Cloudflare FLUX and Stable Diffusion, and OpenAI images. Images show up in the answer and are saved in `~/Pictures/KLLM`; a click opens them.
   * A status indicator next to the model list always shows whether the model is offline, loading, loaded in memory or answering.
2. **Chat**
   * Answers stream in as they are written; **Stop** interrupts them and **Regenerate** asks again for the last answer. While you wait, the answer shows what the model is doing: loading into memory, reading the prompt, thinking or writing.
   * Reasoning models (such as qwen3 or Qwen3.5): their reasoning appears live in a section you can collapse, and the **Reasoning** button turns it on or off for each model.
   * Markdown with headings, lists, quotes and code blocks highlighted by Pygments, in colors that match Breeze Light or Breeze Dark. When the model leaves out the language, KLLM detects it (Python, SQL, JSON, Bash, Java, JavaScript, C/C++, HTML and more).
   * **Formulas:** LaTeX in answers (`\( \frac{a}{b} \)`, `\[ \int_0^1 x^2\,dx \]`, `$$ ... $$`) is drawn as real math when matplotlib is installed (optional: `python-matplotlib` on Arch, `python3-matplotlib` on Debian/Ubuntu and Fedora), sharp on HiDPI screens and in the theme's text color. Without it, or for LaTeX it does not know, formulas become readable text: a/(b − 3), √90, x², ∫₀¹. Prices like "$10 and $20" and inline code stay as written.
   * **Interactive charts:** a code block tagged `plot` becomes a chart in the chat. `y = x^2 - 2x` draws functions of x (several lines, `derivative`, `integral: 0..2` shades the area and gives its value), `z = sin(x)*cos(y)` draws a 3D surface you turn with the mouse, `bars: Jan=120, Feb=80` draws bars and `points: (1, 2), (2, 3.5)` draws points. 3D shapes: `sphere: r=2`, `cube: size=2`, `box: w=2, d=1, h=3`, `cylinder: r=1, h=3`, `cone: r=1, h=2`, `torus: R=2, r=0.5` and `helix: r=1, turns=3, h=4`, with an optional `center=(x, y, z)` (shapes without one are lined up side by side). Curves: `x = cos(t)`, `y = sin(t)` with `t: 0..2pi` (add `z = t/5` for a curve in space), `circle: r=2` and `ellipse: a=3, b=2`, drawn with equal axes so circles stay round. Parametric surfaces: `x = cos(u)*sin(v)`, `y = sin(u)*sin(v)`, `z = cos(v)` with `u:` and `v:` ranges. 3D points: `points3d: (1, 2, 3)`. Solids: `pyramid: n=4, r=1, h=2` and `prism: n=6` (a base of n sides), `tetrahedron`, `octahedron`, `icosahedron` and `dodecahedron`; and any other object from points: `polyhedron: (0,0,0) (2,0,0) (0,2,0) (0,0,2)` is the solid around them, `mesh: <points> | 0 1 2, 0 2 3` sets the faces by vertex number, `polygon:` draws a closed outline and `line:` a path. Several shapes can share a line (`sphere: r=2, cone: r=1, h=2`). Shapes, curves and points keep their proportions; surfaces z = f(x, y) are colored by height. Point at a chart for exact values; drag to pan (or turn); click it and use the wheel (or Ctrl + wheel at any time) to zoom; double-click restores the view; the save button exports a PNG, and the maximize button opens the chart in its own maximized window to interact with room (Esc closes it). **View → Formulas and Plots in Answers** (on by default) tells the model it can write formulas and these blocks. Charts are only math: KLLM never runs code from the model, and the functions are checked so that only numbers, x, y, arithmetic and math functions get through.
   * **Code** copies the code block of an answer (or lets you pick one when there are several); another button copies the whole message.
   * Speed of each answer in tokens per second.
   * **Attach Files** (or drop files on the message box) sends text and code, PDF (needs `pdftotext`), Word, OpenDocument and PowerPoint documents as text, and images to vision models.
3. **Per-chat settings:** temperature, maximum tokens and system prompt, with ready-made profiles (General Assistant, Code Engineer, Reviewer / Debug, Linux / KDE Expert) or your own text.
4. **Chats sidebar:** filter by title, rename, delete and export any chat to Markdown. New chats are named after their first message.

### Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Enter` / `Shift+Enter` | Send / new line |
| `Ctrl+N` | New chat |
| `Ctrl+Shift+E` | Export the chat to Markdown |
| `Ctrl+B` | Show or hide the chats sidebar |
| `Ctrl+P` | Model parameters and connections |
| `F5` | Refresh the Ollama models and llamafiles |
| `Ctrl+Q` | Quit |

## Usage

Open **KLLM** from the application menu (or run `kllm`). Choose **Ollama**, **Llamafile** or an online service as the engine, pick a model and type your message. With an image model, the message describes the picture to create. For a llamafile, click **Start** first and wait until the status light next to the model turns green.

The gear button (`Ctrl+P`) opens the model parameters: Ollama address, llamafile port, temperature, maximum tokens and system prompt.

## Privacy

* KLLM has no telemetry and no account. It only talks to the Ollama address set in the parameters (by default on this computer), to the llamafile server on `127.0.0.1` and, only when you choose one as the engine, to the online service you set up: then your messages and attachments go to that service.
* Chats are saved in `~/.local/share/kllm/conversations.json` and settings in `~/.config/kllm/settings.json` (or under `$XDG_DATA_HOME` and `$XDG_CONFIG_HOME` when set). Both files can only be read by your user. Settings from versions before 1.0.0, kept in `~/.local/share/kllm/settings.json`, are moved to `~/.config/kllm` automatically.
* Uninstalling keeps these files. To delete them: `rm -r ~/.local/share/kllm ~/.config/kllm`.

## Build, run and test

KLLM is plain Python; there is nothing to compile.

```bash
python3 main.py                  # run from a checkout (or: python3 -m kllm)
python3 -m unittest              # tests: storage, providers, translations, metadata
./install.sh --dry-run           # see what the installer would do
```

Translations live in `po/`. English is the source language; `po/pt_BR.po` holds Brazilian Portuguese. `tools/i18n.py` is a small pure-Python helper, so no gettext tools are needed:

```bash
python3 tools/i18n.py update     # refresh po/kllm.pot and add new strings to po/*.po
python3 tools/i18n.py check      # fail if a string has no translation
python3 tools/i18n.py compile    # build kllm/locale/*/LC_MESSAGES/kllm.mo
```

From a checkout, KLLM reads the `.po` file directly when no compiled catalog exists. To try another language: `LANG=pt_BR.UTF-8 python3 main.py`.

The screenshots in `docs/screenshots/` are made with `tools/screenshots.sh`, which opens the real window offscreen with a throwaway home folder, in Breeze Light and Breeze Dark; the sample answers come from the local Ollama.

The license allows installing and running the official, unmodified source code for your own use.

## License

Copyright © 2026 MarleyS439. All rights reserved.

KLLM is **proprietary software**. Anyone, including companies, may download it and install and use it for free, on any number of computers. Redistributing it (including on the AUR, Flathub or app stores), selling it, modifying it, creating derivative versions or reusing the code in other projects is **not** allowed without written permission. The source code is public for reference and security review only. See [LICENSE](LICENSE) for the full terms; to ask for other permissions, open an issue.

Third-party components used by KLLM (Qt, PySide6, requests, Pygments) remain under their own licenses. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
