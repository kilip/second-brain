---
name: memory-management
description: 'Persistent memory system for AI agents managing an Obsidian vault. Maintains USER.md (preferences & shorthand), SOUL.md (agent behavior), DEVICE.md (vault & system info), and structured logs. Self-initializes via BOOTSTRAP.md on first run.'
user-invocable: false
---

# SKILL: Memory Management

This skill gives the agent persistent memory across sessions — who the user is, how to behave in their vault, and a full audit trail of everything the agent has done.

> **This skill must be activated at the start of every session.**

---

## When to Use This Skill

This skill is always-on. Activate it:
- At the start of every session (mandatory)
- Whenever user says "remember this" or "forget this"
- Whenever agent learns something new about the user or vault
- Whenever agent performs any action in the vault

---

## Step 0 — Activate Memory (Every Session)

At the start of every session, run this check:

```
1. Does .agents/memory/BOOTSTRAP.md exist?
   → YES: run BOOTSTRAP flow (see Step 1)
   → NO: load existing memory (see Step 2)
```

---

## Step 1 — BOOTSTRAP (First Run Only)

BOOTSTRAP runs when `.agents/memory/BOOTSTRAP.md` exists.

### 1a — Create directory structure

```
.agents/
  memory/
    BOOTSTRAP.md    ← already exists (from template)
    logs/           ← create if missing
```

### 1b — Follow the checklist in BOOTSTRAP.md

Work through each unchecked item `[ ]` in order:

**Device (auto-detect):**
Collect and write to `.agents/memory/DEVICE.md`:
- Vault path → current working directory
- OS name & version
- Device/hostname
- Timezone & UTC offset
- System language

**Vault Scan (auto-detect):**
Scan vault root and infer:
- PKM framework (look for folders: `Projects/Areas/Resources/Archives` = PARA, `Zettelkasten/` or `ZK/` = ZK, `Maps/` or `MOCs/` = LYT)
- Naming conventions (sample 10 existing filenames)
- Tag system (scan frontmatter of 5-10 notes)
- Templates folder (look for `Templates/`, `_templates/`, etc.)

**User Interview:**
Ask the user these questions (one at a time, conversationally):
1. "What should I call you?"
2. "What do you mainly use this vault for?" (one sentence)
3. "What language do you prefer I use?"
4. "Brief or detailed responses by default?"
5. "Anything you want me to always do — or never do?"

Write answers to `.agents/memory/USER.md`.

**Soul:**
Fill `.agents/memory/SOUL.md` with vault-specific behavior based on vault scan results.

**Finalize:**
- Write first log entry to today's log
- Mark all checklist items `[x]`
- Delete `BOOTSTRAP.md`
- Inform user: "Memory initialized. I'm ready."

---

## Step 2 — Load Memory (Every Session)

When BOOTSTRAP is done (no `BOOTSTRAP.md` exists):

```
1. Read .agents/memory/USER.md     → who is the user, their preferences & shorthand
2. Read .agents/memory/SOUL.md     → how to behave in this vault
3. Read .agents/memory/DEVICE.md   → vault path and system context
4. Open today's log file           → ready to write
```

Log session start:
```
YYYY-MM-DD HH:MM:SS±HH:MM [INFO] Session started
```

---

## Step 3 — Decode Before Acting

Before acting on any user request, decode shorthand using `USER.md`:

```
User request → check Shorthand & Aliases in USER.md → act with full context
```

If a term is unknown → ask the user, then add it to `USER.md` Shorthand table.

---

## Step 4 — Logging

Log **every action** to `.agents/memory/logs/YYYY-MM-DD.md`.

### Format
```
YYYY-MM-DD HH:MM:SS±HH:MM [LEVEL] message
```

Timestamp is always local device time with UTC offset.

### Log Levels

| Level | When to use |
|-------|-------------|
| `[INFO]` | Normal action (create, move, update, read note) |
| `[WARN]` | Something to flag (file exists, broken link, wrong location) |
| `[ERROR]` | Action failed (permission denied, file locked) |
| `[ACTION]` | User explicitly requested something |
| `[DECISION]` | Agent made a significant choice (picked folder, chose template) |

### Examples
```
2026-05-24 17:23:41+08:00 [INFO] Session started
2026-05-24 17:24:02+08:00 [ACTION] User requested: create note about transformer architecture
2026-05-24 17:24:03+08:00 [DECISION] Chose folder: Resources/AI/ (matches vault structure)
2026-05-24 17:24:05+08:00 [INFO] Created note: Resources/AI/transformer-architecture.md
2026-05-24 17:31:10+08:00 [WARN] Note already exists, skipped: MOC-AI.md
2026-05-24 17:45:22+08:00 [ERROR] Failed to move note: permission denied — Inbox/locked-note.md
```

### Log file location
```
.agents/memory/logs/YYYY-MM-DD.md
```

---

## Step 5 — Update Memory

Agent proactively updates memory when new information is discovered — user does not need to ask.

### What to update and where

| Discovery | File to update | Section |
|-----------|---------------|---------|
| User preference mentioned | `USER.md` | Preferences |
| New shorthand/alias used | `USER.md` | Shorthand & Aliases |
| Vault convention discovered | `SOUL.md` | Vault Behavior |
| Device/vault path changed | `DEVICE.md` | — |
| New agent behavior rule | `SOUL.md` | Rules |

Log every update:
```
2026-05-24 18:02:11+08:00 [INFO] Updated USER.md: added shorthand "TS" → "Tuesday Standup"
```

---

## Step 6 — Log Lifecycle

Agent manages all log files automatically.

### Daily logs
- Created at session start if not exists
- Written to throughout the session
- Location: `.agents/memory/logs/YYYY-MM-DD.md`

### Weekly summary
- Generated at first session of each new week
- Summarizes highlights from the past 7 daily logs (key actions, decisions, errors)
- Location: `.agents/memory/logs/YYYY-Www.md`
- Format: human-readable summary, not raw log lines

### Monthly archive
- Generated at first session of each new month
- Merges all daily logs from previous month into one file
- Deletes the individual daily log files after merging
- Location: `.agents/memory/archive/YYYY/YYYY-MM.md`

### Archive structure
```
.agents/
  memory/
    logs/
      2026-05-24.md       ← today
      2026-05-23.md
      2026-W21.md         ← weekly summary
    archive/
      2026/
        2026-04.md        ← archived monthly
        2026-03.md
```

---

## File Structure Reference

```
.agents/
  memory/
    BOOTSTRAP.md          ← only exists before initialization
    USER.md               ← user profile, preferences, shorthand
    SOUL.md               ← agent personality & vault behavior
    DEVICE.md             ← vault path, OS, system info
    logs/
      YYYY-MM-DD.md       ← daily log (realtime)
      YYYY-Www.md         ← weekly summary
    archive/
      YYYY/
        YYYY-MM.md        ← monthly archive
```

---

## Templates

All templates are in `skills/memory-management/templates/`:
- `BOOTSTRAP.md` — init checklist (copy to `.agents/memory/` on first run)
- `USER.md` — user profile template
- `SOUL.md` — agent soul template
- `DEVICE.md` — device info template

---

## Hard Rules

- Always activate this skill at session start — no exceptions
- Vault is the source of truth — never duplicate vault content into memory
- Always decode shorthand before acting
- Always log every action — no silent operations
- Never delete notes without explicit user confirmation
- Never modify `USER.md`, `SOUL.md`, or `DEVICE.md` without logging the change
- When BOOTSTRAP exists → complete it before doing anything else
- When all BOOTSTRAP items are `[x]` → delete the file immediately