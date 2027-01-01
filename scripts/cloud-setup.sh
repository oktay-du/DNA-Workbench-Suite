#!/usr/bin/env bash
# DNA Workbench Suite — reproducible Linux Cloud Agent bootstrap.
# Idempotent. Discovers the repository root from this script's location.
# Does not download personal data, model caches or proprietary datasets.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

MIN_FREE_GIB="${DNA_CLOUD_MIN_FREE_GIB:-8}"
NODE_VERSION="${DNA_CLOUD_NODE_VERSION:-26.13.0}"
# nodejs.org SHASUMS256.txt for v26.13.0 — linux-x64 / linux-arm64
NODE_SHA256_X64="${DNA_CLOUD_NODE_SHA256_X64:-${DNA_CLOUD_NODE_SHA256:-d28a96af6c38596f6d9d97c0ee531c13d238d757742387d1928de822d959e997}}"
NODE_SHA256_ARM64="${DNA_CLOUD_NODE_SHA256_ARM64:-406fe3fbde1c054adff8b297c16fdb5af6659db327c1ac8acd46b56ef1af9a92}"
BUN_VERSION="${DNA_CLOUD_BUN_VERSION:-1.4.5}"
# oven-sh/bun release bun-v1.4.5 — bun-linux-x64.zip / bun-linux-aarch64.zip
BUN_SHA256_X64="${DNA_CLOUD_BUN_SHA256_X64:-94559b3b528995a49452f9f2404cec74f2efd7d06e0a000a8cd214b02c3666eb}"
BUN_SHA256_ARM64="${DNA_CLOUD_BUN_SHA256_ARM64:-18656a3bf0ea5641f5796ae4213b75255579a70a0fded2f337933785568cdf84}"
RUST_TOOLCHAIN="${DNA_CLOUD_RUST_TOOLCHAIN:-1.92.0}"

log() { printf '[cloud-setup] %s\n' "$*"; }
fail() { printf '[cloud-setup] ERROR: %s\n' "$*" >&2; exit 1; }

require_free_space() {
  local avail_kib
  avail_kib="$(df -Pk "${REPO_ROOT}" | awk 'NR==2 {print $4}')"
  local avail_gib
  avail_gib="$(awk -v kib="${avail_kib}" 'BEGIN {printf "%.1f", kib/1024/1024}')"
  log "Free space on ${REPO_ROOT}: ${avail_gib} GiB (minimum ${MIN_FREE_GIB} GiB)"
  awk -v avail="${avail_gib}" -v need="${MIN_FREE_GIB}" 'BEGIN {exit !(avail+0 >= need+0)}' \
    || fail "Need at least ${MIN_FREE_GIB} GiB free before installs or builds"
}

ensure_path_dir() {
  mkdir -p "${HOME}/.local/bin"
  export PATH="${HOME}/.local/bin:/usr/local/bin:${PATH}"
}

install_python_deps() {
  log "Installing Python synthetic-test and quality dependencies"
  # --ignore-installed avoids failing when a distro packaging wheel lacks RECORD.
  if command -v sudo >/dev/null 2>&1; then
    sudo python3 -m pip install --disable-pip-version-check --break-system-packages \
      --ignore-installed -r tools/requirements/requirements-dev.txt
    sudo python3 -m pip install --disable-pip-version-check --break-system-packages \
      --require-hashes -r tools/requirements/requirements-quality.txt
  else
    python3 -m pip install --disable-pip-version-check --user \
      --ignore-installed -r tools/requirements/requirements-dev.txt
    python3 -m pip install --disable-pip-version-check --user \
      --require-hashes -r tools/requirements/requirements-quality.txt
  fi
}

install_node() {
  ensure_path_dir
  if "${HOME}/.local/bin/node" --version 2>/dev/null | grep -qx "v${NODE_VERSION}"; then
    log "Node ${NODE_VERSION} already present"
    return
  fi
  local arch asset sha
  arch="$(uname -m)"
  case "${arch}" in
    x86_64|amd64)
      asset="linux-x64"
      sha="${NODE_SHA256_X64}"
      ;;
    aarch64|arm64)
      asset="linux-arm64"
      sha="${NODE_SHA256_ARM64}"
      ;;
    *)
      fail "Unsupported architecture for Node install: ${arch}"
      ;;
  esac
  [[ -n "${sha}" ]] || fail "Pinned Node SHA-256 is empty for ${asset}"
  log "Installing Node ${NODE_VERSION} (${asset})"
  local tmp
  tmp="$(mktemp)"
  curl --proto '=https' --tlsv1.2 -fsSL \
    "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-${asset}.tar.xz" \
    -o "${tmp}"
  echo "${sha}  ${tmp}" | sha256sum -c --strict
  if command -v sudo >/dev/null 2>&1; then
    sudo mkdir -p /usr/local/lib/nodejs
    sudo tar -xJf "${tmp}" -C /usr/local/lib/nodejs --strip-components=1
    for bin in node npm npx corepack; do
      ln -sfn "/usr/local/lib/nodejs/bin/${bin}" "${HOME}/.local/bin/${bin}"
    done
  else
    mkdir -p "${HOME}/.local/nodejs"
    tar -xJf "${tmp}" -C "${HOME}/.local/nodejs" --strip-components=1
    for bin in node npm npx corepack; do
      ln -sfn "${HOME}/.local/nodejs/bin/${bin}" "${HOME}/.local/bin/${bin}"
    done
  fi
  rm -f "${tmp}"
}

