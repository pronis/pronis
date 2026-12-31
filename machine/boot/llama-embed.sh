#!/bin/sh
# Starts the memoryfield embedder on the device PRONIS_EMBED_DEVICE picks (D.67):
# auto (default), integrated, discrete or cpu. Execs llama-server and nothing else.
#
# The choice reads /sys/class/drm and never asks a driver: nvidia-smi, a Vulkan
# enumeration and an open of /dev/nvidia* all wake a suspended NVIDIA card, and keeping
# it asleep is the point of auto. The Vulkan loader is then told which vendor's driver
# to load at all (VK_LOADER_DRIVERS_SELECT), so the card is never opened either.
#
# auto: an integrated and a discrete GPU both -> the integrated one; one GPU -> it;
# none -> the CPU.
set -eu
sysfs="${PRONIS_EMBED_SYSFS:-/sys}"
want="${PRONIS_EMBED_DEVICE:-auto}"
case "$want" in
  auto|integrated|discrete|cpu) ;;
  *) echo "llama-embed: PRONIS_EMBED_DEVICE=$want is not auto, integrated, discrete or cpu" >&2; exit 2 ;;
esac

# Integrated = an Intel or AMD GPU that is also the boot display. ponytail: a desktop
# whose dGPU is the boot display reads as "no integrated", so auto leaves both GPUs
# visible; a plain vendor test cannot tell an AMD APU from an AMD card.
total=0 integrated="" discrete=""
for card in "$sysfs"/class/drm/card*; do
  case "${card##*/}" in *-*) continue ;; esac  # connectors (card1-DP-1) link to the same device
  dev="$card/device"
  [ -d "$dev" ] || continue
  total=$((total + 1))
  vendor="$(cat "$dev/vendor" 2>/dev/null || true)"
  boot="$(cat "$dev/boot_vga" 2>/dev/null || echo 0)"
  case "$vendor" in
    0x8086) glob='*intel*' ;;
    0x1002) glob='*radeon*' ;;
    0x10de) glob='*nvidia*' ;;
    *) glob='' ;;
  esac
  if [ "$boot" = 1 ] && { [ "$vendor" = 0x8086 ] || [ "$vendor" = 0x1002 ]; }; then
    integrated="${integrated:+$integrated,}$glob"
  elif [ -n "$glob" ]; then
    discrete="${discrete:+$discrete,}$glob"
  fi
done

pick=""
case "$want" in
  integrated) pick="$integrated"; [ -n "$pick" ] || echo "llama-embed: no integrated GPU, using what exists" >&2 ;;
  discrete)   pick="$discrete";   [ -n "$pick" ] || echo "llama-embed: no discrete GPU, using what exists" >&2 ;;
  auto)       [ -n "$integrated" ] && [ -n "$discrete" ] && pick="$integrated" ;;
esac

if [ "$want" = cpu ] || [ "$total" -eq 0 ]; then
  # --device none alone still enumerates Vulkan, which opens the NVIDIA card; no
  # driver loaded is what keeps it closed.
  export VK_LOADER_DRIVERS_DISABLE='*' CUDA_VISIBLE_DEVICES=''
  set -- --device none -ngl 0
  echo "llama-embed: device=cpu" >&2
else
  [ -z "$pick" ] || export VK_LOADER_DRIVERS_SELECT="$pick"
  # A CUDA llama.cpp (model-backend.sh --cuda) reads no Vulkan setting: hide the card from
  # it too when another GPU was picked. It then embeds on the processor.
  case "$pick" in ''|*nvidia*) ;; *) export CUDA_VISIBLE_DEVICES='' ;; esac
  set -- -ngl 99
  echo "llama-embed: device=$want vulkan=${pick:-all}" >&2
fi

exec "${LLAMA_EMBED_BIN:?}" -m "$LLAMA_EMBED_MODEL" --host 127.0.0.1 --port "$LLAMA_EMBED_BACKEND_PORT" \
  -c "$LLAMA_EMBED_CTX_SIZE" -b "$LLAMA_EMBED_CTX_SIZE" -ub "$LLAMA_EMBED_CTX_SIZE" -np 1 "$@" \
  --embeddings --pooling mean -t "$(nproc)" --api-key-file "${PRONIS_LLAMA_KEY_FILE:?}" ${LLAMA_SLEEP_ARGS:-}
