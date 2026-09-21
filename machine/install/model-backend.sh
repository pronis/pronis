#!/bin/sh
# hai-model-backend — the half install.sh does not do: put a model backend on
# the box. No sudo, everything under $HOME.
#
#   machine/install/model-backend.sh --dry-run   # print sizes, download nothing
#   machine/install/model-backend.sh             # do it
#
# hai-llama-server.service starts only if a llama-server binary exists and only
# serves the GGUF its LLAMA_MODEL names, and NOTHING in this repo put either
# there — the unit's ConditionPathExists makes that a silent skip, not a
# failure, so a fresh box comes up with every other part green and no model
# behind them. This script closes that gap.
#
# Both paths are READ OUT OF THE UNIT rather than written here. Four separate
# bugs on 2026-09-08 were two places disagreeing about one path; the unit is
# the single source of truth for where the backend lives.
#
# Deliberately NOT called by install.sh: this is ~3.5 GB, and RULES.md makes
# the local model a decision. The default below is that decision as of
# 2026-09-08 — Nemotron 3 Nano 4B, the runs-anywhere edge variant, in unsloth's
# dynamic Q4_K_XL. An installer that quietly spends 3.5 GB of someone's
# tethered connection is wrong even when the bytes are right; --dry-run prints
# the cost first.
#
# To install the ≤2 GB plumbing GGUF instead — what the R10 benchmark is sized
# against, and what loads fast enough to test a lane's wiring — point both the
# unit and this at it:
#
#   HAI_MODEL_URL=https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf
#
# Idempotent: an existing binary and a full-size model are left alone.
set -eu
unset DISPLAY WAYLAND_DISPLAY

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
UNIT="$ROOT/machine/boot/units/hai-llama-server.service"
# The memoryfield's embedder is a second instance of the same binary on its own
# port (D.42), so it needs no second download but its own GGUF. Its unit is the
# single source of truth for that path, exactly as $UNIT is for the chat one.
EMBED_UNIT="$ROOT/machine/boot/units/hai-llama-embed.service"

# The upstream prebuilt Vulkan build, pinned. Not built from source: cmake is
# not installed on every box and needs an admin, and the release ships
# per-microarch ggml backends (alderlake, zen4, …) that it dispatches between at
# runtime, so the gap to a -DGGML_NATIVE=ON build is small.
#
# Vulkan rather than the plain x64 asset, and not CUDA: upstream ships no Linux
# CUDA build at all (CUDA assets are Windows-only), and a source build needs
# nvcc, which needs an admin. The Vulkan asset is a superset of the CPU one —
# it carries the same per-microarch CPU backends, `llama-server` itself does not
# link libvulkan, and ggml loads its backends at runtime — so it offloads where
# there is a Vulkan device and runs on the CPU where there is not. Measured
# 2026-09-08 on an RTX 4050: the same 24,235-token prompt evaluates at 1069
# tokens/second against the CPU build's 38.
#
# HAI_LLAMA_ASSET takes the plain `llama-$BUILD-bin-ubuntu-x64.tar.gz` for a box
# where the 33 MB matters more than the GPU; HAI_LLAMA_BUILD moves builds.
BUILD="${HAI_LLAMA_BUILD:-b10853}"
ASSET="${HAI_LLAMA_ASSET:-llama-$BUILD-bin-ubuntu-vulkan-x64.tar.gz}"
ASSET_URL="https://github.com/ggml-org/llama.cpp/releases/download/$BUILD/$ASSET"
MODEL_URL="${HAI_MODEL_URL:-https://huggingface.co/unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF/resolve/main/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf}"
# 140 MB, so it is fetched by default where the 3.5 GB chat model is a decision:
# without it `hai-memory` answers every search with an unreachable embedder, and
# a fresh box's memoryfield is unusable rather than merely empty. The same model
# Ollama served as `nomic-embed-text` (D.42), in the Q8_0 quant.
EMBED_MODEL_URL="${HAI_EMBED_MODEL_URL:-https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/main/nomic-embed-text-v1.5.Q8_0.gguf}"

DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
[ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] && { sed -n '2,8p' "$0" | cut -c3-; exit 0; }

step() { echo; echo "== $*"; }
note() { echo "   $*"; }
fail() { echo "hai-model-backend: FAIL — $*" >&2; exit 1; }

[ -f "$UNIT" ] || fail "no unit at $UNIT — nothing says where the backend goes"

# %h is systemd's specifier for the user's home; the unit is the only place
# these two paths are written down.
unit_path() {
  sed -n "s|^$2=||p" "$1" | head -1 | sed "s|%h|$HOME|"
}
BIN="$(unit_path "$UNIT" ConditionPathExists)"
MODEL="$(unit_path "$UNIT" 'Environment=LLAMA_MODEL')"
[ -n "$BIN" ] || fail "$UNIT has no ConditionPathExists naming the binary"
[ -n "$MODEL" ] || fail "$UNIT has no Environment=LLAMA_MODEL naming the GGUF"
EMBED_MODEL=""
if [ -f "$EMBED_UNIT" ]; then
  EMBED_MODEL="$(unit_path "$EMBED_UNIT" 'Environment=LLAMA_EMBED_MODEL')"
  [ -n "$EMBED_MODEL" ] || fail "$EMBED_UNIT has no Environment=LLAMA_EMBED_MODEL naming the GGUF"
