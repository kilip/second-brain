#!/usr/bin/env python3
# ---
# name: obsidian-git-sync
# description: 'Watches an Obsidian vault for file changes and auto commits + pushes to a git remote. Pulls with rebase before each push to minimize conflicts.'
# exec: uv run {skill_dir}/git-sync.py --vault {vault_path}
# trigger:
#   type: boot
# restart: on-failure
# placeholders:
#   skill_dir: absolute path to the folder containing this script
#   vault_path: absolute path to the Obsidian vault root (must contain .git)
# ---
"""
git-sync.py — Obsidian Vault Git Sync Service
Usage: uv run git-sync.py [--vault PATH] [--install] [--uninstall] [--status]

Watches vault for file changes, auto commit + push.
Pull + rebase on start and before each push.
Runs as systemd / Windows Service / launchd.
"""

import argparse
import os
import platform
import subprocess
import sys
import time
import logging
from pathlib import Path
from datetime import datetime

# ── deps (pure stdlib only, no third-party needed) ─────────────────────────
# watchdog is the only dep — uv handles it automatically via inline script meta

# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "watchdog>=4.0.0",
# ]
# ///

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# ── Config ──────────────────────────────────────────────────────────────────

DEBOUNCE_SECONDS = 10        # wait N seconds of inactivity before committing
IGNORED_DIRS     = {".git", ".obsidian", ".agents", "__pycache__", "node_modules"}
IGNORED_EXTS     = {".tmp", ".bak", ".DS_Store"}
SERVICE_NAME     = "obsidian-git-sync"
LOG_FORMAT       = "%(asctime)s [%(levelname)s] %(message)s"
LOG_DATE_FORMAT  = "%Y-%m-%d %H:%M:%S"

# ── Logging ─────────────────────────────────────────────────────────────────

def setup_logging(vault_path: Path) -> logging.Logger:
    log_dir = vault_path / ".agents" / "memory" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"git-sync-{datetime.now().strftime('%Y-%m-%d')}.log"

    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        datefmt=LOG_DATE_FORMAT,
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return logging.getLogger("git-sync")

# ── Git helpers ──────────────────────────────────────────────────────────────

