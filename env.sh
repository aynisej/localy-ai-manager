# Все кэши, модели и временные файлы живут на диске 1_8 T.
# Подключайте так: source "/Volumes/LocalMediaAI/local-media-ai/env.sh"

export LOCAL_MEDIA_AI_ROOT="/Volumes/LocalMediaAI/local-media-ai"
export LOCAL_MEDIA_AI_DISK="/Volumes/1_8 T"

export HF_HOME="$LOCAL_MEDIA_AI_ROOT/cache/huggingface"
export HUGGINGFACE_HUB_CACHE="$HF_HOME/hub"
export TRANSFORMERS_CACHE="$HF_HOME/transformers"
export HF_HUB_CACHE="$HUGGINGFACE_HUB_CACHE"
export TORCH_HOME="$LOCAL_MEDIA_AI_ROOT/cache/torch"
export PIP_CACHE_DIR="$LOCAL_MEDIA_AI_ROOT/cache/pip"
export XDG_CACHE_HOME="$LOCAL_MEDIA_AI_ROOT/cache/xdg"
export TMPDIR="$LOCAL_MEDIA_AI_ROOT/cache/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"
export OLLAMA_MODELS="$LOCAL_MEDIA_AI_ROOT/cache/ollama"
export WHISPER_CACHE="$LOCAL_MEDIA_AI_ROOT/cache/whisper"
export MPLCONFIGDIR="$LOCAL_MEDIA_AI_ROOT/cache/xdg/matplotlib"
export NUMBA_CACHE_DIR="$LOCAL_MEDIA_AI_ROOT/cache/xdg/numba"
export DIFFUSERS_CACHE="$LOCAL_MEDIA_AI_ROOT/cache/huggingface/diffusers"
export U2NET_HOME="$LOCAL_MEDIA_AI_ROOT/cache/u2net"
export COPYFILE_DISABLE=1

mkdir -p "$HF_HOME" "$HUGGINGFACE_HUB_CACHE" "$TRANSFORMERS_CACHE" \
  "$TORCH_HOME" "$PIP_CACHE_DIR" "$XDG_CACHE_HOME" "$TMPDIR" \
  "$WHISPER_CACHE" "$MPLCONFIGDIR" "$NUMBA_CACHE_DIR" "$DIFFUSERS_CACHE" \
  "$U2NET_HOME" "$LOCAL_MEDIA_AI_ROOT/output" "$LOCAL_MEDIA_AI_ROOT/samples"

# Виртуальная среда проекта
if [ -f "$LOCAL_MEDIA_AI_ROOT/.venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  . "$LOCAL_MEDIA_AI_ROOT/.venv/bin/activate"
fi