fi

# The size the server advertises, so a partial download is caught and the cost
# is printable before anything is spent. HuggingFace answers the real length in
# x-linked-size on the redirect; GitHub answers content-length on the CDN hop.
remote_size() {
  curl -sIL "$1" 2>/dev/null \
    | tr -d '\r' \
    | sed -n 's/^[Xx]-[Ll]inked-[Ss]ize: //p;s/^[Cc]ontent-[Ll]ength: //p' \
    | sort -n | tail -1
}
# LC_ALL=C on the awk, not the script: awk's printf takes its decimal point from
# the locale, so a box with LC_NUMERIC=nl_BE (or any other comma locale) printed
# "609,8 MB" and every size this script reports read wrong to anything parsing
# it. Scoped to the one command that formats a number, so the script's own UTF-8
# output is left in the owner's locale.
mb() { [ -n "${1:-}" ] && echo "$1" | LC_ALL=C awk '{printf "%.1f MB", $1/1048576}' || echo "unknown"; }

echo "hai-model-backend: binary -> $BIN"
echo "hai-model-backend: model  -> $MODEL"
[ -n "$EMBED_MODEL" ] && echo "hai-model-backend: embed  -> $EMBED_MODEL"
[ "$DRY" = 1 ] && echo "hai-model-backend: DRY RUN — nothing below is downloaded"

# --------------------------------------------------------------------------
step "1/3  llama-server ($BUILD, prebuilt Vulkan build — GPU where there is one)"
if [ -x "$BIN" ]; then
  note "$BIN exists — unchanged ($("$BIN" --version 2>&1 | head -1))"
elif [ "$DRY" = 1 ]; then
  note "would download $ASSET_URL  ($(mb "$(remote_size "$ASSET_URL")"))"
  note "would extract into $(dirname "$BIN")"
else
  size="$(remote_size "$ASSET_URL")"
  note "downloading $ASSET ($(mb "$size"))"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  curl -fL --retry 3 -o "$tmp/$ASSET" "$ASSET_URL" || fail "download failed: $ASSET_URL"
  mkdir -p "$(dirname "$BIN")"
  # The release tarball is one flat <build>/ directory; --strip-components=1
  # lands its contents where the unit looks. The .so files must stay beside the
  # binary — its RUNPATH is $ORIGIN.
  tar xzf "$tmp/$ASSET" -C "$(dirname "$BIN")" --strip-components=1 \
    || fail "extract failed — is $ASSET still one flat directory?"
  [ -x "$BIN" ] || fail "extracted, but $BIN is not there: the asset layout changed"
  note "installed $("$BIN" --version 2>&1 | head -1)"
fi

# --------------------------------------------------------------------------
# One GGUF: $1 the destination the unit named, $2 where it comes from.
fetch_model() {
  dest="$1"; src="$2"
  want="$(remote_size "$src")"
  have=""
  [ -f "$dest" ] && have="$(wc -c < "$dest" | tr -d ' ')"
  if [ -n "$have" ] && [ -n "$want" ] && [ "$have" = "$want" ]; then
    note "$dest is $(mb "$have") — unchanged"
  elif [ "$DRY" = 1 ]; then
    note "would download $src  ($(mb "$want"))"
    # An `if`, not `[ … ] && note`: as a function's last command that test's
    # exit 1 is the function's, and `set -e` then kills the run mid-dry-run.
    if [ -n "$have" ]; then
      note "(a partial $(mb "$have") is already there and would be resumed)"
    fi
  else
    note "downloading $(mb "$want") to $dest"
    mkdir -p "$(dirname "$dest")"
    # -C - resumes a partial file: on a metered link a retry must not re-spend
    # what is already on disk.
    curl -fL -C - --retry 3 -o "$dest" "$src" || fail "download failed: $src"
    got="$(wc -c < "$dest" | tr -d ' ')"
    # Size, not a checksum: the realistic failure here is a truncated transfer,
    # not a tampered file, and the server states the length up front.
    if [ -n "$want" ] && [ "$got" != "$want" ]; then
      # Delimited: this fired once on 2026-09-08 with both numbers printing the
      # same, and a bare "$got vs $want" could not say which side carried the
      # stray byte. The re-run against the same file passed.
      fail "downloaded [$got] bytes, server said [$want] — delete $dest and re-run"
    fi
    note "$(mb "$got") written"
  fi
}

step "2/3  chat model ($(basename "$MODEL"))"
fetch_model "$MODEL" "$MODEL_URL"

# --------------------------------------------------------------------------
step "3/3  embedding model${EMBED_MODEL:+ ($(basename "$EMBED_MODEL"))}"
if [ -z "$EMBED_MODEL" ]; then
  note "no $EMBED_UNIT on this checkout — skipped"
else
  fetch_model "$EMBED_MODEL" "$EMBED_MODEL_URL"
fi


echo
if [ "$DRY" = 1 ]; then
  echo "hai-model-backend: dry run complete — nothing was downloaded"
else
  echo "hai-model-backend: done"
  echo "  start:   systemctl --user restart hai-llama-server.service hai-llama-embed.service"
  echo "  status:  $ROOT/machine/doctor/hai-doctor"
fi
