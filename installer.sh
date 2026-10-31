#!/usr/bin/env bash
# Saver installer: creates the project-local venv and installs Saver into it.
# Never installs system packages and never touches data/.
set -euo pipefail
HERE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
cd "$HERE"

VENV="$HERE/.venv"
RECREATE=0
DEV=1
CHECK=0
DESKTOP=0
UNINSTALL_DESKTOP=0
PY=""
DESKTOP_FILE="$HOME/.local/share/applications/saver.desktop"

log() { printf '[saver-install] %s\n' "$*"; }
die() {
  printf '[saver-install] ERROR: %s\n' "$*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Usage: ./installer.sh [--recreate] [--no-dev] [--check] [--desktop] [--uninstall-desktop] [-h|--help]
  (no flags)           create .venv if missing, install/upgrade deps (incl. dev), create data/, smoke-test
  --recreate           delete .venv first (NEVER touches data/)
  --no-dev             install runtime deps only
  --check              after install, run .venv/bin/pytest -q
  --desktop            also write ~/.local/share/applications/saver.desktop
  --uninstall-desktop  remove that desktop file and exit
EOF
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --recreate) RECREATE=1 ;;
      --no-dev) DEV=0 ;;
      --check) CHECK=1 ;;
      --desktop) DESKTOP=1 ;;
      --uninstall-desktop) UNINSTALL_DESKTOP=1 ;;
      -h | --help)
        usage
        exit 0
        ;;
      *)
        usage >&2
        die "unknown option: $1"
        ;;
    esac
    shift
  done
}

sanity() {
  if [[ $EUID -eq 0 ]]; then
    die "run as your normal user, not root"
  fi
  [[ -f "$HERE/pyproject.toml" && -f "$HERE/saver" ]] ||
    die "pyproject.toml and saver not found in $HERE; is this the Saver project folder?"
}

uninstall_desktop() {
  if [[ -f "$DESKTOP_FILE" ]]; then
    rm -f -- "$DESKTOP_FILE"
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
    log "Removed $DESKTOP_FILE"
  else
    log "No desktop file at $DESKTOP_FILE"
  fi
}

pick_python() {
  local c
  for c in ${SAVER_PYTHON:+"$SAVER_PYTHON"} python3.14 python3; do
    command -v "$c" >/dev/null 2>&1 || continue
    "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,14) else 1)' 2>/dev/null || continue
    "$c" -c 'import ensurepip, venv' 2>/dev/null || continue
    PY="$c"
    log "Using Python: $(command -v "$c") ($("$c" -c 'import platform; print(platform.python_version())'))"
    return 0
  done
  die "Python >= 3.14 with venv/ensurepip is required. On Arch/CachyOS: sudo pacman -S python"
}

recreate_venv() {
  [[ "$VENV" == "$HERE/.venv" && "$VENV" == */.venv ]] || die "refusing to delete unexpected path: $VENV"
  if [[ -e "$VENV" ]]; then
    log "Removing $VENV"
    rm -rf -- "$VENV"
  fi
}

ensure_venv() {
  if [[ ! -e "$VENV/bin/python" ]]; then
    log "Creating venv in $VENV"
    "$PY" -m venv "$VENV"
  elif ! "$VENV/bin/python" -c 'import sys' >/dev/null 2>&1; then
    die "venv is broken; re-run with --recreate"
  fi
}

install_deps() {
  log "Upgrading pip"
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  if [[ $DEV -eq 1 ]]; then
    log "Installing Saver (editable) with dev dependencies"
    "$VENV/bin/python" -m pip install --quiet -e ".[dev]"
  else
    log "Installing Saver (editable), runtime dependencies only"
    "$VENV/bin/python" -m pip install --quiet -e .
  fi
}

make_data_dir() {
  mkdir -p "$HERE/data"
}

smoke_test() {
  local out
  if ! out="$("$VENV/bin/python" -c 'import PySide6.QtWidgets, saver; print("saver", saver.__version__, "PySide6", PySide6.__version__)' 2>&1)"; then
    printf '%s\n' "$out" >&2
    die "Qt failed to import; see the error above"
  fi
  log "Smoke test OK: $out"
}

run_checks() {
  log "Running tests"
  local rc=0
  "$VENV/bin/pytest" -q || rc=$?
  return "$rc"
}

write_desktop() {
  mkdir -p "$(dirname "$DESKTOP_FILE")"
  cat >"$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Saver
Comment=Game save backups
Exec=$HERE/saver
Icon=document-save
Terminal=false
Categories=Utility;
EOF
  update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
  log "Wrote $DESKTOP_FILE"
}

main() {
  parse_args "$@"
  sanity
  if [[ $UNINSTALL_DESKTOP -eq 1 ]]; then
    uninstall_desktop
    exit 0
  fi
  pick_python
  if [[ $RECREATE -eq 1 ]]; then
    recreate_venv
  fi
  ensure_venv
  install_deps
  make_data_dir
  smoke_test
  local rc=0
  if [[ $CHECK -eq 1 ]]; then
    run_checks || rc=$?
  fi
  if [[ $DESKTOP -eq 1 ]]; then
    write_desktop
  fi
  log "Installed. Run: $HERE/saver   (CLI: $HERE/saver --help)"
  exit "$rc"
}

main "$@"
