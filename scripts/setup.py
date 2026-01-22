#!/usr/bin/env python3
"""
WinApps Podman Orchestrator
Main setup script for deploying WinApps on Fedora Silverblue/Bazzite

This script:
1. Performs pre-flight checks (KVM, Podman)
2. Deploys the Windows VM container
3. Builds the FreeRDP client container
4. Generates WinApps configuration
5. Creates desktop shortcuts for Windows applications
"""

import os
import sys
import subprocess
import socket
import time
import shutil
import json
from pathlib import Path
from typing import Optional, List, Dict

# =============================================================================
# Configuration
# =============================================================================

class Config:
    """Central configuration for WinApps deployment."""

    # Project paths
    PROJECT_ROOT = Path(__file__).parent.parent.resolve()
    VM_DIR = PROJECT_ROOT / "vm"
    CLIENT_DIR = PROJECT_ROOT / "client"
    SCRIPTS_DIR = PROJECT_ROOT / "scripts"

    # User paths
    HOME = Path.home()
    CONFIG_DIR = HOME / ".config" / "winapps"
    DATA_DIR = HOME / ".local" / "share" / "winapps"
    STORAGE_DIR = DATA_DIR / "storage"
    DESKTOP_DIR = HOME / ".local" / "share" / "applications"
    ICONS_DIR = HOME / ".local" / "share" / "icons" / "hicolor"

    # Container settings
    WINDOWS_CONTAINER = "winapps-windows"
    CLIENT_IMAGE = "winapps-client:latest"

    # RDP settings (must match vm/compose.yaml)
    RDP_IP = "127.0.0.1"
    RDP_PORT = 3389
    RDP_USER = "WinApps"
    RDP_PASS = "winapps"

    # Timeouts
    RDP_WAIT_TIMEOUT = 600  # 10 minutes for Windows to boot
    RDP_CHECK_INTERVAL = 5


# =============================================================================
# Utilities
# =============================================================================

def print_header(msg: str) -> None:
    """Print a formatted header."""
    print(f"\n{'='*60}")
    print(f"  {msg}")
    print(f"{'='*60}\n")


def print_step(msg: str) -> None:
    """Print a step indicator."""
    print(f"[*] {msg}")


def print_success(msg: str) -> None:
    """Print success message."""
    print(f"[+] {msg}")


def print_error(msg: str) -> None:
    """Print error message."""
    print(f"[!] ERROR: {msg}", file=sys.stderr)


def print_warning(msg: str) -> None:
    """Print warning message."""
    print(f"[~] WARNING: {msg}")