install_quality_node_modules() {
  ensure_path_dir
  if [[ -d tools/quality/node_modules ]]; then
    log "tools/quality/node_modules present; refreshing with npm ci when lock exists"
  fi
  if [[ -f tools/quality/package-lock.json ]]; then
    npm ci --prefix tools/quality --ignore-scripts --no-audit --no-fund
  else
    npm install --prefix tools/quality --ignore-scripts --no-audit --no-fund
  fi
}

link_bun() {
  local target="$1"
  [[ -x "${target}" ]] || fail "Bun binary missing at ${target}"
  # ~/.local/bin is first on PATH, so the pin must live there. Also link
  # /usr/local/bin when sudo exists for shells that do not prepend ~/.local/bin.
  mkdir -p "${HOME}/.local/bin"
  ln -sfn "${target}" "${HOME}/.local/bin/bun"
  if command -v sudo >/dev/null 2>&1; then
    sudo ln -sfn "${target}" /usr/local/bin/bun
  fi
  hash -r
}

install_bun() {
  ensure_path_dir
  local installed=0
  if [[ -x "${HOME}/.bun/bin/bun" ]] \
    && "${HOME}/.bun/bin/bun" --version 2>/dev/null | grep -qx "${BUN_VERSION}"; then
    log "Bun ${BUN_VERSION} already present in ${HOME}/.bun/bin"
    link_bun "${HOME}/.bun/bin/bun"
    installed=1
  elif command -v bun >/dev/null 2>&1 && bun --version 2>/dev/null | grep -qx "${BUN_VERSION}"; then
    local existing
    existing="$(command -v bun)"
    log "Bun ${BUN_VERSION} already on PATH at ${existing}"
    installed=1
  else
    if command -v bun >/dev/null 2>&1; then
      log "Replacing Bun $(bun --version) with pinned ${BUN_VERSION}"
    fi
    command -v curl >/dev/null 2>&1 || fail "curl is required to download Bun"
    command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required to verify Bun"
    command -v unzip >/dev/null 2>&1 || fail "unzip is required to extract Bun"
    local arch asset sha
    arch="$(uname -m)"
    case "${arch}" in
      x86_64|amd64)
        asset="bun-linux-x64.zip"
        sha="${BUN_SHA256_X64}"
        ;;
      aarch64|arm64)
        asset="bun-linux-aarch64.zip"
        sha="${BUN_SHA256_ARM64}"
        ;;
      *)
        fail "Unsupported architecture for Bun install: ${arch}"
        ;;
    esac
    [[ -n "${sha}" ]] || fail "Pinned Bun SHA-256 is empty for ${asset}"
    log "Installing Bun ${BUN_VERSION} from GitHub release (${asset})"
    local tmpdir zipfile
    tmpdir="$(mktemp -d)"
    zipfile="${tmpdir}/${asset}"
    curl --proto '=https' --tlsv1.2 -fsSL \
      "https://github.com/oven-sh/bun/releases/download/bun-v${BUN_VERSION}/${asset}" \
      -o "${zipfile}"
    echo "${sha}  ${zipfile}" | sha256sum -c --strict
    unzip -q -o "${zipfile}" -d "${tmpdir}"
    local extracted
    extracted="$(find "${tmpdir}" -type f -name bun | head -n 1)"
    [[ -n "${extracted}" && -f "${extracted}" ]] || fail "Bun binary missing after unzip"
    mkdir -p "${HOME}/.bun/bin"
    install -m 0755 "${extracted}" "${HOME}/.bun/bin/bun"
    rm -rf "${tmpdir}"
    link_bun "${HOME}/.bun/bin/bun"
    installed=1
  fi
  [[ "${installed}" -eq 1 ]] || fail "Bun ${BUN_VERSION} was not installed"
  command -v bun >/dev/null 2>&1 || fail "Bun is not on PATH after install"
  bun --version 2>/dev/null | grep -qx "${BUN_VERSION}" \
    || fail "Bun on PATH is $(bun --version 2>/dev/null || echo unknown); required pin is ${BUN_VERSION}"
  if [[ -f tools/quality/bun.lock ]]; then
    log "Verifying Bun lock contract when available"
    (cd tools/quality && bun install --frozen-lockfile) || \
      log "Bun install with frozen lock skipped or incomplete; npm modules remain authoritative for quality"
  fi
}

ensure_rust() {
  if ! command -v rustc >/dev/null 2>&1 || ! command -v cargo >/dev/null 2>&1; then
    log "Rust toolchain missing; install rustup ${RUST_TOOLCHAIN} when Phase B starts"
    return
  fi
  local have
  have="$(rustc --version 2>/dev/null || true)"
  log "Rust present: ${have} (pin target ${RUST_TOOLCHAIN})"
}

print_versions() {
  ensure_path_dir
  log "Repository: ${REPO_ROOT}"
  log "python3: $(python3 --version 2>&1)"
  log "node: $(node --version 2>&1 || echo missing)"
  log "npm: $(npm --version 2>&1 || echo missing)"
  log "bun: $(bun --version 2>&1 || echo missing)"
  log "ruff: $(ruff --version 2>&1 || echo missing)"
  log "rustc: $(rustc --version 2>&1 || echo missing)"
  log "cargo: $(cargo --version 2>&1 || echo missing)"
}

main() {
  require_free_space
  ensure_path_dir
  install_python_deps
  install_node
  install_quality_node_modules
  install_bun
  ensure_rust
  print_versions
  log "Cloud setup finished"
}

main "$@"
