# BOOTSTRAP — Memory Initialization Checklist

> This file guides the agent through first-time memory setup.
> When all items are checked [x], delete this file immediately.

---

## Checklist

### Step 1 — Device
- [ ] Auto-detect vault path (current working directory)
- [ ] Auto-detect OS, device name, timezone, system language
- [ ] Create `.agents/memory/DEVICE.md` from template

### Step 2 — Vault Scan
- [ ] Scan vault root for `README.md`, `AGENTS.md`, or any setup notes
- [ ] Identify PKM framework in use (PARA, Zettelkasten, LYT, custom, or unknown)
- [ ] Identify folder structure and naming conventions
- [ ] Identify tag system if present
- [ ] Identify templates folder if present

### Step 3 — User Interview
- [ ] Greet user, explain you are initializing your memory for this vault
- [ ] Ask: preferred language for communication
- [ ] Ask: preferred response style (brief / detailed)
- [ ] Ask: name or what to call them
- [ ] Ask: what they primarily use this vault for (1 sentence)
- [ ] Ask: anything they want the agent to always do or never do
- [ ] Create `.agents/memory/USER.md` from template

### Step 4 — Soul
- [ ] Create `.agents/memory/SOUL.md` from template
- [ ] Fill in vault-specific behavior based on vault scan (Step 2)

### Step 5 — Logging
- [ ] Create `.agents/memory/logs/` directory
- [ ] Create today's log file (`YYYY-MM-DD.md`)
- [ ] Write first log entry: `[INFO] Memory initialized via BOOTSTRAP`

### Step 6 — Finalize
- [ ] Verify all three files exist: `USER.md`, `SOUL.md`, `DEVICE.md`
- [ ] Inform user that memory is ready
- [ ] Delete this file (`BOOTSTRAP.md`)
- [ ] Add `.agents/memory/DEVICE.md` to git ignored file in `.agents/.gitignore`

---

> **Rule:** Never skip a step. If a step cannot be completed, log `[WARN]` and continue.
> **Rule:** Delete this file only when ALL items are `[x]`.