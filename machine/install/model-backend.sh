#!/bin/sh
# pronis-model-backend — the half install.sh does not do: put a model backend on
# the box. No sudo, everything under $HOME.
#
#   machine/install/model-backend.sh --dry-run   # print sizes, download nothing
#   machine/install/model-backend.sh             # do it; also updates an older llama.cpp
#   machine/install/model-backend.sh --update    # only llama.cpp, no model is fetched
#   machine/install/model-backend.sh --cuda      # NVIDIA's own build instead of Vulkan
#   machine/install/model-backend.sh --outdated  # one line when the box is behind the pin
#
# pronis-llama-server.service starts only if a llama-server binary exists and only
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
#   PRONIS_MODEL_URL=https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf
#   PRONIS_MODEL_SHA256=9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031
#
# Every default download is pinned to a revision and checked against a sha256
# kept below. An override URL (or build) drops the default hash: give its own
# PRONIS_MODEL_SHA256 / PRONIS_EMBED_MODEL_SHA256 / PRONIS_LLAMA_SHA256, or the file is
# installed with a warning that it is unverified.
#
# Idempotent: a binary at the pinned build (or newer) and a full-size model are left
# alone. An older binary is replaced once the new one has run, and kept beside it in
# `<folder>.previous`; a box that never re-runs this keeps the build it has.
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
# Vulkan rather than the plain x64 asset: it carries the same per-microarch CPU
# backends, `llama-server` itself does not link libvulkan, and ggml loads its
# backends at runtime — so it offloads where there is a Vulkan device and runs on
# the CPU where there is not. Measured 2026-09-08 on an RTX 4050: the same
# 24,235-token prompt evaluates at 1069 tokens/second against the CPU build's 38.
#
# CUDA is a choice (`--cuda`), not the default: upstream ships Linux builds of it now,
# but with NVIDIA's libraries they are 640 MB against 32. It is there for a model larger
# than the card, whose expert cache is unfinished on Vulkan (docs/models.md, "A model
# bigger than your graphics card"). A box that took it keeps it: a later run reads which build is there.
#
# A box on the plain build stays on it too. PRONIS_LLAMA_ASSET takes the plain `llama-$BUILD-bin-ubuntu-x64.tar.gz` for a box
# where the 33 MB matters more than the GPU; PRONIS_LLAMA_BUILD moves builds.
BUILD="${PRONIS_LLAMA_BUILD:-b13852}"
# An arm64 guest (Linux in a VM on an Apple-silicon Mac) cannot run the x64 asset.
# The plain arm64 build is the CPU one, and a VM has no GPU to offload to anyway.
case "$(uname -m)" in
  aarch64|arm64) DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-arm64.tar.gz" ;;
  *) DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-vulkan-x64.tar.gz" ;;
esac
RELEASE_URL="https://github.com/ggml-org/llama.cpp/releases/download/$BUILD"
# sha256 of the b13852 assets, measured 2026-12-31. Any other build or asset has no
# known hash here and needs PRONIS_LLAMA_SHA256.
known_sha() {
  case "$1" in
    llama-b13852-bin-ubuntu-vulkan-x64.tar.gz) echo 708be63c07f224d916753ed9fbb2e8fb47f7959a82ad422c50290dbafcabd54f ;;
    llama-b13852-bin-ubuntu-x64.tar.gz) echo 62927c0cfcea705df8f2186c2ccf180957b825a90ab811f158c3c24f7a341894 ;;
    llama-b13852-bin-ubuntu-arm64.tar.gz) echo f0344b5a8ec9b535a36576c7db65089663dda9d3597eb8682133e88bb91e26ee ;;
    llama-b13852-bin-ubuntu-cuda-13.5-x64.tar.gz) echo 37bc35ea88a535aa2cc9cfb797ea3bbd11d51d95a102c005c825d623cbdfb982 ;;
    cudart-llama-b13852-bin-ubuntu-cuda-13.5-x64.tar.gz) echo 114cb6db2fd3b2aedbc2114e0a83556915cf66e5ff12684d559976f364a0b3a7 ;;
  esac
}
# The GGUF defaults are pinned to a commit, not `main`, so the bytes the hash
# below was measured on (2026-10-22) are the bytes a later install gets.
MODEL_URL="${PRONIS_MODEL_URL:-https://huggingface.co/unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF/resolve/8e81be55c5aa3d63bb82b6ceec62d50805d9e1bb/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf}"
MODEL_SHA256="${PRONIS_MODEL_SHA256:-}"
if [ -z "$MODEL_SHA256" ] && [ -z "${PRONIS_MODEL_URL:-}" ]; then
  MODEL_SHA256=9efead1e9e5ae0e9c7cb1822ca2e5e1b50fb8c2f872071b9b217801e5eb474a9
