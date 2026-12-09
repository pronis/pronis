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
#   HAI_MODEL_URL=https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf
#   HAI_MODEL_SHA256=9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031
#
# Every default download is pinned to a revision and checked against a sha256
# kept below. An override URL (or build) drops the default hash: give its own
# HAI_MODEL_SHA256 / HAI_EMBED_MODEL_SHA256 / HAI_LLAMA_SHA256, or the file is
# installed with a warning that it is unverified.
#
# Idempotent: an existing binary and a full-size model are left alone.
set -eu
unset DISPLAY WAYLAND_DISPLAY

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
UNIT="$ROOT/machine/boot/units/pronis-llama-server.service"
# The memoryfield's embedder is a second instance of the same binary on its own
# port (D.42), so it needs no second download but its own GGUF. Its unit is the
# single source of truth for that path, exactly as $UNIT is for the chat one.
EMBED_UNIT="$ROOT/machine/boot/units/pronis-llama-embed.service"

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
BUILD="${PRONIS_LLAMA_BUILD:-${HAI_LLAMA_BUILD:-b10853}}"
# An arm64 guest (Linux in a VM on an Apple-silicon Mac) cannot run the x64 asset.
# The plain arm64 build is the CPU one, and a VM has no GPU to offload to anyway.
case "$(uname -m)" in
  aarch64|arm64) DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-arm64.tar.gz" ;;
  *) DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-vulkan-x64.tar.gz" ;;
esac
ASSET="${PRONIS_LLAMA_ASSET:-${HAI_LLAMA_ASSET:-$DEFAULT_ASSET}}"
ASSET_URL="https://github.com/ggml-org/llama.cpp/releases/download/$BUILD/$ASSET"
# sha256 of the three b10853 assets, measured 2026-10-22. Any other build or asset
# has no known hash here and needs HAI_LLAMA_SHA256.
LLAMA_SHA256="${PRONIS_LLAMA_SHA256:-${HAI_LLAMA_SHA256:-}}"
if [ -z "$LLAMA_SHA256" ]; then
  case "$BUILD/$ASSET" in
    b10853/llama-b10853-bin-ubuntu-vulkan-x64.tar.gz) LLAMA_SHA256=f3a66c8e676f4aa2f5a7c9383590f6937ba00df3948b7496f7a64bf1ae9f70a6 ;;
    b10853/llama-b10853-bin-ubuntu-x64.tar.gz) LLAMA_SHA256=e995f96f3b82732e831ffbb540161cc2e45e0a7ee33db9340925563b37ecb3b6 ;;
    b10853/llama-b10853-bin-ubuntu-arm64.tar.gz) LLAMA_SHA256=130ca602ab4a12a31f9594e3ecc5637199ddaeb279f11c89908d1a40ad7014ba ;;
  esac
fi
# The GGUF defaults are pinned to a commit, not `main`, so the bytes the hash
# below was measured on (2026-10-22) are the bytes a later install gets.
MODEL_URL="${PRONIS_MODEL_URL:-${HAI_MODEL_URL:-https://huggingface.co/unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF/resolve/8e81be55c5aa3d63bb82b6ceec62d50805d9e1bb/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf}}"
MODEL_SHA256="${PRONIS_MODEL_SHA256:-${HAI_MODEL_SHA256:-}}"
if [ -z "$MODEL_SHA256" ] && [ -z "${PRONIS_MODEL_URL:-${HAI_MODEL_URL:-}}" ]; then
  MODEL_SHA256=9efead1e9e5ae0e9c7cb1822ca2e5e1b50fb8c2f872071b9b217801e5eb474a9
fi
# 140 MB, so it is fetched by default where the 3.5 GB chat model is a decision:
# without it `hai-memory` answers every search with an unreachable embedder, and
# a fresh box's memoryfield is unusable rather than merely empty. The same model
# Ollama served as `nomic-embed-text` (D.42), in the Q8_0 quant.
EMBED_MODEL_URL="${PRONIS_EMBED_MODEL_URL:-${HAI_EMBED_MODEL_URL:-https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/0188c9bf409793f810680a5a431e7b899c46104c/nomic-embed-text-v1.5.Q8_0.gguf}}"
EMBED_MODEL_SHA256="${PRONIS_EMBED_MODEL_SHA256:-${HAI_EMBED_MODEL_SHA256:-}}"
if [ -z "$EMBED_MODEL_SHA256" ] && [ -z "${PRONIS_EMBED_MODEL_URL:-${HAI_EMBED_MODEL_URL:-}}" ]; then
  EMBED_MODEL_SHA256=3e24342164b3d94991ba9692fdc0dd08e3fd7362e0aacc396a9a5c54a544c3b7
