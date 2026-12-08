#!/bin/sh
# Re-proves docs/how-to/run-hai-os-in-a-vm.md from a blank Ubuntu cloud image:
# boots a throwaway QEMU guest, follows the guide and the first-box tutorial
# literally, and logs every step's exit code and every place the script had to
# step outside the guide. Nothing is installed on the host, and nothing opens a
# window: the guest is headless and the cockpit probe uses a throwaway browser.
#
#   machine/scripts/vm-fresh-install.sh [--dry-run] [--keep] [--probe] [--model]
#
#   --dry-run  print the steps and boot nothing
#   --keep     leave the guest running and the overlay in place (prints how to reach it)
#   --probe    open the cockpit through an SSH tunnel in a headless browser (vm_probe.py)
#   --model    also run model-backend.sh (about 3 GB) and have the probe send one chat
#
# Settings (environment): PRONIS_VM_DIR work dir (default $XDG_CACHE_HOME/pronis-vm-test),
# PRONIS_VM_SSH_PORT host port for the guest's SSH (default: a free one),
# PRONIS_VM_MEM guest MB (default 4096), PRONIS_VM_REPO clone URL,
# PRONIS_VM_PYTHON interpreter for the probe (needs playwright), PRONIS_VM_IMAGE_BASE.
set -eu

DRY=0 KEEP=0 PROBE=0 MODEL=0
for arg in "$@"; do
  case $arg in
    --dry-run) DRY=1 ;;
    --keep) KEEP=1 ;;
    --probe) PROBE=1 ;;
    --model) MODEL=1; PROBE=1 ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) printf 'vm-fresh-install: unknown flag %s\n' "$arg" >&2; exit 2 ;;
  esac
done