fi
# 140 MB, so it is fetched by default where the 3.5 GB chat model is a decision:
# without it `pronis-memory` answers every search with an unreachable embedder, and
# a fresh box's memoryfield is unusable rather than merely empty. The same model
# Ollama served as `nomic-embed-text` (D.42), in the Q8_0 quant.
EMBED_MODEL_URL="${PRONIS_EMBED_MODEL_URL:-https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/0188c9bf409793f810680a5a431e7b899c46104c/nomic-embed-text-v1.5.Q8_0.gguf}"
EMBED_MODEL_SHA256="${PRONIS_EMBED_MODEL_SHA256:-}"
if [ -z "$EMBED_MODEL_SHA256" ] && [ -z "${PRONIS_EMBED_MODEL_URL:-}" ]; then
  EMBED_MODEL_SHA256=3e24342164b3d94991ba9692fdc0dd08e3fd7362e0aacc396a9a5c54a544c3b7
fi

DRY=0 CUDA=0 OUTDATED=0 UPDATE=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --cuda) CUDA=1 ;;
    --outdated) OUTDATED=1 ;;
    --update) UPDATE=1 ;;
    -h|--help) sed -n '2,11p' "$0" | cut -c3-; exit 0 ;;
    *) echo "pronis-model-backend: unknown option $arg (see --help)" >&2; exit 2 ;;
  esac
done

step() { echo; echo "== $*"; }
note() { echo "   $*"; }
fail() { echo "pronis-model-backend: FAIL — $*" >&2; exit 1; }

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

BIN_DIR="$(dirname "$BIN")"
# "… (build 13852, commit …)" in every release we have pinned; empty when it is not there.
build_of() { printf '%s\n' "$1" | sed -n 's/.*(build \([0-9][0-9]*\),.*/\1/p' | head -1; }
# Is build number $1 older than the pin? A number missing on either side is never "older".
older() {
  pin="${BUILD#b}"
  case "$1$pin" in *[!0-9]*) return 1 ;; esac
  [ -n "$1" ] && [ -n "$pin" ] && [ "$1" -lt "$pin" ]
}

if [ "$OUTDATED" = 1 ]; then
  [ -x "$BIN" ] || exit 0
  have="$(build_of "$("$BIN" --version 2>&1 || true)")"
  if older "$have"; then echo "llama.cpp here is build $have, the installer now has $BUILD"; fi
  exit 0
fi

[ "$CUDA" = 0 ] || [ -z "${PRONIS_LLAMA_ASSET:-}" ] || fail "--cuda and PRONIS_LLAMA_ASSET both name a build: give one"
ASKED_CUDA="$CUDA"
[ -e "$BIN_DIR/libggml-cuda.so" ] && CUDA=1
RUNTIME_ASSET=""
KIND="Vulkan build — GPU where there is one"
if [ -n "${PRONIS_LLAMA_ASSET:-}" ]; then
  KIND="$PRONIS_LLAMA_ASSET"
elif [ "$CUDA" = 1 ]; then
  DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-cuda-13.5-x64.tar.gz"
  RUNTIME_ASSET="cudart-$DEFAULT_ASSET"
  KIND="CUDA build, for an NVIDIA card"
