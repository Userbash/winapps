#!/bin/bash
# =============================================================================
# WinApps Launcher Script
# Generic wrapper for running Windows applications via Podman container
# Designed for Fedora Silverblue/Bazzite with Wayland and Pipewire
# =============================================================================

set -euo pipefail

# =============================================================================
# Configuration
# =============================================================================

# Container image name
WINAPPS_IMAGE="${WINAPPS_IMAGE:-winapps-client:latest}"

# RDP connection settings (should match vm/compose.yaml)
RDP_IP="${RDP_IP:-127.0.0.1}"
RDP_PORT="${RDP_PORT:-3389}"
RDP_USER="${RDP_USER:-WinApps}"
RDP_PASS="${RDP_PASS:-winapps}"

# Runtime directories
XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

# Application to run (default: explorer)
APP="${1:-explorer}"
shift 2>/dev/null || true
APP_ARGS="$*"

# =============================================================================
# Helper Functions
# =============================================================================

log_info() {
    echo "[WinApps] $*"
}

log_error() {
    echo "[WinApps] ERROR: $*" >&2
}

check_dependencies() {
    if ! command -v podman &>/dev/null; then
        log_error "Podman is not installed"
        notify-send -u critical "WinApps" "Podman is not installed" 2>/dev/null || true
        exit 1
    fi
}

check_image() {
    if ! podman image exists "${WINAPPS_IMAGE}" 2>/dev/null; then
        log_error "Container image '${WINAPPS_IMAGE}' not found"
        log_error "Run 'python scripts/setup.py --client' to build it"
        notify-send -u critical "WinApps" "Client container not built" 2>/dev/null || true
        exit 1
    fi
}

check_rdp() {
    if ! timeout 2 bash -c "echo >/dev/tcp/${RDP_IP}/${RDP_PORT}" 2>/dev/null; then
        log_error "RDP not available at ${RDP_IP}:${RDP_PORT}"
        log_error "Make sure the Windows VM is running"
        notify-send -u critical "WinApps" "Windows VM not running" 2>/dev/null || true
        exit 1
    fi
}

# =============================================================================
# Build Podman Run Command
# =============================================================================

build_podman_cmd() {
    local cmd="podman run --rm"

    # User namespace mapping (critical for file permissions)
    # cmd+=" --userns=keep-id"

    # Host networking for RDP access to 127.0.0.1
    # cmd+=" --network=host"

    # ==========================================================================
    # Wayland Support
    # ==========================================================================
    if [[ -S "${XDG_RUNTIME_DIR}/${WAYLAND_DISPLAY}" ]]; then
        cmd+=" -v ${XDG_RUNTIME_DIR}/${WAYLAND_DISPLAY}:${XDG_RUNTIME_DIR}/${WAYLAND_DISPLAY}:Z"
        cmd+=" -e WAYLAND_DISPLAY=${WAYLAND_DISPLAY}"
    fi

    # XDG_RUNTIME_DIR passthrough
    cmd+=" -e XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR}"

    # ==========================================================================
    # X11 Fallback (for Xwayland or pure X11 sessions)
    # ==========================================================================
    if [[ -d /tmp/.X11-unix ]]; then
        cmd+=" -v /tmp/.X11-unix:/tmp/.X11-unix:Z"
        cmd+=" -e DISPLAY=${DISPLAY:-:0}"
    fi

    # ==========================================================================
    # Pipewire Audio Support
    # ==========================================================================
    # Pipewire socket
    if [[ -S "${XDG_RUNTIME_DIR}/pipewire-0" ]]; then
        cmd+=" -v ${XDG_RUNTIME_DIR}/pipewire-0:${XDG_RUNTIME_DIR}/pipewire-0:Z"
    fi

    # PulseAudio socket (Pipewire provides this for compatibility)
    if [[ -d "${XDG_RUNTIME_DIR}/pulse" ]]; then
        cmd+=" -v ${XDG_RUNTIME_DIR}/pulse:${XDG_RUNTIME_DIR}/pulse:Z"
    fi

    # ==========================================================================
    # GPU Acceleration (DRI devices)
    # ==========================================================================
    if [[ -d /dev/dri ]]; then
        cmd+=" --device=/dev/dri:/dev/dri"
    fi

    # ==========================================================================
    # Home Directory Access (for file sharing)
    # ==========================================================================
    cmd+=" -v ${HOME}:${HOME}:Z"
    cmd+=" -e HOME=${HOME}"

    # ==========================================================================
    # SELinux Compatibility
    # ==========================================================================
    cmd+=" --security-opt=label=type:container_runtime_t"

    # ==========================================================================
    # RDP Connection Environment Variables
    # ==========================================================================
    cmd+=" -e RDP_IP=${RDP_IP}"
    cmd+=" -e RDP_PORT=${RDP_PORT}"
    cmd+=" -e RDP_USER=${RDP_USER}"
    cmd+=" -e RDP_PASS=${RDP_PASS}"

    # ==========================================================================
    # Additional Environment from config file
    # ==========================================================================
    local config_file="${HOME}/.config/winapps/winapps.conf"
    if [[ -f "${config_file}" ]]; then
        # Source additional RDP flags if defined
        local rdp_flags
        rdp_flags=$(grep -E "^RDP_FLAGS=" "${config_file}" 2>/dev/null | cut -d'=' -f2- | tr -d '"' || true)
        if [[ -n "${rdp_flags}" ]]; then
            cmd+=" -e RDP_FLAGS=${rdp_flags}"
        fi
    fi

    # ==========================================================================
    # Container Image and Application
    # ==========================================================================
    cmd+=" ${WINAPPS_IMAGE}"
    cmd+=" ${APP}"

    # Application arguments
    if [[ -n "${APP_ARGS}" ]]; then
        cmd+=" ${APP_ARGS}"
    fi

    echo "${cmd}"
}

# =============================================================================
# Main Execution
# =============================================================================

main() {
    log_info "Launching ${APP}..."

    # Pre-flight checks
    check_dependencies
    check_image
    check_rdp

    # Build and execute the podman command
    local podman_cmd
    podman_cmd=$(build_podman_cmd)

    # Debug output (can be enabled with DEBUG=1)
    if [[ "${DEBUG:-0}" == "1" ]]; then
        log_info "Podman command:"
        echo "${podman_cmd}" | tr ' ' '\n' | grep -v '^$'
    fi

    # Execute
    eval "${podman_cmd}"
}

# =============================================================================
# Entry Point
# =============================================================================

main "$@"
