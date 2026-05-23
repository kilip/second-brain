---
name: install-service
description: 'Cross-platform service installer for AI agents. Installs, manages, and uninstalls background services and scheduled jobs on Linux (systemd), macOS (launchd), and Windows (Task Scheduler). Supports boot, schedule, and file-event triggers.'
---

# SKILL: Install System Service

Use this skill whenever a task involves installing, registering, enabling, disabling, or managing a background service or scheduled job on Linux, macOS, or Windows.

---

## When to Use This Skill

Triggers:
- "install as service", "run on startup", "run in background"
- "schedule this script", "run every X minutes/hours"
- "run on file event / folder watch"
- "make this persistent across reboots"
- Any script with `--install`, `--uninstall`, `--status` flags
- Deploying a new cron, daemon, or watcher

---

## Step 0 — Read the Service Manifest (if present)

Before doing anything, check if the script has a service manifest block in its frontmatter or header comments.

### Manifest format (YAML frontmatter in `.md` or top-of-file comment block):

```yaml
# service.yml  OR  embedded in script header as:
# ---service---
name: my-service               # systemd/launchd/task name (slug, no spaces)
description: What it does
exec: uv run /path/to/script.py   # full command to run
working_dir: /path/to/vault    # optional, defaults to script dir
trigger:
  type: boot                   # boot | schedule | event
  # if schedule:
  schedule: "*/5 * * * *"      # cron expression
  # if event:
  event: file_change           # file_change | network_up | login
  watch_path: /path/to/watch
restart: on-failure            # always | on-failure | no
user: current                  # current | root | specific username
log_dir: /path/to/logs         # optional, defaults to OS log system
env:                           # optional env vars
  MY_VAR: value
```

If no manifest is present → **freestyle mode**: read the script, infer name/exec/trigger from its argparse help, `--install` flag, or inline comments. Ask one clarifying question only if trigger type is ambiguous.

---

## Step 1 — Detect OS

```python
import platform
OS = platform.system()  # "Linux" | "Darwin" | "Windows"
```

Route to the correct installer section below based on OS.

---

## Step 2A — Linux (systemd)

Use **systemd user services** (`~/.config/systemd/user/`) unless root/system-wide is explicitly required.

### Trigger: boot (always-on daemon)

```ini
# ~/.config/systemd/user/<name>.service
[Unit]
Description=<description>
After=network.target

[Service]
Type=simple
WorkingDirectory=<working_dir>
ExecStart=<exec>
Restart=<restart>
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=<ENV_KEY=value>   # repeat per var

[Install]
WantedBy=default.target
```

Enable & start:
```bash
systemctl --user daemon-reload
systemctl --user enable --now <name>
systemctl --user status <name>
```

### Trigger: schedule (cron-like via systemd timer)

Create two files:

**`<name>.service`** (same as above but without `[Install]`)

**`<name>.timer`**:
```ini
[Unit]
Description=Timer for <name>

[Timer]
OnCalendar=<cron_to_systemd_calendar>   # see conversion table below
Persistent=true

[Install]
WantedBy=timers.target
```

Enable:
```bash
systemctl --user daemon-reload
systemctl --user enable --now <name>.timer
systemctl --user list-timers
```

**Cron → OnCalendar conversion**:
| Cron | OnCalendar |
|------|-----------|
| `*/5 * * * *` | `*:0/5` |
| `0 * * * *` | `hourly` |
| `0 0 * * *` | `daily` |
| `0 0 * * 1` | `Mon *-*-* 00:00:00` |
| `0 9 * * 1-5` | `Mon..Fri *-*-* 09:00:00` |

### Trigger: event (file/path watch via systemd path unit)

**`<name>.path`**:
```ini
[Unit]
Description=Path watcher for <name>

[Path]
PathChanged=<watch_path>
PathModified=<watch_path>

[Install]
WantedBy=default.target
```

Enable path unit + service together:
```bash
systemctl --user enable --now <name>.path
```

### Uninstall (Linux):
```bash
systemctl --user stop <name>
systemctl --user disable <name>
rm ~/.config/systemd/user/<name>.service   # also .timer / .path if present
systemctl --user daemon-reload
```

### Status (Linux):
```bash
systemctl --user status <name>
journalctl --user -u <name> -f   # tail logs
```

---

## Step 2B — macOS (launchd)

Use **LaunchAgents** (`~/Library/LaunchAgents/`) for user-level. Use `LaunchDaemons` (`/Library/LaunchDaemons/`) only if root access needed.

Label convention: `com.<name>` (reverse-DNS style).

### Trigger: boot (always-on daemon)