elif [ "$(uname -m)" = x86_64 ] && [ -e "$BIN_DIR/libggml-cpu-x64.so" ] && [ ! -e "$BIN_DIR/libggml-vulkan.so" ]; then
  # This box took the plain build: an update keeps that choice.
  DEFAULT_ASSET="llama-$BUILD-bin-ubuntu-x64.tar.gz"
  KIND="processor-only build, as the one here"
fi
# Before a CUDA download, never for a box that needs none: a card that is switched off
# or a driver waiting for a reboot must not stop the rest of this script.
cuda_fits() {
  [ "$(uname -m)" = x86_64 ] || fail "--cuda: only an x86_64 computer has a pinned CUDA build"
  # CUDA 13 needs driver 580 or later. Read from the loaded module: nvidia-smi would
  # wake a sleeping card.
  driver="$(cat "${PRONIS_NVIDIA_VERSION_FILE:-/sys/module/nvidia/version}" 2>/dev/null || true)"
  case "${driver%%.*}" in
    ''|*[!0-9]*) fail "--cuda: no NVIDIA driver is loaded on this computer" ;;
  esac
  [ "${driver%%.*}" -ge 580 ] || fail "--cuda: the NVIDIA driver is $driver, this build needs 580 or later"
  # Upstream links it against glibc 2.38; the Vulkan build needs 2.34.
  glibc="$(getconf GNU_LIBC_VERSION 2>/dev/null | sed 's/.* //')"
  oldest="$(printf '%s\n' "$glibc" 2.38 | sort -V | head -1)"
  [ -z "$glibc" ] || [ "$oldest" = 2.38 ] \
    || fail "--cuda: this system has glibc $glibc, this build needs 2.38 or later (Ubuntu 24.04, Debian 13)"
}
ASSET="${PRONIS_LLAMA_ASSET:-$DEFAULT_ASSET}"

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
    note "WARNING: $1 is unverified — no sha256 known for this override (set PRONIS_*_SHA256)"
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

echo "pronis-model-backend: binary -> $BIN"
echo "pronis-model-backend: model  -> $MODEL"
[ -n "$EMBED_MODEL" ] && echo "pronis-model-backend: embed  -> $EMBED_MODEL"
[ "$DRY" = 1 ] && echo "pronis-model-backend: DRY RUN — nothing below is downloaded"

# --------------------------------------------------------------------------
step "1/3  llama-server ($BUILD, prebuilt $KIND)"
# One release archive: $1 its name, $2 its expected sha256, $3 the folder it lands in.
fetch_archive() {
  note "downloading $1 ($(mb "$(remote_size "$RELEASE_URL/$1")"))"
  curl -fL --retry 3 -o "$tmp/$1" "$RELEASE_URL/$1" || fail "download failed: $RELEASE_URL/$1"
  verify_sha "$tmp/$1" "$2"
  # Each archive is one flat directory; --strip-components=1 lands its contents where
  # the unit looks. The .so files must stay beside the binary — its RUNPATH is $ORIGIN.
  tar xzf "$tmp/$1" -C "$3" --strip-components=1 \
    || fail "extract failed — is the disk full, or is $1 no longer one flat directory?"
}

why=""
if [ ! -x "$BIN" ]; then
  why="install"
elif version="$("$BIN" --version 2>&1)"; then
  have="$(build_of "$version")"
  if older "$have"; then
    why="update build $have"
  elif [ -n "$RUNTIME_ASSET" ] && [ ! -e "$BIN_DIR/libggml-cuda.so" ]; then
    why="replace build $have (not CUDA)"
  else
    note "$BIN exists — unchanged ($(printf '%s\n' "$version" | head -1))"
  fi
else
  fail "$BIN exists but --version failed: $version"
fi

