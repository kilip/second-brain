# Second Brain - Reusable AI Agent Skills

Reusable AI agent skills for managing an Obsidian vault, optimized for the **PARA + MOC** methodology.

## 🚀 Overview
This repository contains specialized skills for the Gemini CLI agent. These skills are designed to automate vault maintenance, manage knowledge workflows, and integrate seamlessly with Obsidian.

## 🛠️ Tech Stack
- **Languages**: Go, TypeScript
- **Agent**: Gemini CLI
- **Frameworks**: Fiber v3, Cobra (Go), Hono (TS)

## 📂 Project Structure
- `skills/`: Individual agent capabilities.
- `scripts/`: Supporting automation scripts.

## 🧠 Available Skills
### Install Service
- **Location**: `skills/install-service/`
- **Description**: Handles installation and synchronization services for the agent.
- **Components**:
    - `git-sync.py`: Automated git synchronization for the vault.
    - `SKILL.md`: Skill definition and instructions.

## 🏗️ Architecture
Integrates directly with the vault's PARA (Projects, Areas, Resources, Archives) structure and MOC (Map of Content) system.

## 💻 Usage
To use these skills, ensure they are linked or copied to your agent's skill directory (e.g., `.agents/skills/`).

```bash
# Example: Adding a skill
gemini skill add ./skills/install-service
```

## 🤝 Contributing
- Define new skills in `SKILL.md` format.
- Ensure all skills are documented and tested.
- Follow the PARA methodology for knowledge organization.
