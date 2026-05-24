---
name: google-auth
description: "Google authentication skill for Obsidian vault agent. Manages Google account credentials using Authorization Code flow (installed app). Supports multi-account, auto-refresh, and scope delegation. Use as a dependency skill — call get_token(email, scopes) or require_account(scopes) from other skills that need Google API access."
user-invocable: true
---

# SKILL: Google Authentication

Manages Google Authentication credentials for the vault agent. Designed as a **dependency skill** — other skills that need Google API access simply call `get_token()` or `require_account()`.

---

## When to Use This Skill

Triggers:
- Another skill needs access to a Google API (Drive, Calendar, Gmail, Sheets, etc.)
- User says: "login to Google", "connect Google account", "add Google account"
- User says: "logout Google", "remove Google account"
- User says: "list connected Google accounts", "which Google accounts are connected"
- Credentials are expired and re-auth is required

---

## File Structure

```
skills/
  google-auth/
    SKILL.md          ← this file
    google_auth.py    ← main script

.agents/
  credentials/
    toni-at-gmail-dot-com.json    ← token per account
    work-at-company-dot-com.json
  memory/
    logs/
      YYYY-MM-DD.md   ← all actions logged here
  .gitignore          ← credentials/ must be excluded from git
```

### Credential Filename Format

Email is encoded into the filename:
- `@` → `-at-`
- `.` → `-dot-`

| Email | Filename |
|-------|----------|
| `toni@gmail.com` | `toni-at-gmail-dot-com.json` |
| `work@company.co.id` | `work-at-company-dot-co-dot-id.json` |

### Token File Format

```json
{
  "email": "toni@gmail.com",
  "access_token": "ya29.xxx",
  "refresh_token": "1//xxx",
  "token_type": "Bearer",
  "expires_at": 1748765432.0,
  "expires_in": 3600,
  "scope": "https://www.googleapis.com/auth/drive openid",
  "saved_at": "2026-05-24T10:30:00+00:00"
}
```

---

## One-Time Setup

Ensure `.agents/.gitignore` contains:

```
credentials/
```

If it does not exist yet:

```bash
echo "credentials/" >> .agents/.gitignore
```

---

## Usage as a Dependency Skill

This is the primary way other skills use this skill.

### Import

```python
import sys
sys.path.insert(0, str(vault_root / "skills" / "google-auth"))
from google_auth import get_token, require_account
```

### `get_token(email, scopes)` — Account is known

```python
token = get_token(
    email="toni@gmail.com",
    scopes=["https://www.googleapis.com/auth/drive.readonly"]
)

headers = {"Authorization": f"Bearer {token}"}
```

**Behavior:**
- Token valid → return immediately (zero network call)
- Token expired → silent refresh (one network call)
- Refresh failed → open browser for full auth flow

### `require_account(scopes)` — Account is unknown

```python
email, token = require_account(
    scopes=["https://www.googleapis.com/auth/calendar"]
)
```

**Behavior:**
- 0 accounts saved → trigger login flow
- 1 account saved → use it automatically
- 2+ accounts saved → ask user which one to use

---

## CLI Usage

### Login a new account

```bash
# Login with default scopes (userinfo + openid)
uv run skills/google-auth/google_auth.py login

# Login a specific account
uv run skills/google-auth/google_auth.py login --account toni@gmail.com

# Login with specific scopes
uv run skills/google-auth/google_auth.py login \
  --account toni@gmail.com \
  --scopes https://www.googleapis.com/auth/drive \
            https://www.googleapis.com/auth/calendar
```

### List connected accounts

```bash
uv run skills/google-auth/google_auth.py list
```

Output:
```
Account                                  Status
-------------------------------------------------------
toni@gmail.com                           ✅ valid
work@company.com                         🔄 needs refresh
old@gmail.com                            ❌ expired / needs login
```

### Print a valid token (for debugging / scripting)

```bash
uv run skills/google-auth/google_auth.py token \
  --account toni@gmail.com \
  --scopes https://www.googleapis.com/auth/drive
```

### Logout

```bash
uv run skills/google-auth/google_auth.py logout --account toni@gmail.com
```

Logout will:
1. Revoke the token at Google
2. Delete the local credential file

---

## Auth Flow Diagram

```
get_token(email, scopes)
        │
        ▼
  Load token file
        │
   File exists? ──── NO ──────────────────────┐
        │                                      │
       YES                                     │
        │                                      │
   Token expired? ── NO → return access_token  │
        │                                      │
       YES                                     │
        │                                      │
   Refresh token? ── SUCCESS → return token    │
        │                                      │
      FAIL                                     │
        │                                      ▼
        └──────────────────► Full Auth Flow
                                    │
                              Open browser
                                    │
                           User logs in & approves
                                    │
                           Capture code via localhost
                                    │
                           Exchange code → tokens
                                    │
                           Save to credentials/
                                    │
                             return access_token
```

---

## Scope Reference

Common scopes used by other skills:

| Google Service | Scope |
|----------------|-------|
| Drive (read) | `https://www.googleapis.com/auth/drive.readonly` |
| Drive (full) | `https://www.googleapis.com/auth/drive` |
| Gmail (read) | `https://www.googleapis.com/auth/gmail.readonly` |
| Gmail (send) | `https://www.googleapis.com/auth/gmail.send` |
| Calendar (read) | `https://www.googleapis.com/auth/calendar.readonly` |
| Calendar (full) | `https://www.googleapis.com/auth/calendar` |
| Sheets (read) | `https://www.googleapis.com/auth/spreadsheets.readonly` |
| Sheets (full) | `https://www.googleapis.com/auth/spreadsheets` |
| User info | `https://www.googleapis.com/auth/userinfo.email` |

> **Least privilege:** Always request the minimum scopes needed for the task.

---

## Multi-Account

This skill supports multiple Google accounts simultaneously. Each account is stored in a separate file under `.agents/credentials/`.

```
.agents/credentials/
  toni-at-gmail-dot-com.json        ← personal account
  work-at-company-dot-com.json      ← work account
```

Other skills calling `require_account()` will automatically prompt the user to select an account when more than one is available.

---

## Logging

All actions are written to the daily log file following the memory-management skill format:

```
2026-05-24 10:30:01+08:00 [INFO] Token valid for toni@gmail.com, returning from cache
2026-05-24 10:45:22+08:00 [INFO] Refreshing access token for toni@gmail.com...
2026-05-24 10:45:23+08:00 [INFO] Token saved: toni-at-gmail-dot-com.json
2026-05-24 11:02:45+08:00 [INFO] Full auth flow required for work@company.com
2026-05-24 11:03:10+08:00 [INFO] Authentication successful for work@company.com
```

---

## Hard Rules

- Always exclude `credentials/` from git via `.agents/.gitignore`
- Never log the contents of `access_token` or `refresh_token`
- Always request the minimum scopes needed — never request unused scopes
- If `refresh_token` is absent from the token response → do not panic; Google only issues a refresh_token once (when `prompt=consent`); the existing token remains valid
- If the user revokes access from Google Account settings → delete local credentials and trigger a fresh login