def run_git(args: list[str], cwd: Path) -> tuple[int, str, str]:
    result = subprocess.run(
        ["git"] + args,
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout.strip(), result.stderr.strip()

def check_remote(vault: Path, log: logging.Logger) -> bool:
    """Verify a git remote exists and is reachable before attempting push."""
    code, out, err = run_git(["remote", "-v"], vault)
    if code != 0 or not out:
        log.error(
            "No git remote configured. "
            "Run `git remote add origin <url>` inside your vault first."
        )
        return False

    # Check reachability (ls-remote is a lightweight probe)
    log.info("Checking remote reachability...")
    code, out, err = run_git(["ls-remote", "--exit-code", "--heads", "origin"], vault)
    if code != 0:
        log.error(
            f"Remote is unreachable or auth failed: {err or out}\n"
            "Check your network connection and git credentials."
        )
        return False

    return True

def git_pull_rebase(vault: Path, log: logging.Logger) -> bool:
    log.info("Pulling latest changes (rebase)...")
    code, out, err = run_git(["pull", "--rebase", "--autostash"], vault)
    if code != 0:
        log.warning(f"Pull rebase issue: {err or out}")
        return False
    if out:
        log.info(f"Pull: {out}")
    return True

def git_commit_push(vault: Path, log: logging.Logger) -> bool:
    # Stage all
    run_git(["add", "-A"], vault)

    # Check if anything to commit
    code, out, _ = run_git(["status", "--porcelain"], vault)
    if not out:
        log.debug("Nothing to commit.")
        return False

    # Commit
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = f"chore: vault sync {ts}"
    code, out, err = run_git(["commit", "-m", msg], vault)
    if code != 0:
        log.error(f"Commit failed: {err}")
        return False
    log.info(f"Committed: {msg}")

    # Pull rebase before push (avoid conflicts)
    git_pull_rebase(vault, log)

    # Verify remote before pushing
    if not check_remote(vault, log):
        log.error("Skipping push — remote check failed. Will retry on next change.")
        return False

    # Push
    code, out, err = run_git(["push"], vault)
    if code != 0:
        log.error(
            f"Push failed: {err}\n"
            "Common causes: no remote set, auth error, or network issue."
        )
        return False
    log.info("Pushed to remote.")
    return True

# ── Watchdog handler ─────────────────────────────────────────────────────────

class VaultHandler(FileSystemEventHandler):
    def __init__(self, vault: Path, log: logging.Logger):
        super().__init__()
        self.vault    = vault
        self.log      = log
        self._pending = False
        self._last_event = 0.0

    def _should_ignore(self, path: str) -> bool:
        try:
            # Resolve to absolute and get path relative to vault root
            rel = Path(path).resolve().relative_to(self.vault.resolve())
        except ValueError:
            # Path is outside the vault — ignore
            return True

        # Ignore if any path component matches IGNORED_DIRS
        if any(part in IGNORED_DIRS for part in rel.parts):
            return True

        # Ignore by extension or hidden files
        p = Path(path)
        if p.suffix in IGNORED_EXTS or p.name.startswith("."):
            return True

        return False

    def on_any_event(self, event):
        if event.is_directory:
            return
        if self._should_ignore(event.src_path):
            return
        self._last_event = time.time()
        if not self._pending:
            self._pending = True

    def flush_if_ready(self):
        """Call this in a loop. Commits when debounce window expires."""
        if self._pending and (time.time() - self._last_event) >= DEBOUNCE_SECONDS:
            self._pending = False
            git_commit_push(self.vault, self.log)

# ── Main watch loop ──────────────────────────────────────────────────────────

def run_sync(vault_path: Path):
    log = setup_logging(vault_path)
    log.info(f"Starting git-sync for vault: {vault_path}")

    if not (vault_path / ".git").exists():
        log.error("Not a git repository. Run `git init` first.")
        sys.exit(1)

    # Verify remote on startup — warn but don't exit, local commits still work
    if not check_remote(vault_path, log):
        log.warning(
            "Remote check failed on startup. "
            "Local commits will still happen; push will retry on each sync attempt."
        )

    # Initial pull on start
    git_pull_rebase(vault_path, log)

    handler  = VaultHandler(vault_path, log)
    observer = Observer()
    observer.schedule(handler, str(vault_path), recursive=True)
    observer.start()
    log.info(f"Watching for changes (debounce: {DEBOUNCE_SECONDS}s)...")

    try:
        while True:
            handler.flush_if_ready()
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Stopping...")
    finally:
        observer.stop()
        observer.join()

# ── Service installers ───────────────────────────────────────────────────────

def get_exec() -> str:
    """
    Return the correct exec string for the service installer.

    The script is designed to be run via `uv run`, NOT via a bare Python
    interpreter, because uv handles the inline dependency (watchdog) declared
    in the script header. Using sys.executable would point at whatever Python
    uv spawned internally, which won't resolve the deps on its own.
    """
    script = Path(__file__).resolve()
    uv = _find_uv()
    return f"{uv} run {script}"

def _find_uv() -> str:
    """Locate the uv binary; fall back to 'uv' and let PATH handle it."""
    import shutil
    uv_path = shutil.which("uv")
    if uv_path:
        return uv_path
    # Common install location when uv is installed via the official installer
    fallback = Path.home() / ".cargo" / "bin" / "uv"
    if fallback.exists():
        return str(fallback)
    return "uv"  # let the OS resolve it at runtime

def install_linux(vault_path: Path):
    """Install as systemd user service."""
    exec_str = get_exec()
    unit    = f"""[Unit]
Description=Obsidian Vault Git Sync
After=network.target

[Service]
Type=simple
ExecStart={exec_str} --vault {vault_path}
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
"""
    service_dir = Path.home() / ".config" / "systemd" / "user"
    service_dir.mkdir(parents=True, exist_ok=True)
    service_file = service_dir / f"{SERVICE_NAME}.service"
    service_file.write_text(unit)
    print(f"Wrote: {service_file}")

    os.system("systemctl --user daemon-reload")
    os.system(f"systemctl --user enable --now {SERVICE_NAME}")
    print(f"Service enabled & started. Check: systemctl --user status {SERVICE_NAME}")

def uninstall_linux():
    os.system(f"systemctl --user stop {SERVICE_NAME}")
    os.system(f"systemctl --user disable {SERVICE_NAME}")
    service_file = Path.home() / ".config" / "systemd" / "user" / f"{SERVICE_NAME}.service"
    if service_file.exists():
        service_file.unlink()
    os.system("systemctl --user daemon-reload")
    print("Service removed.")

def install_mac(vault_path: Path):
    """Install as launchd user agent."""
    exec_str = get_exec()
    # Split exec_str into tokens for ProgramArguments
    # e.g. "/home/user/.cargo/bin/uv run /path/to/git-sync.py --vault /path/to/vault"
    # becomes individual <string> entries
    exec_parts = exec_str.split() + ["--vault", str(vault_path)]
    program_args = "\n    ".join(f"<string>{p}</string>" for p in exec_parts)

    plist  = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.{SERVICE_NAME}</string>
  <key>ProgramArguments</key>
  <array>
    {program_args}
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{Path.home()}/Library/Logs/{SERVICE_NAME}.log</string>
  <key>StandardErrorPath</key>
  <string>{Path.home()}/Library/Logs/{SERVICE_NAME}.err</string>
</dict>
</plist>
"""
    agent_dir = Path.home() / "Library" / "LaunchAgents"
    agent_dir.mkdir(parents=True, exist_ok=True)
    plist_file = agent_dir / f"com.{SERVICE_NAME}.plist"
    plist_file.write_text(plist)
    print(f"Wrote: {plist_file}")

    os.system(f"launchctl load -w {plist_file}")
    print(f"Agent loaded. Check: launchctl list | grep {SERVICE_NAME}")

def uninstall_mac():
    plist_file = Path.home() / "Library" / "LaunchAgents" / f"com.{SERVICE_NAME}.plist"
    if plist_file.exists():
        os.system(f"launchctl unload -w {plist_file}")
        plist_file.unlink()
    print("Agent removed.")

def install_windows(vault_path: Path):
    """Install as Windows scheduled task (runs at logon, hidden)."""
    exec_str = get_exec()
    task_cmd = (
        f'schtasks /Create /F /TN "{SERVICE_NAME}" '
        f'/TR "\\"{exec_str}\\" --vault \\"{vault_path}\\"" '
        f'/SC ONLOGON /RL HIGHEST /IT'
    )
    ret = os.system(task_cmd)
    if ret == 0:
        os.system(f'schtasks /Run /TN "{SERVICE_NAME}"')
        print(f"Task created & started. Check: schtasks /Query /TN {SERVICE_NAME}")
    else:
        print("Failed. Try running as Administrator.")

def uninstall_windows():
    os.system(f'schtasks /End /TN "{SERVICE_NAME}"')
    os.system(f'schtasks /Delete /F /TN "{SERVICE_NAME}"')
    print("Task removed.")

def status():
    sys_  = platform.system()
    if sys_ == "Linux":
        os.system(f"systemctl --user status {SERVICE_NAME}")
    elif sys_ == "Darwin":
        os.system(f"launchctl list | grep {SERVICE_NAME}")
    elif sys_ == "Windows":
        os.system(f'schtasks /Query /TN "{SERVICE_NAME}" /FO LIST')

# ── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Obsidian vault git-sync service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run git-sync.py                          # watch current dir
  uv run git-sync.py --vault ~/vault          # watch specific vault
  uv run git-sync.py --install                # install as service
  uv run git-sync.py --install --vault ~/v    # install with custom vault path
  uv run git-sync.py --uninstall              # remove service
  uv run git-sync.py --status                 # check service status
""",
    )
    parser.add_argument("--vault",     default=".", help="Path to vault (default: current dir)")
    parser.add_argument("--install",   action="store_true", help="Install as OS service")
    parser.add_argument("--uninstall", action="store_true", help="Remove OS service")
    parser.add_argument("--status",    action="store_true", help="Show service status")
    args = parser.parse_args()

    vault = Path(args.vault).resolve()
    sys_  = platform.system()

    if args.status:
        status()
        return

    if args.uninstall:
        if sys_ == "Linux":   uninstall_linux()
        elif sys_ == "Darwin": uninstall_mac()
        elif sys_ == "Windows": uninstall_windows()
        else: print(f"Unsupported OS: {sys_}")
        return

    if args.install:
        print(f"Installing service for {sys_}...")
        if sys_ == "Linux":    install_linux(vault)
        elif sys_ == "Darwin": install_mac(vault)
        elif sys_ == "Windows": install_windows(vault)
        else: print(f"Unsupported OS: {sys_}")
        return

    # Default: just run
    run_sync(vault)

if __name__ == "__main__":
    main()