fi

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
# $1 file, $2 expected sha256 (empty = none known). A mismatch deletes the file:
# a poisoned GGUF left on disk would be served by the next unit start.
verify_sha() {
  if [ -z "$2" ]; then
    note "WARNING: $1 is unverified — no sha256 known for this override (set HAI_*_SHA256)"
    return 0
  fi
  sum="$(sha256sum "$1" | cut -d' ' -f1)"
  if [ "$sum" != "$2" ]; then
    rm -f "$1"
    fail "sha256 mismatch for $1: got [$sum], expected [$2] — file deleted"
  fi
  note "sha256 verified"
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
  if version="$("$BIN" --version 2>&1)"; then
    note "$BIN exists — unchanged ($(printf '%s\n' "$version" | head -1))"
  else
    fail "$BIN exists but --version failed: $version"
  fi
elif [ "$DRY" = 1 ]; then
  note "would download $ASSET_URL  ($(mb "$(remote_size "$ASSET_URL")"))"
  note "would extract into $(dirname "$BIN")"
else
  size="$(remote_size "$ASSET_URL")"
  note "downloading $ASSET ($(mb "$size"))"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  curl -fL --retry 3 -o "$tmp/$ASSET" "$ASSET_URL" || fail "download failed: $ASSET_URL"
  verify_sha "$tmp/$ASSET" "$LLAMA_SHA256"
  mkdir -p "$(dirname "$BIN")"
  # The release tarball is one flat <build>/ directory; --strip-components=1
  # lands its contents where the unit looks. The .so files must stay beside the
  # binary — its RUNPATH is $ORIGIN.
  tar xzf "$tmp/$ASSET" -C "$(dirname "$BIN")" --strip-components=1 \
    || fail "extract failed — is $ASSET still one flat directory?"
  [ -x "$BIN" ] || fail "extracted, but $BIN is not there: the asset layout changed"
  if version="$("$BIN" --version 2>&1)"; then
    note "installed $(printf '%s\n' "$version" | head -1)"
  else
    fail "extracted $BIN but --version failed: $version"
  fi
fi

# --------------------------------------------------------------------------
# One GGUF: $1 the destination the unit named, $2 where it comes from, $3 its
# expected sha256 (empty = unverified).
fetch_model() {
  dest="$1"; src="$2"; sha="$3"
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
    # Size first: it names a truncated transfer clearly, and the server states
    # the length up front. Then the hash, because a tampered file is the case
    # that matters — a backdoored GGUF or chat template passes every size check,
    # and another person installs this on their own box.
    if [ -n "$want" ] && [ "$got" != "$want" ]; then
      # Delimited: this fired once on 2026-09-08 with both numbers printing the
      # same, and a bare "$got vs $want" could not say which side carried the
      # stray byte. The re-run against the same file passed.
      fail "downloaded [$got] bytes, server said [$want] — delete $dest and re-run"
    fi
    verify_sha "$dest" "$sha"
    note "$(mb "$got") written"
  fi
}

step "2/3  chat model ($(basename "$MODEL"))"
fetch_model "$MODEL" "$MODEL_URL" "$MODEL_SHA256"

# --------------------------------------------------------------------------
step "3/3  embedding model${EMBED_MODEL:+ ($(basename "$EMBED_MODEL"))}"
if [ -z "$EMBED_MODEL" ]; then
  note "no $EMBED_UNIT on this checkout — skipped"
else
  fetch_model "$EMBED_MODEL" "$EMBED_MODEL_URL" "$EMBED_MODEL_SHA256"
fi


echo
if [ "$DRY" = 1 ]; then
  echo "hai-model-backend: dry run complete — nothing was downloaded"
else
  echo "hai-model-backend: done"
  echo "  start:   systemctl --user restart hai-llama-server.service hai-llama-embed.service"
  echo "  status:  $ROOT/machine/doctor/hai-doctor"
fi