[ -z "$why" ] || [ -z "$RUNTIME_ASSET" ] || cuda_fits
if [ -n "$why" ] && [ "$DRY" = 1 ]; then
  for archive in "$ASSET" $RUNTIME_ASSET; do
    note "would download $RELEASE_URL/$archive  ($(mb "$(remote_size "$RELEASE_URL/$archive")"))"
  done
  if [ "$why" = install ]; then
    note "would extract into $BIN_DIR"
  else
    note "would $why with $BUILD in $BIN_DIR, keeping the old one in $BIN_DIR.previous"
  fi
elif [ -n "$why" ]; then
  tmp="$(mktemp -d)"
  # Unpacked beside the folder it replaces, so the swap is a rename on one disk and a
  # download or a build that does not run here leaves the working one untouched.
  new="$BIN_DIR.new"
  mkdir -p "$(dirname "$BIN_DIR")"
  # One run at a time: a second would unpack into the first's folder, or push the real
  # old build out of .previous. The lock ends with this process, however it ends.
  exec 9<"$(dirname "$BIN_DIR")"
  flock -n 9 || { rm -rf "$tmp"; fail "another run is installing llama.cpp here: wait for it, then run this again"; }
  trap 'rm -rf "$tmp" "$new"' EXIT
  trap 'exit 1' HUP INT TERM  # dash skips the EXIT trap on a signal
  rm -rf "$new"  # left by a run the power cut ended
  mkdir "$new"
  fetch_archive "$ASSET" "${PRONIS_LLAMA_SHA256:-$(known_sha "$ASSET")}" "$new"
  if [ -n "$RUNTIME_ASSET" ]; then
    fetch_archive "$RUNTIME_ASSET" "${PRONIS_LLAMA_RUNTIME_SHA256:-$(known_sha "$RUNTIME_ASSET")}" "$new"
  fi
  [ -x "$new/$(basename "$BIN")" ] || fail "extracted, but $(basename "$BIN") is not there: the asset layout changed"
  if version="$("$new/$(basename "$BIN")" --version 2>&1)"; then
    # --version runs without the card; a build that cannot reach it would serve from
    # the processor and say nothing.
    if [ "$ASKED_CUDA" = 1 ] && ! "$new/$(basename "$BIN")" --list-devices 2>&1 | grep -q 'CUDA[0-9]'; then
      fail "the CUDA build finds no NVIDIA card here, nothing was replaced (--list-devices names none)"
    fi
    if [ "$why" = install ] && [ -d "$BIN_DIR" ]; then
      # A folder without a llama-server is not an old build: never over a good .previous.
      aside="$(mktemp -d "$BIN_DIR.aside.XXXXXX")"
      mv "$BIN_DIR" "$aside/"
      note "the folder there held no llama-server: moved to $aside"
    elif [ -d "$BIN_DIR" ]; then
      rm -rf "$BIN_DIR.previous"
      mv "$BIN_DIR" "$BIN_DIR.previous"
    fi
    mv "$new" "$BIN_DIR"
    note "installed $(printf '%s\n' "$version" | head -1)"
    if [ "$why" != install ]; then
      note "the old build is in $BIN_DIR.previous: to go back, delete $BIN_DIR and give the old folder that name"
    fi
  else
    fail "the downloaded llama-server does not run on this computer, nothing was replaced: $version"
  fi
fi

# A box whose models are its own choice (another GGUF, a model box, none) updates the
# program without being handed the default model again.
if [ "$UPDATE" = 1 ]; then
  echo
  if [ "$DRY" = 1 ]; then
    echo "pronis-model-backend: dry run complete — nothing was downloaded"
  else
    echo "pronis-model-backend: done, no model was touched"
    if [ -n "$why" ]; then
      echo "  a running model server keeps the old build until it restarts:"
      echo "  systemctl --user try-restart pronis-llama-server.service pronis-llama-embed.service pronis-rpc-worker.service"
    fi
  fi
  exit 0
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
  echo "pronis-model-backend: dry run complete — nothing was downloaded"
else
  echo "pronis-model-backend: done"
  echo "  start:   systemctl --user restart pronis-llama-server.service pronis-llama-embed.service"
  echo "  status:  $ROOT/machine/doctor/doctor"
fi
