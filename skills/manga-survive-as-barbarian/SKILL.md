---
name: manga-survive-as-barbarian
description: >-
  Check for newly released chapters of Surviving The Game as a Barbarian
  and download them. Use when checking for new chapter releases, syncing
  or downloading missing chapters, or re-downloading a specific chapter.
version: 1.4.1
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [manga, anime, webtoon, toongod, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_MANGA_PATH
    prompt: Where should downloaded manga and webtoon chapters be stored?
    help: Root directory for the manga BRAIN library (e.g., ~/BRAIN/manga)
    required_for: full functionality
  - name: CRON_CAMOFOX_URL
    prompt: What is the URL of the Camofox browser server?
    help: Self-hosted Camofox REST endpoint (e.g., http://camofox-browser:9377)
    required_for: full functionality
---

# Manga Sync — Surviving The Game as a Barbarian (`manga-survive-as-barbarian`)

Checks ToonGod for newly released chapters of *Surviving The Game as a Barbarian* and downloads them into `${BRAIN_MANGA_PATH}/survive-as-barbarian/`, tracking the last downloaded chapter in `state.json` so subsequent runs only fetch new releases.

## When to Use
Invoke this skill whenever the user asks to:
- Check whether new chapters of *Surviving The Game as a Barbarian* are available on ToonGod.
- Sync or download missing chapters into `${BRAIN_MANGA_PATH}/survive-as-barbarian/`.
- Re-download a specific chapter (e.g., after a partial or corrupted download) using `--chapter <N> --force`.
- Set up or troubleshoot automated scheduled syncing via Hermes cron (`references/cron-setup.md`).

## Step-by-Step Procedure

1. **Verify Environment Configuration:**
   - Confirm that `${BRAIN_MANGA_PATH}` and `${CRON_CAMOFOX_URL}` are set and non-empty. If either is missing, stop immediately and ask the user to configure it before proceeding.
2. **Resolve the Bundled Script Path:**
   - Dynamically resolve `<path-to-skill>/scripts/sync_chapters.py` (or `<path-to-skill>/scripts/cron_sync.sh`) relative to this installed skill directory. Never hardcode host-specific installation paths.
3. **Select and Execute the Right Mode:**
   - **Check only (no download):**
     ```bash
     python3 <path-to-skill>/scripts/sync_chapters.py --check-only --json
     ```
   - **Download all new chapters** (default 60s delay between chapters; run in a background terminal process for large catch-ups rather than spawning subagents):
     ```bash
     python3 <path-to-skill>/scripts/sync_chapters.py --json
     ```
   - **Download with custom delay or per-run cap:**
     ```bash
     python3 <path-to-skill>/scripts/sync_chapters.py --delay 60 --max-chapters 5 --json
     ```
   - **Re-download a specific chapter:**
     ```bash
     python3 <path-to-skill>/scripts/sync_chapters.py --chapter 175 --force --json
     ```
   - **Zero-token cron mode (`--no-agent`):**
     ```bash
     bash <path-to-skill>/scripts/cron_sync.sh
     ```
4. **Evaluate Exit Status and Format Output:**
   - Inspect both the exit code, `stdout` JSON summary, and any `stderr` messages.
   - Format the final response using the **Output Templates** below, omitting conversational filler and wrapping every external URL in angle brackets (`<https://...>`).

## Output Templates

Omit conversational filler. Always wrap any external URL in angle brackets (`<https://...>`) to suppress chat link previews.

### Silent Cron Rule (Automated Runs)
- **Agent-mode cron run with no new chapters and no errors:** output **exactly** `[SILENT]` and nothing else.
- **`--no-agent` cron script (`scripts/cron_sync.sh` / `--notify`):** stays silent by emitting empty `stdout` when up to date.

### Interactive Status Check (`--check-only`)
```markdown
**Surviving The Game as a Barbarian** — stato capitoli
- Ultimo scaricato: `<last_downloaded_before or none>`
- Ultimo online: `<latest_online>` (<https://www.toongod.org/webtoon/surviving-the-game-as-a-barbarian/>)
- Nuovi disponibili: `<comma-separated list or "nessuno">`
```

### Sync Completed (New Chapters Downloaded and/or Errors)
```markdown
**Surviving The Game as a Barbarian** — sincronizzazione completata
- Scaricati (`<count>`):
  - `<folder>`: `<images>` immagini (`<mb>` MB)
- Errori (`<count>`, omit section if 0):
  - `chapter-<label>`: `<error or downloaded/expected immagini>`
```

## Error Handling & Fallbacks
- **Missing `${BRAIN_MANGA_PATH}` or `${CRON_CAMOFOX_URL}`:** Do not assume default paths or endpoints. Report the `stderr` message clearly and ask the user to set the missing environment variable.
- **Camofox unreachable or Cloudflare challenge timeout:** If `toongod_client.py` cannot reach `${CRON_CAMOFOX_URL}` or the Cloudflare JS challenge does not clear within 30s, verify that the Camofox container is running and reachable, then retry.
- **ToonGod 404, Cloudflare block, or changed URL/CDN pattern:** If `fetch_available_chapters` or `fetch_chapter_image_urls` fails repeatedly (HTTP 404, empty chapter list, or zero matching images on `i.tngcdn.com`), check `<https://www.toongod.org/>` to verify whether the series URL or image CDN changed, do not mark chapters as downloaded, and notify the user with the exact error.
- **Partial download or corrupted `state.json`:** Report the failed chapters or `state.json` error verbatim from `stderr` and suggest re-downloading affected chapters via `--chapter <N> --force`.

## Architecture
- `scripts/toongod_client.py`: Decoupled network/scraping client (Python stdlib only). Opens an ephemeral Camofox REST session (`${CRON_CAMOFOX_URL}`) to bypass Cloudflare on HTML pages while reusing `cf_clearance` cookies across chapters, extracts chapter links and CDN image URLs directly from the DOM, downloads images with magic-byte validation (JPEG/PNG/WebP/GIF), and tears down the Camofox session on exit.
- `scripts/sync_chapters.py`: CLI orchestrator. Reads/updates `${BRAIN_MANGA_PATH}/survive-as-barbarian/state.json`, compares against the online chapter list, downloads missing chapters in sequential order, enforces a configurable delay between chapters, and closes the Camofox session in `finally`.
- `scripts/cron_sync.sh`: Thin wrapper for `--no-agent` cron runs that resolves `${HERMES_HOME}` and the Python binary dynamically.

## Storage & Conventions
Follows `${BRAIN_MANGA_PATH}/AGENTS.md` (when present):
- Series folder: `${BRAIN_MANGA_PATH}/survive-as-barbarian/`
- Chapter folders: `chapter-001/`, `chapter-002/`, ..., `chapter-175/`
- Page filenames: `001.<ext>`, `002.<ext>`, ... (3-digit zero-padded in reading order, preserving original extension)
- State file: `${BRAIN_MANGA_PATH}/survive-as-barbarian/state.json`

## Cron Scheduling
This skill is designed to run on a zero-token `--no-agent` Hermes cron job (silent when up to date, notifies only on newly downloaded chapters or errors). Because Hermes requires `--script` files to live in `${HERMES_HOME}/scripts/`, a deployable shim template is bundled in `assets/manga_survive_sync.sh`. See `references/cron-setup.md` for installation and verified `hermes cron create` CLI commands.

## Pitfalls
- **Cloudflare on HTML:** Direct `curl`/`urllib` requests to `toongod.org` HTML pages get blocked; `toongod_client.py` uses a local Camofox browser session (`${CRON_CAMOFOX_URL}`) and waits for the JS challenge to clear before reading the DOM.
- **CDN headers:** `i.tngcdn.com` requires `Referer: https://www.toongod.org/` and a standard browser `User-Agent`.
- **Small valid WebP panels:** Transition/spacer WebP panels can be under 1 KB (e.g., 996 bytes). Validate images via magic bytes (`RIFF....WEBP`, `\xff\xd8\xff`, PNG header), never an arbitrary minimum byte threshold.