```xml
<!-- ~/Library/LaunchAgents/com.<name>.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>         <string>com.<name></string>
  <key>ProgramArguments</key>
  <array>
    <!-- split exec into tokens: ["uv", "run", "/path/script.py", "--arg"] -->
  </array>
  <key>WorkingDirectory</key> <string><working_dir></string>
  <key>RunAtLoad</key>     <true/>
  <key>KeepAlive</key>     <true/>
  <key>StandardOutPath</key> <string>~/Library/Logs/<name>.log</string>
  <key>StandardErrorPath</key> <string>~/Library/Logs/<name>.err</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>MY_VAR</key> <string>value</string>
  </dict>
</dict>
</plist>
```

Load & enable:
```bash
launchctl load -w ~/Library/LaunchAgents/com.<name>.plist
launchctl list | grep <name>
```

### Trigger: schedule (StartCalendarInterval)

Replace `<key>KeepAlive</key><true/>` with:
```xml
<key>StartCalendarInterval</key>
<dict>
  <key>Hour</key>   <integer>9</integer>
  <key>Minute</key> <integer>0</integer>
  <!-- Optional: Weekday (0=Sun..6=Sat), Day, Month -->
</dict>
```

For "every N minutes", use `StartInterval` (seconds):
```xml
<key>StartInterval</key> <integer>300</integer>  <!-- 300s = 5 min -->
```

### Trigger: event (WatchPaths)

```xml
<key>WatchPaths</key>
<array>
  <string><watch_path></string>
</array>
```

### Uninstall (macOS):
```bash
launchctl unload -w ~/Library/LaunchAgents/com.<name>.plist
rm ~/Library/LaunchAgents/com.<name>.plist
```

### Status (macOS):
```bash
launchctl list | grep <name>
tail -f ~/Library/Logs/<name>.log
```

---

## Step 2C — Windows (Task Scheduler)

Use `schtasks` CLI. All commands may require **elevated (Administrator) prompt**.

### Trigger: boot / login

```bat
schtasks /Create /F ^
  /TN "<name>" ^
  /TR "\"<exec_path>\" <args>" ^
  /SC ONLOGON ^
  /RL HIGHEST ^
  /IT
```

Start immediately after install:
```bat
schtasks /Run /TN "<name>"
```

### Trigger: schedule

```bat
schtasks /Create /F ^
  /TN "<name>" ^
  /TR "\"<exec_path>\" <args>" ^
  /SC MINUTE /MO 5 ^
  /RL HIGHEST
```

`/SC` options: `MINUTE`, `HOURLY`, `DAILY`, `WEEKLY`, `MONTHLY`
`/MO` = interval (e.g. `/SC MINUTE /MO 5` = every 5 min)
For specific time: add `/ST 09:00`

### Trigger: event (file watch)

Windows Task Scheduler doesn't natively watch file changes. Use one of:
1. **Preferred**: embed a file watcher in the script itself (e.g. `watchdog` for Python) + install as `ONLOGON` service
2. **Alternative**: WMI event subscription (complex, avoid unless necessary)

For option 1, set `/SC ONLOGON` and let the script handle the watching internally.

### Uninstall (Windows):
```bat
schtasks /End /TN "<name>"
schtasks /Delete /F /TN "<name>"
```

### Status (Windows):
```bat
schtasks /Query /TN "<name>" /FO LIST
```

---

## Step 3 — Verify Installation

After installing, always verify:

| OS | Command |
|----|---------|
| Linux | `systemctl --user status <name>` |
| macOS | `launchctl list \| grep <name>` |
| Windows | `schtasks /Query /TN "<name>" /FO LIST` |

If status shows error → check logs before retrying. Do not re-install without diagnosing first.

---

## Step 4 — Generate Uninstall Instructions

Always output uninstall commands alongside the install. Store them in:
```
.agents/memory/services/<name>.md
```

Template:
```markdown
# Service: <name>

**OS**: Linux / macOS / Windows
**Exec**: <exec>
**Trigger**: boot | schedule (<expr>) | event (<path>)
**Installed**: <date>

## Uninstall
<paste uninstall commands here>

## Logs
<paste log command here>
```

---

## Quick Reference

| Trigger | Linux | macOS | Windows |
|---------|-------|-------|---------|
| On boot | `.service` + `WantedBy=default.target` | `RunAtLoad + KeepAlive` | `ONLOGON` |
| Schedule | `.service` + `.timer` | `StartCalendarInterval` / `StartInterval` | `SC MINUTE/HOURLY/DAILY` |
| File event | `.path` unit | `WatchPaths` | embed watcher in script |
| Restart on fail | `Restart=on-failure` | `KeepAlive` dict with conditions | no native; use wrapper script |

---

## Hard Rules

- Never use root/system-wide unless explicitly asked
- Always output uninstall commands
- Always write service record to `.agents/memory/services/<name>.md`
- If exec path contains spaces → always quote it
- On Windows → warn user to run as Administrator
- Never assume the service is running after install — always verify with status command
- If trigger type cannot be inferred → ask exactly one clarifying question