def run_cmd(cmd: List[str], capture: bool = False, check: bool = True, env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    """Run a shell command."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=capture,
            text=True,
            check=check,
            env=env
        )
        return result
    except subprocess.CalledProcessError as e:
        if capture:
            print_error(f"Command failed: {' '.join(cmd)}")
            if e.stdout:
                print(f"stdout: {e.stdout}")
            if e.stderr:
                print(f"stderr: {e.stderr}")
        raise


# =============================================================================
# Pre-flight Checks
# =============================================================================

def check_kvm_access() -> bool:
    """Verify user has KVM access."""
    print_step("Checking KVM access...")

    # Check if /dev/kvm exists
    if not Path("/dev/kvm").exists():
        print_error("/dev/kvm not found. KVM is not available on this system.")
        return False

    # Check if user can access /dev/kvm
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        print_error("Cannot access /dev/kvm. Add your user to the 'kvm' group:")
        print("       sudo usermod -aG kvm $USER")
        print("       Then log out and back in.")
        return False

    # Verify kvm group membership
    groups_output = subprocess.run(["groups"], capture_output=True, text=True)
    if "kvm" not in groups_output.stdout:
        print_warning("User may not be in 'kvm' group, but has /dev/kvm access.")

    print_success("KVM access verified")
    return True


def check_podman() -> bool:
    """Verify Podman is installed and running."""
    print_step("Checking Podman...")

    # Check if podman exists
    if not shutil.which("podman"):
        print_error("Podman not found. Install it first.")
        return False

    # Check podman works
    try:
        result = run_cmd(["podman", "version"], capture=True)
        print_success("Podman is available")
        return True
    except subprocess.CalledProcessError:
        print_error("Podman is installed but not working properly")
        return False


def check_podman_compose() -> bool:
    """Check for podman-compose or alternative."""
    print_step("Checking Podman Compose...")

    if shutil.which("podman-compose"):
        print_success("podman-compose found")
        return True

    # Check for docker-compose with podman backend
    if shutil.which("docker-compose"):
        print_warning("Using docker-compose (ensure DOCKER_HOST points to podman)")
        return True

    print_warning("podman-compose not found. Will use direct podman commands.")
    return True


def run_preflight_checks() -> bool:
    """Run all pre-flight checks."""
    print_header("Pre-flight Checks")

    checks = [
        check_kvm_access,
        check_podman,
        check_podman_compose,
    ]

    for check in checks:
        if not check():
            return False

    print_success("All pre-flight checks passed!")
    return True


# =============================================================================
# VM Deployment
# =============================================================================

def start_windows_vm() -> bool:
    """Start the Windows VM container."""
    print_header("Starting Windows VM")

    compose_file = Config.VM_DIR / "compose.yaml"

    if not compose_file.exists():
        print_error(f"compose.yaml not found at {compose_file}")
        return False

    # Ensure storage directory exists
    Config.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    print_step(f"Storage directory: {Config.STORAGE_DIR}")

    # Check if container already running
    result = run_cmd(
        ["podman", "ps", "-a", "--filter", f"name={Config.WINDOWS_CONTAINER}", "--format", "{{.Status}}"],
        capture=True,
        check=False
    )

    if result.stdout.strip():
        if "Up" in result.stdout:
            print_success("Windows VM already running")
            return True
        else:
            print_step("Removing stopped container...")
            run_cmd(["podman", "rm", "-f", Config.WINDOWS_CONTAINER], check=False)

    # Start using podman-compose or direct podman
    print_step("Starting Windows VM (this may take several minutes for first boot)...")

    if shutil.which("podman-compose"):
        env = os.environ.copy()
        env["STORAGE_DIR"] = str(Config.STORAGE_DIR)
        run_cmd(["podman-compose", "-f", str(compose_file), "up", "-d"], env=env)
    else:
        # Direct podman run as fallback
        cmd = [
            "podman", "run", "-d",
            "--name", Config.WINDOWS_CONTAINER,
            "-p", "127.0.0.1:3389:3389",
            "-p", "127.0.0.1:8006:8006",
            "-p", "127.0.0.1:5900:5900",
            "--cap-add=NET_ADMIN",
            "--device=/dev/kvm:/dev/kvm",
            "-v", f"{Config.STORAGE_DIR}:/storage:Z",
            "-e", "MANUAL=N",
            "-e", "VERSION=win11",
            "-e", "RAM_SIZE=4G",
            "-e", "CPU_CORES=2",
            "-e", "DISK_SIZE=64G",
            "-e", f"USERNAME={Config.RDP_USER}",
            "-e", f"PASSWORD={Config.RDP_PASS}",
            "-e", "RDP=Y",
            "--restart=unless-stopped",
            "ghcr.io/dockur/windows:latest"
        ]
        run_cmd(cmd)

    print_success("Windows VM container started")
    return True


def wait_for_rdp() -> bool:
    """Wait for RDP port to become available."""
    print_header("Waiting for Windows RDP")

    print_step(f"Waiting for RDP on {Config.RDP_IP}:{Config.RDP_PORT}...")
    print_step(f"Timeout: {Config.RDP_WAIT_TIMEOUT} seconds")
    print_step("(First boot may take 5-10 minutes for Windows installation)")

    start_time = time.time()
    attempts = 0

    while (time.time() - start_time) < Config.RDP_WAIT_TIMEOUT:
        attempts += 1
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            result = sock.connect_ex((Config.RDP_IP, Config.RDP_PORT))
            sock.close()

            if result == 0:
                print_success(f"RDP is available! (after {int(time.time() - start_time)} seconds)")
                # Give Windows a bit more time to fully initialize RDP
                print_step("Waiting additional 30s for RDP service to stabilize...")
                time.sleep(30)
                return True

        except socket.error:
            pass

        elapsed = int(time.time() - start_time)
        if attempts % 12 == 0:  # Every minute
            print_step(f"Still waiting... ({elapsed}s elapsed)")

        time.sleep(Config.RDP_CHECK_INTERVAL)

    print_error(f"RDP not available after {Config.RDP_WAIT_TIMEOUT} seconds")
    print("Check Windows VM logs: podman logs winapps-windows")
    return False


# =============================================================================
# Client Container
# =============================================================================

def build_client_container() -> bool:
    """Build the FreeRDP client container."""
    print_header("Building Client Container")

    containerfile = Config.CLIENT_DIR / "Containerfile"

    if not containerfile.exists():
        print_error(f"Containerfile not found at {containerfile}")
        return False

    print_step(f"Building {Config.CLIENT_IMAGE}...")

    try:
        run_cmd([
            "podman", "build",
            "-t", Config.CLIENT_IMAGE,
            "-f", str(containerfile),
            str(Config.CLIENT_DIR)
        ])
        print_success(f"Client container built: {Config.CLIENT_IMAGE}")
        return True
    except subprocess.CalledProcessError as e:
        print_error("Failed to build client container")
        return False


# =============================================================================
# Configuration Generation
# =============================================================================

def generate_winapps_config() -> bool:
    """Generate WinApps configuration file."""
    print_header("Generating Configuration")

    # Create config directory
    Config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    config_file = Config.CONFIG_DIR / "winapps.conf"

    config_content = f"""# WinApps Configuration
# Auto-generated by setup.py
# https://github.com/winapps-org/winapps

# RDP Connection Settings
RDP_IP="{Config.RDP_IP}"
RDP_PORT="{Config.RDP_PORT}"

# Credentials (must match Windows VM setup)
RDP_USER="{Config.RDP_USER}"
RDP_PASS="{Config.RDP_PASS}"

# RDP Options
RDP_FLAGS=""
RDP_SCALE="100"

# Multi-monitor support (0 = disabled, 1 = enabled)
MULTIMON="0"

# FreeRDP backend
FREERDP_COMMAND="xfreerdp3"

# Debug mode (0 = disabled, 1 = enabled)
DEBUG="0"
"""

    print_step(f"Writing config to {config_file}")
    config_file.write_text(config_content)
    print_success("Configuration file created")

    return True


# =============================================================================
# Desktop Integration
# =============================================================================

# Common Windows applications with their icons
WINDOWS_APPS = {
    "explorer": {
        "name": "Windows Explorer",
        "exec": "explorer.exe",
        "icon": "folder",
        "categories": "FileManager;System;"
    },
    "notepad": {
        "name": "Notepad",
        "exec": "notepad.exe",
        "icon": "text-editor",
        "categories": "TextEditor;Utility;"
    },
    "cmd": {
        "name": "Command Prompt",
        "exec": "cmd.exe",
        "icon": "utilities-terminal",
        "categories": "TerminalEmulator;System;"
    },
    "powershell": {
        "name": "PowerShell",
        "exec": "powershell.exe",
        "icon": "utilities-terminal",
        "categories": "TerminalEmulator;System;"
    },
    "calc": {
        "name": "Calculator",
        "exec": "calc.exe",
        "icon": "accessories-calculator",
        "categories": "Calculator;Utility;"
    },
    "mspaint": {
        "name": "Paint",
        "exec": "mspaint.exe",
        "icon": "image-x-generic",
        "categories": "Graphics;2DGraphics;"
    },
    "winword": {
        "name": "Microsoft Word",
        "exec": "WINWORD.EXE",
        "icon": "x-office-document",
        "categories": "Office;WordProcessor;"
    },
    "excel": {
        "name": "Microsoft Excel",
        "exec": "EXCEL.EXE",
        "icon": "x-office-spreadsheet",
        "categories": "Office;Spreadsheet;"
    },
    "powerpnt": {
        "name": "Microsoft PowerPoint",
        "exec": "POWERPNT.EXE",
        "icon": "x-office-presentation",
        "categories": "Office;Presentation;"
    },
    "outlook": {
        "name": "Microsoft Outlook",
        "exec": "OUTLOOK.EXE",
        "icon": "mail-client",
        "categories": "Office;Email;"
    },
    "desktop": {
        "name": "Windows Desktop",
        "exec": "desktop",
        "icon": "computer",
        "categories": "System;"
    }
}


def get_run_command(app_exec: str) -> str:
    """Generate the podman run command for a Windows app."""

    # Get runtime directory
    xdg_runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    wayland_display = os.environ.get("WAYLAND_DISPLAY", "wayland-0")

    cmd_parts = [
        "podman run --rm",
        "--userns=keep-id",
        "--network=host",
        # Wayland socket
        f"-v {xdg_runtime}/{wayland_display}:{xdg_runtime}/{wayland_display}:Z",
        f"-e WAYLAND_DISPLAY={wayland_display}",
        # X11 fallback (if needed)
        "-v /tmp/.X11-unix:/tmp/.X11-unix:Z",
        "-e DISPLAY=${DISPLAY:-:0}",
        # Pipewire audio
        f"-v {xdg_runtime}/pipewire-0:{xdg_runtime}/pipewire-0:Z",
        f"-v {xdg_runtime}/pulse:{xdg_runtime}/pulse:Z",
        # Runtime directory
        f"-e XDG_RUNTIME_DIR={xdg_runtime}",
        # RDP settings
        f"-e RDP_IP={Config.RDP_IP}",
        f"-e RDP_PORT={Config.RDP_PORT}",
        f"-e RDP_USER={Config.RDP_USER}",
        f"-e RDP_PASS={Config.RDP_PASS}",
        # GPU acceleration (if available)
        "--device=/dev/dri:/dev/dri",
        # Security
        "--security-opt=label=type:container_runtime_t",
        # Image and command
        Config.CLIENT_IMAGE,
        app_exec
    ]

    return " \\\n    ".join(cmd_parts)


def create_desktop_entry(app_id: str, app_info: Dict) -> bool:
    """Create a .desktop file for a Windows application."""

    Config.DESKTOP_DIR.mkdir(parents=True, exist_ok=True)

    desktop_file = Config.DESKTOP_DIR / f"winapps-{app_id}.desktop"
    wrapper_script = Config.SCRIPTS_DIR / "wrappers" / "run_winapps.sh"

    desktop_content = f"""[Desktop Entry]
Name={app_info['name']} (WinApps)
Comment=Run {app_info['name']} via WinApps
Exec={wrapper_script} {app_info['exec']}
Icon={app_info['icon']}
Type=Application
Categories={app_info['categories']}
Terminal=false
StartupNotify=true
StartupWMClass={app_id}
Keywords=windows;winapps;{app_id};
"""

    desktop_file.write_text(desktop_content)
    desktop_file.chmod(0o755)

    return True


def create_desktop_entries() -> bool:
    """Create desktop entries for common Windows applications."""
    print_header("Creating Desktop Shortcuts")

    created = 0
    for app_id, app_info in WINDOWS_APPS.items():
        print_step(f"Creating shortcut for {app_info['name']}...")
        if create_desktop_entry(app_id, app_info):
            created += 1

    # Update desktop database
    try:
        run_cmd(["update-desktop-database", str(Config.DESKTOP_DIR)], check=False)
    except Exception:
        pass  # Not critical

    print_success(f"Created {created} desktop shortcuts")
    print_step(f"Location: {Config.DESKTOP_DIR}")

    return True


# =============================================================================
# Main Setup Flow
# =============================================================================

def setup_full() -> bool:
    """Run complete setup process."""
    print_header("WinApps Podman Setup")
    print("This will set up WinApps using Podman containers.")
    print("No modifications to the host system required!\n")

    steps = [
        ("Pre-flight checks", run_preflight_checks),
        ("Build client container", build_client_container),
        ("Start Windows VM", start_windows_vm),
        ("Wait for RDP", wait_for_rdp),
        ("Generate configuration", generate_winapps_config),
        ("Create desktop shortcuts", create_desktop_entries),
    ]

    for step_name, step_func in steps:
        print(f"\n>>> {step_name}")
        if not step_func():
            print_error(f"Setup failed at: {step_name}")
            return False

    print_header("Setup Complete!")
    print("WinApps is now configured. You can:")
    print("")
    print("  1. Launch apps from your application menu")
    print("  2. Run manually: ./scripts/wrappers/run_winapps.sh <app>")
    print("  3. Full Windows desktop: ./scripts/wrappers/run_winapps.sh desktop")
    print("")
    print("First connection may take a moment while Windows finishes setup.")
    print("")

    return True


def setup_client_only() -> bool:
    """Only rebuild the client container."""
    return build_client_container()


def setup_config_only() -> bool:
    """Only regenerate configuration and shortcuts."""
    return generate_winapps_config() and create_desktop_entries()


def show_status() -> None:
    """Show current status of WinApps components."""
    print_header("WinApps Status")

    # Check Windows VM
    print_step("Windows VM:")
    result = run_cmd(
        ["podman", "ps", "-a", "--filter", f"name={Config.WINDOWS_CONTAINER}",
         "--format", "  Name: {{.Names}}\n  Status: {{.Status}}\n  Image: {{.Image}}"],
        capture=True, check=False
    )
    if result.stdout.strip():
        print(result.stdout)
    else:
        print("  Not found")

    # Check client image
    print_step("Client Image:")
    result = run_cmd(
        ["podman", "images", Config.CLIENT_IMAGE, "--format",
         "  Repository: {{.Repository}}\n  Tag: {{.Tag}}\n  Size: {{.Size}}"],
        capture=True, check=False
    )
    if result.stdout.strip():
        print(result.stdout)
    else:
        print("  Not built")

    # Check RDP port
    print_step("RDP Port:")
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex((Config.RDP_IP, Config.RDP_PORT))
        sock.close()
        if result == 0:
            print(f"  {Config.RDP_IP}:{Config.RDP_PORT} - OPEN")
        else:
            print(f"  {Config.RDP_IP}:{Config.RDP_PORT} - CLOSED")
    except Exception:
        print(f"  {Config.RDP_IP}:{Config.RDP_PORT} - ERROR")

    # Check config
    print_step("Configuration:")
    config_file = Config.CONFIG_DIR / "winapps.conf"
    if config_file.exists():
        print(f"  {config_file} - EXISTS")
    else:
        print(f"  {config_file} - NOT FOUND")


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="WinApps Podman Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python setup.py              # Full setup
  python setup.py --status     # Show status
  python setup.py --client     # Rebuild client only
  python setup.py --config     # Regenerate config/shortcuts only
        """
    )

    parser.add_argument("--status", action="store_true", help="Show status of WinApps components")
    parser.add_argument("--client", action="store_true", help="Only rebuild client container")
    parser.add_argument("--config", action="store_true", help="Only regenerate config and shortcuts")

    args = parser.parse_args()

    try:
        if args.status:
            show_status()
        elif args.client:
            sys.exit(0 if setup_client_only() else 1)
        elif args.config:
            sys.exit(0 if setup_config_only() else 1)
        else:
            sys.exit(0 if setup_full() else 1)
    except KeyboardInterrupt:
        print("\nSetup interrupted by user")
        sys.exit(130)
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
