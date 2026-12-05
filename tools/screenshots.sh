#!/usr/bin/env bash
# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
# Regenerates docs/screenshots/*.png (1152x720) with the real KLLM window, in
# Breeze Light and Breeze Dark, English UI. Each run uses a throwaway HOME, so
# none of your own chats or settings can appear. A short sample conversation is
# answered by the local Ollama (model: $KLLM_SHOT_MODEL, default
# qwen2.5:3b-instruct); without Ollama, built-in sample answers are used.
# Usage: tools/screenshots.sh
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="$repo/docs/screenshots"
mkdir -p "$out"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

env -i HOME="$work/seed-home" PATH=/usr/bin:/bin LANG=en_US.UTF-8 \
    KLLM_SHOT_MODEL="${KLLM_SHOT_MODEL:-qwen2.5:3b-instruct}" \
    /usr/bin/python3 "$repo/tools/screenshot_capture.py" seed "$work/conversations.json" >/dev/null

for scheme in BreezeLight BreezeDark; do
  if [ "$scheme" = BreezeDark ]; then icons=breeze-dark; suffix="-dark"; else icons=breeze; suffix=""; fi
  home="$work/home-$scheme"
  mkdir -p "$home/.config/kllm" "$home/.local/share/kllm" "$home/.cache" "$home/run"
  chmod 700 "$home/run"
  {
    cat "/usr/share/color-schemes/$scheme.colors"
    printf '\n[Icons]\nTheme=%s\n' "$icons"
    printf '\n[General]\nColorScheme=%s\nfont=Noto Sans,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\nfixed=Hack,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n' "$scheme"
    printf '\n[KDE]\nwidgetStyle=Breeze\n'
  } > "$home/.config/kdeglobals"
  cp "$work/conversations.json" "$home/.local/share/kllm/conversations.json"
  printf '{"last_provider": "ollama", "last_model": "%s"}\n' "${KLLM_SHOT_MODEL:-qwen2.5:3b-instruct}" \
    > "$home/.config/kllm/settings.json"

  env -i HOME="$home" PATH=/usr/bin:/bin USER=user \
    XDG_CONFIG_HOME="$home/.config" XDG_DATA_HOME="$home/.local/share" \
    XDG_CACHE_HOME="$home/.cache" XDG_RUNTIME_DIR="$home/run" \
    XDG_DATA_DIRS="${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" \
    LANG=en_US.UTF-8 LANGUAGE=en LC_ALL=en_US.UTF-8 \
    QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=kde \
    dbus-run-session -- /usr/bin/python3 "$repo/tools/screenshot_capture.py" capture "$out" "$suffix" 2>/dev/null
done

if command -v magick >/dev/null 2>&1; then
  for f in "$out"/*.png; do magick "$f" -strip "$f"; done
fi
