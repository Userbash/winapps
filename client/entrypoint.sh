#!/bin/bash
# WinApps Client Entrypoint
# Handles FreeRDP connection to Windows VM

set -euo pipefail

# Configuration (can be overridden by environment)
RDP_IP="${RDP_IP:-127.0.0.1}"
RDP_PORT="${RDP_PORT:-3389}"
RDP_USER="${RDP_USER:-WinApps}"
RDP_PASS="${RDP_PASS:-winapps}"
RDP_DOMAIN="${RDP_DOMAIN:-}"
RDP_FLAGS="${RDP_FLAGS:-}"

# Application to launch (passed as argument)
APP="${1:-explorer}"
shift || true
APP_ARGS="$*"

# Build FreeRDP command
build_freerdp_cmd() {
    local cmd="xfreerdp3"

    # Connection settings
    cmd+=" /v:${RDP_IP}:${RDP_PORT}"
    cmd+=" /u:${RDP_USER}"
    cmd+=" /p:${RDP_PASS}"

    # Domain if specified
    [[ -n "${RDP_DOMAIN}" ]] && cmd+=" /d:${RDP_DOMAIN}"

    # Graphics settings for seamless mode
    cmd+=" /dynamic-resolution"
    cmd+=" /gfx:AVC444"
    cmd+=" /gfx-h264:AVC444"
    cmd+=" +clipboard"
    cmd+=" +home-drive"

    # Audio redirection via Pipewire
    cmd+=" /audio-mode:0"
    cmd+=" /sound:sys:pulse"
    cmd+=" /microphone:sys:pulse"

    # Security settings
    cmd+=" /cert:ignore"
    cmd+=" /sec:nla"

    # Application execution (RemoteApp style)
    if [[ "${APP}" != "desktop" && "${APP}" != "explorer" ]]; then
        cmd+=" /app:\"${APP}\""
        [[ -n "${APP_ARGS}" ]] && cmd+=" /app-cmd:\"${APP_ARGS}\""
    fi

    # Additional custom flags
    [[ -n "${RDP_FLAGS}" ]] && cmd+=" ${RDP_FLAGS}"

    echo "${cmd}"
}

# Wait for RDP to be available
wait_for_rdp() {
    local max_attempts=30
    local attempt=0

    echo "Waiting for RDP on ${RDP_IP}:${RDP_PORT}..."

    while [[ $attempt -lt $max_attempts ]]; do
        if nc -z "${RDP_IP}" "${RDP_PORT}" 2>/dev/null; then
            echo "RDP is available!"
            return 0
        fi
        ((attempt++))
        sleep 2
    done

    echo "ERROR: RDP not available after ${max_attempts} attempts"
    notify-send -u critical "WinApps" "Cannot connect to Windows VM" 2>/dev/null || true
    return 1
}

# Main execution
main() {
    # Verify RDP is reachable
    if ! wait_for_rdp; then
        exit 1
    fi

    # Build and execute FreeRDP command
    local freerdp_cmd
    freerdp_cmd=$(build_freerdp_cmd)

    echo "Launching: ${APP}"
    echo "Command: ${freerdp_cmd}"

    # Execute FreeRDP
    eval "${freerdp_cmd}"
}

main "$@"
