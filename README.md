# mhoc-skills

A categorized collection of reusable Agent Skills, workflows, helper scripts, and templates.

## Skill Catalog

| Category | Skill | Description |
| :--- | :--- | :--- |
| `video` | [`talking-head-cutaway-promo`](./skills/video/talking-head-cutaway-promo/SKILL.md) | Edits 9:16 talking-head video with Remotion, in two modes. **`subtitles-fx`**: your footage stays on screen with punchy animated subtitles, camera moves, transitions and sound effects, including Sinhala/Singlish. **`cutaway-promo`**: full-screen graphic cutaways, music and calm subtitles |

### What `talking-head-cutaway-promo` needs

- Python 3.10+, Node.js 18+, a full FFmpeg build on `PATH`, and internet (npm packages, models, and caption fonts during rendering). `scripts/doctor.py` checks all of this and prints the fix for anything missing.
- A person who speaks the language, to correct the transcript. Speech models make mistakes, above all in less common languages.
- Time. It runs without a GPU, but cutting out the speaker then takes about a minute or more per second of video.

**Third-party licences:** Remotion is free for individuals and companies of up to 3 people; larger companies need a [paid licence](https://remotion.dev/license). Robust Video Matting is GPL-3.0, is downloaded only when needed, and is not included here. Speech models have their own licences.

## Repository Structure

Skills live under `skills/<category>/<skill-name>/` so categories stay organized as the collection grows and discovery works out of the box with `npx skills` (which scans up to 3 levels deep inside `skills/`):

```text
mhoc-skills/
├── README.md
├── .gitignore
└── skills/
    └── <category>/
        └── <skill-name>/
            ├── SKILL.md          # Required: frontmatter + concise runbook
            ├── references/       # Optional: deep specs loaded on demand
            ├── scripts/          # Optional: reusable CLI helper scripts
            └── templates/        # Optional: drop-in starter components
```

## Installing a Skill

### Using the Skills CLI (`npx skills`)

```bash
# List available skills in this repository
npx skills add MHOC96/mhoc-skills --list

# Install one skill globally
npx skills add MHOC96/mhoc-skills@talking-head-cutaway-promo -g -y
```

### Manual Install (Claude Code / Antigravity / Local Agent)

Copy the individual skill directory into one of:
- **Claude Code:** `~/.claude/skills/<skill-name>/`
- **Antigravity, global:** `~/.gemini/skills/<skill-name>/`
- **Antigravity, project workspace:** `.agents/skills/<skill-name>/`

> **Note:** Antigravity's automatic `.agents/skills/*/SKILL.md` scanner traverses 1 level inside `skills/`. Install individual skills into `.agents/skills/<skill-name>/` (or `~/.gemini/skills/<skill-name>/`), or register nested paths explicitly in `skills.json`.

## Adding a New Skill

1. Pick or create a short, lowercase singular category folder under `skills/` (for example: `video`, `frontend`, `audio`, `automation`, `testing`, `docs`).
2. Create a lowercase hyphenated skill folder matching the `name:` field in its YAML frontmatter:
   `skills/<category>/<skill-name>/SKILL.md`.
3. Keep `SKILL.md` concise; move bulky specifications into `references/` and link them with relative paths (`./references/...`).
4. Put reusable, parameterized helpers in `scripts/` and zero-brand starters in `templates/`.
5. Verify there are no client names, secrets, emails, absolute local paths, or unverified claims before committing.
6. Add a row to the **Skill Catalog** table above.
