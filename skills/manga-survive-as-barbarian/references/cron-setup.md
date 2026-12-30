# Cron Scheduling (Zero-Token `no_agent` Mode)

Hermes's `--no-agent` cron mode executes a script directly without invoking an LLM and only delivers messages when `stdout` is non-empty (silent when no new chapters are found).

Because Hermes restricts `--script` paths to `${HERMES_HOME}/scripts/`, this skill keeps all real logic inside `scripts/` and ships a thin shim (`assets/manga_survive_sync.sh`) to copy into `${HERMES_HOME}/scripts/`.

## 1. Install the Shim Script

```bash
cp "${HERMES_HOME}/skills/rainbowskills/manga-survive-as-barbarian/assets/manga_survive_sync.sh" \
   "${HERMES_HOME}/scripts/manga_survive_sync.sh"
chmod +x "${HERMES_HOME}/scripts/manga_survive_sync.sh"
```

Verify that it stays completely silent when up to date:

```bash
"${HERMES_HOME}/scripts/manga_survive_sync.sh"
```

## 2. Create the Cron Job via CLI

Example: check twice a day (11:00 and 21:00 `Europe/Rome`), download new chapters automatically with a 60s delay, and notify Discord channel `<DISCORD_CHANNEL_ID>` only when new chapters are downloaded or an error occurs:

```bash
hermes cron create "0 11,21 * * *" \
  "Sync Surviving The Game as a Barbarian chapters" \
  --name "manga-survive-as-barbarian-sync" \
  --no-agent \
  --script "manga_survive_sync.sh" \
  --timezone "Europe/Rome" \
  --deliver "discord:<DISCORD_CHANNEL_ID>" \
  --no-wrap-response
```

## 3. Useful Management Commands

```bash
# List jobs and find the job ID
hermes cron list

# Trigger an immediate test run
hermes cron run <job_id>

# Pause / resume / remove
hermes cron pause <job_id>
hermes cron resume <job_id>
hermes cron remove <job_id>
```

Error/stderr logs from cron executions are appended to `${HERMES_HOME}/cache/scratch/manga_survive_cron.log`.