SELF_DIR=${0%/*}
IMAGE_BASE=${PRONIS_VM_IMAGE_BASE:-https://cloud-images.ubuntu.com/noble/current}
IMAGE=noble-server-cloudimg-amd64.img
REPO=${PRONIS_VM_REPO:-https://github.com/pronis/pronis.git}
MEM=${PRONIS_VM_MEM:-4096}
WORK=${PRONIS_VM_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/pronis-vm-test}
GUSER=tester
CLONE='$HOME/Documents/GitHub/pronis'
LOG=/dev/null
FAILED=0
SUMMARY=

log() { printf '%s\n' "$*"; [ "$LOG" = /dev/null ] || printf '%s\n' "$*" >> "$LOG"; }

# A hard stop before anything is downloaded or booted; collects every gap so one
# run names them all with the apt line.
check_prereqs() {
  missing=
  for tool in qemu-system-x86_64 qemu-img ssh ssh-keygen curl sha256sum timeout python3; do
    command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
  done
  seed_tool=
  for t in cloud-localds genisoimage xorriso mkisofs; do
    if command -v "$t" >/dev/null 2>&1; then seed_tool=$t; break; fi
  done
  [ -n "$seed_tool" ] || missing="$missing genisoimage"
  problems=
  [ -n "$missing" ] && problems="$problems
  missing tools:$missing"
  if ! { [ -r /dev/kvm ] && [ -w /dev/kvm ]; }; then
    problems="$problems
  no read/write access to /dev/kvm (add yourself to the kvm group, then log in again)"
  fi
  avail=0
  if [ -r /proc/meminfo ]; then
    while read -r key val _; do
      case $key in MemAvailable:|SwapFree:) avail=$((avail + val / 1024)) ;; esac
    done < /proc/meminfo
  fi
  [ "$avail" -ge 6144 ] || problems="$problems
  only ${avail} MB of free memory plus swap, 6144 MB needed (the guest takes ${MEM} MB)"
  if command -v df >/dev/null 2>&1; then
    probe=$WORK
    while [ ! -d "$probe" ] && [ "$probe" != / ]; do probe=${probe%/*}; [ -n "$probe" ] || probe=/; done
    free_kb=$(df -Pk "$probe" | { read -r _; read -r _ _ _ a _; printf '%s' "$a"; })
    [ "${free_kb:-0}" -ge 26214400 ] || problems="$problems
  less than 25 GB free under $probe"
  fi
  [ -z "$problems" ] && return 0
  printf 'vm-fresh-install: this host cannot run the test:%s\n' "$problems" >&2
  printf 'Install what is missing with:\n  sudo apt install qemu-system-x86 qemu-utils genisoimage openssh-client curl coreutils python3\n' >&2
  [ "$DRY" = 1 ] && { printf '(dry run: carrying on)\n' >&2; return 0; }
  return 2
}

check_prereqs || exit $?

# Everything below goes through step()/note() so a dry run prints the same list a real run executes.
step() { # name, then the command
  name=$1; shift
  if [ "$DRY" = 1 ]; then log "would run: $name"; return 0; fi
  log "== $name"
  rc=0
  "$@" >> "$LOG" 2>&1 || rc=$?
  log "   exit=$rc"
  SUMMARY="$SUMMARY
$name: exit $rc"
  [ "$rc" = 0 ] || FAILED=$((FAILED + 1))
  return 0
}
note() { log "NOTE (outside the guide): $*"; }

gx() { secs=$1; shift
  timeout "$secs" ssh -i "$RUN/key" -p "$PORT" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile="$RUN/kh" -o BatchMode=yes -o ConnectTimeout=5 -o LogLevel=ERROR \
    "$GUSER@127.0.0.1" "$@"; }
g() { gx 120 "$@"; }
gstep() { name=$1; secs=$2; shift 2; step "$name" gx "$secs" "$@"; }

fetch_image() {
  mkdir -p "$WORK"
  curl -fsSL "$IMAGE_BASE/SHA256SUMS" -o "$WORK/SHA256SUMS" || return 1
  want=$(grep " \*$IMAGE\$" "$WORK/SHA256SUMS" | { read -r h _; printf '%s' "$h"; })
  [ -n "$want" ] || { echo "no $IMAGE line in SHA256SUMS"; return 1; }
  have=
  [ -f "$WORK/$IMAGE" ] && have=$(sha256sum "$WORK/$IMAGE" | { read -r h _; printf '%s' "$h"; })
  if [ "$have" != "$want" ]; then
    # Download beside the cache and rename only a verified file, so a cut transfer never poses as the image.
    curl -fL --retry 3 -C - "$IMAGE_BASE/$IMAGE" -o "$WORK/$IMAGE.part" || return 1
    got=$(sha256sum "$WORK/$IMAGE.part" | { read -r h _; printf '%s' "$h"; })
    [ "$got" = "$want" ] || { echo "checksum mismatch: $got != $want"; rm -f "$WORK/$IMAGE.part"; return 1; }
    mv "$WORK/$IMAGE.part" "$WORK/$IMAGE"
  fi
  echo "image verified: $want"
}

make_seed() {
  # A fresh key per run: no credential outlives the guest.
  ssh-keygen -q -t ed25519 -N '' -C pronis-vm-test -f "$RUN/key" || return 1
  printf 'instance-id: pronis-vmtest-%s\nlocal-hostname: pronis-vmtest\n' "$STAMP" > "$RUN/meta-data"
  printf '#cloud-config\nusers:\n  - name: %s\n    shell: /bin/bash\n    sudo: ALL=(ALL) NOPASSWD:ALL\n    ssh_authorized_keys:\n      - %s\n' \
    "$GUSER" "$(cat "$RUN/key.pub")" > "$RUN/user-data"
  case $seed_tool in
    cloud-localds) cloud-localds "$RUN/seed.iso" "$RUN/user-data" "$RUN/meta-data" ;;
    xorriso) xorriso -as mkisofs -output "$RUN/seed.iso" -volid cidata -joliet -rock "$RUN/user-data" "$RUN/meta-data" ;;
    *) "$seed_tool" -output "$RUN/seed.iso" -volid cidata -joliet -rock "$RUN/user-data" "$RUN/meta-data" ;;
  esac
}

boot() {
  qemu-img create -q -f qcow2 -b "$WORK/$IMAGE" -F qcow2 "$RUN/overlay.qcow2" 60G || return 1
  qemu-system-x86_64 -enable-kvm -cpu host -m "$MEM" -smp 4 \
    -drive file="$RUN/overlay.qcow2",if=virtio -drive file="$RUN/seed.iso",format=raw,if=virtio \
    -netdev user,id=n0,hostfwd=tcp:127.0.0.1:"$PORT"-:22 -device virtio-net,netdev=n0 \
    -display none -daemonize -pidfile "$RUN/qemu.pid" -serial file:"$RUN/serial.log"
}

wait_ssh() { # a guest that never answers must not hang the run
  end=$(( $(date +%s) + 300 ))
  until g true 2>/dev/null; do
    [ "$(date +%s)" -lt "$end" ] || { echo "no SSH within 300 s; see $RUN/serial.log"; return 1; }
    sleep 5
  done
}

stop_vm() {
  [ -f "$RUN/qemu.pid" ] || return 0
  pid=$(cat "$RUN/qemu.pid")
  g 'sudo poweroff' >/dev/null 2>&1 || true
  i=0
  while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 30 ]; do sleep 2; i=$((i + 1)); done
  kill -0 "$pid" 2>/dev/null && kill "$pid" 2>/dev/null || true
}

cleanup() {
  [ "$KEEP" = 1 ] && return 0
  stop_vm
  rm -f "$RUN/overlay.qcow2" "$RUN/seed.iso"
}

probe() {
  py=${PRONIS_VM_PYTHON:-python3}
  if ! "$py" -c 'import playwright' 2>/dev/null; then
    echo "playwright not importable by $py: set PRONIS_VM_PYTHON to an interpreter that has it"; return 1
  fi
  ssh -i "$RUN/key" -p "$PORT" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile="$RUN/kh" \
    -o BatchMode=yes -o ExitOnForwardFailure=yes -o ControlMaster=yes -o ControlPath="$RUN/tunnel.sock" \
    -f -N -L 28704:127.0.0.1:18704 -L 28700:127.0.0.1:18700 "$GUSER@127.0.0.1" || return 1
  rc=0
  PRONIS_VM_TOKEN=$(g 'cat ~/.config/hai/tokens/cockpit') PRONIS_VM_CHAT=$MODEL \
    "$py" -I "$SELF_DIR/vm_probe.py" http://127.0.0.1:28704 ws://127.0.0.1:28700 || rc=$?
  ssh -o ControlPath="$RUN/tunnel.sock" -O exit "$GUSER@127.0.0.1" >/dev/null 2>&1 || true
  return $rc
}

if [ "$DRY" = 1 ]; then
  log "vm-fresh-install dry run: work dir $WORK, guest ${MEM} MB, clone $REPO"
  step "download and verify $IMAGE against SHA256SUMS (cached)" true
  step "generate a throwaway ssh key and cloud-init seed" true
  step "create a fresh 60G overlay and boot headless (qemu, KVM, user networking)" true
  step "wait up to 300 s for SSH, then cloud-init status --wait" true
  step "guest: 4 GB swap file (the 4 GB guest swaps otherwise)" true
  step "guest: apt update, the guide's three package lines, rustup" true
  step "guest: loginctl enable-linger, git config user.name/email" true
  step "guest: git clone $REPO (tutorial step 1)" true
  step "guest: machine/install/install.sh (tutorial step 3)" true
  [ "$MODEL" = 1 ] && step "guest: machine/install/model-backend.sh (tutorial step 4)" true
  step "guest: systemctl --user enable --now pronis.target, wait for :18704 (step 5)" true
  step "guest: machine/boot/haictl.py status and machine/doctor/hai-doctor (step 6)" true
  [ "$PROBE" = 1 ] && step "host: SSH tunnel 28704/28700, headless cockpit probe (vm_probe.py)" true
  [ "$KEEP" = 1 ] || step "power off by pidfile, remove the overlay (the cached image stays)" true
  log "dry run: nothing was downloaded or booted"
  exit 0
fi

STAMP=$(date +%Y%m%d-%H%M%S)
RUN=$WORK/run-$STAMP
mkdir -p "$RUN"
LOG=$RUN/log.txt
PORT=${PRONIS_VM_SSH_PORT:-$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')}
log "vm-fresh-install $STAMP: run dir $RUN, ssh port $PORT"
trap cleanup EXIT

step "download and verify $IMAGE" fetch_image
[ "$FAILED" = 0 ] || { log "no image, stopping"; exit 1; }
step "seed with a throwaway key" make_seed
step "boot headless" boot
step "wait for SSH" wait_ssh
[ "$FAILED" = 0 ] || { log "guest did not come up, stopping"; exit 1; }

gstep "cloud-init finished" 600 'cloud-init status --wait'
note "4 GB swap file: the guide says a 4 GB guest needs one, but gives no command"
gstep "swap file" 120 'sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile'
note "apt update and -y: a cloud image ships no package lists, and no one is there to answer"
gstep "apt update" 300 'sudo apt-get update'
gstep "apt: installer prerequisites" 900 'sudo DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-dev pkg-config libcairo2-dev libgirepository1.0-dev'
gstep "apt: server image extras" 900 'sudo DEBIAN_FRONTEND=noninteractive apt-get install -y curl unzip nodejs npm tmux ffmpeg'
gstep "rustup" 600 "curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y"
gstep "linger and git author" 60 'sudo loginctl enable-linger "$USER" && git config --global user.name "Pronis VM Test" && git config --global user.email vmtest@example.invalid'
gstep "clone (tutorial step 1)" 600 "git clone $REPO $CLONE"
gstep "install.sh (tutorial step 3)" 3000 ". \"\$HOME/.cargo/env\" && cd $CLONE && machine/install/install.sh"
[ "$MODEL" = 1 ] && gstep "model-backend.sh (tutorial step 4)" 3000 "cd $CLONE && machine/install/model-backend.sh"
gstep "start (tutorial step 5)" 300 "systemctl --user enable --now pronis.target && i=0; until curl -sf -o /dev/null http://127.0.0.1:18704/ || [ \$i -ge 60 ]; do sleep 3; i=\$((i+1)); done; curl -sf -o /dev/null http://127.0.0.1:18704/"
gstep "haictl status (tutorial step 6)" 120 "cd $CLONE && machine/boot/haictl.py status"
note "the doctor exits non-zero on a guest with no desktop (window inactive, no vault, launchers missing): read its rows, the guide lists the expected ones"
gstep "hai-doctor (tutorial step 6)" 300 "cd $CLONE && machine/doctor/hai-doctor"
[ "$PROBE" = 1 ] && step "cockpit probe through the tunnel" probe

log "---- summary$SUMMARY"
log "failed steps: $FAILED (the doctor's own exit counts; compare its rows with the guide's expected list)"
if [ "$KEEP" = 1 ]; then
  log "guest left running: ssh -i $RUN/key -p $PORT -o UserKnownHostsFile=$RUN/kh $GUSER@127.0.0.1 ; stop it with: kill \$(cat $RUN/qemu.pid)"
fi
log "log: $LOG"
[ "$FAILED" = 0 ]
