# Hosting Octo on a Headless MacBook over Tailscale

*Set up 2026-12-27 · Day-to-day updates live in `docs/deploy-loop.md`; excluded sync paths in `rsync_exclude.txt`.*

## 1. Architecture

Octo runs as a **hybrid single-writer node** on the spare MacBook:

- **Colima (headless Docker VM):** `postgres`, `qdrant`, and `telegram-bot-api` (`--local` mode).
- **Native macOS (`uv run python -m src.main`):** FastAPI API, `OctoBot` (long-polling), `RecipeParseWorker`, and EmbeddingGemma 2 (native macOS keeps Apple Silicon MPS acceleration, which Linux Docker VMs lack).
- **Tailscale Serve:** terminates private HTTPS (`:443`) on the tailnet and proxies to `http://localhost:8123` (`src/main.py` stays bound to `localhost`).
- **GPU PC (`llama-swap`):** reached over the network via `LLAMA_SWAP_URL` for recipe ASR/OCR/SLM.

**Single-writer rule:** never run Octo on your dev Mac and on the server at the same time with the same `TELEGRAM_BOT_TOKEN` (two pollers conflict and drop updates).

## 2. Sync Code & Server `.env` (from Dev Mac)

Keep the repo inside `$HOME` on the server (e.g. `~/Octo`) so Colima's default `$HOME` mount covers `./qdrant_data` and `./telegram_data` with no extra mount flags.

1. Sync code (uses `rsync_exclude.txt` so venvs, caches, `cli/`, `docs/`, local state, and `.env` are never copied or deleted on the server):
   ```bash
   rsync -av --delete --exclude-from=rsync_exclude.txt ./ <host>:~/Octo/
   ```
2. Push server-specific environment config separately (keep a local, gitignored `.env.server` with server values for `POSTGRES_URL`, `QDRANT_URL`, `TELEGRAM_API_URL`, `LLAMA_SWAP_URL`, etc.):
   ```bash
   rsync -av --chmod=600 .env.server <host>:~/Octo/.env
   ```

## 3. Headless Docker via Colima (on Server)

Install Colima, Docker CLI, and the Compose v2 plugin:

```bash
brew install colima docker docker-compose
```

Wire the Compose v2 plugin into `~/.docker/config.json` and **remove `"credsStore": "desktop"`** (without Docker Desktop installed, `docker pull` fails looking for `docker-credential-desktop`):

```json
{
  "auths": {},
  "currentContext": "colima",
  "cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"]
}
```

*(On Intel Macs, replace `/opt/homebrew` with `/usr/local`.)*

Start Colima with 4 GiB RAM (the default 2 GiB is tight for Postgres + Qdrant + large Telegram file transfers; 4 GiB leaves plenty of macOS RAM for native EmbeddingGemma 2) and enable start-on-boot:

```bash
colima start --cpu 2 --memory 4
docker context use colima
docker compose version      # verify v2/v5 plugin loads
brew services start colima  # auto-start Colima on login/boot
```

**Sizing tips:**
- Check VM allocation anytime with `colima list`. To resize later (keeps volumes/images): `colima stop && colima start --cpu 2 --memory 4`.
- Prefer **one Colima VM** for always-on services and set per-container `mem_limit` / `cpus` in `docker-compose.yml` rather than running multiple concurrent Colima profiles. Use `docker stats` to inspect real usage.

## 4. Start Datastores, Dependencies & Migrations (on Server)

```bash
cd ~/Octo
mkdir -p telegram_data
docker compose up -d --wait postgres qdrant telegram-bot-api
uv sync --frozen
uv run alembic upgrade head
```

## 5. Run Octo Server (on Server)

### Current setup: `tmux`

Survives SSH disconnects and lets you attach to live logs easily (note: does not auto-restart on crash or auto-start after a reboot):

```bash
brew install tmux
cd ~/Octo
tmux new -s octo
uv run python -m src.main
```

First startup downloads EmbeddingGemma 2 into `models/`. Wait until uvicorn is listening on `localhost:8123`, then detach with **`Ctrl+B` then `D`**.

Verify locally:
```bash
curl -fsS http://localhost:8123/health
# {"ok":true}
```

### Optional upgrade: `launchd` (auto-restart & start on login)

When you want crash recovery and automatic startup without manual `tmux`, check `which uv`, create `~/Octo/logs`, and save `~/Library/LaunchAgents/com.octo.api.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.octo.api</string>

  <key>WorkingDirectory</key>
  <string>/Users/oleksandrskromnov/Octo</string>

  <key>ProgramArguments</key>
  <array>
    <string>/opt/homebrew/bin/uv</string>
    <string>run</string>
    <string>python</string>
    <string>-m</string>
    <string>src.main</string>
  </array>

  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>

  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>

  <key>StandardOutPath</key>
  <string>/Users/oleksandrskromnov/Octo/logs/octo.out.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/oleksandrskromnov/Octo/logs/octo.err.log</string>
</dict>
</plist>
```

Manage the agent:
```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.octo.api.plist
launchctl kickstart -k gui/$(id -u)/com.octo.api   # restart
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.octo.api.plist
```

## 6. Expose Privately via Tailscale Serve

Enable **Serve** (tailnet-only HTTPS) and leave **Tailscale Funnel OFF** (Funnel exposes endpoints to the public internet; only needed later if hosting the Telegram Mini App):

```bash
tailscale serve --bg 8123
tailscale serve status
```

Test from your dev Mac:
```bash
curl -fsS https://<macbookpro-magicdns-name>/health
```

## 7. Host Hygiene & Data Tiers

- **Prevent sleep on power:**
  ```bash
  sudo pmset -c sleep 0 disksleep 0
  ```
- **FileVault caveat:** if FileVault is enabled, the MacBook pauses at the unlock screen after a power loss until unlocked locally.
- **Data backup priorities:**
  - **Irreplaceable (back up off-host):** `./media_data/` (originals + thumbnails) and Postgres `pgdata` (via `pg_dump`, never raw file copy while running).
  - **Derived / rebuildable:** `./qdrant_data/` (snapshots or re-embed from Postgres + `./media_data/`).
  - **Cache / staging (never back up):** `./models/`, `./temp/`, `./telegram_data/`.

## 8. Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `docker: unknown command: docker compose` | Install `docker-compose` via Homebrew and set `cliPluginsExtraDirs` in `~/.docker/config.json` (or symlink into `~/.docker/cli-plugins/`). |
| `docker-credential-desktop: executable file not found` | Remove `"credsStore": "desktop"` from `~/.docker/config.json`. |
| Telegram `409 Conflict` / missing updates | Stop Octo on the dev Mac; only one poller may run per bot token. |
| Container OOM-killed during video upload/search | Increase Colima RAM (`colima stop && colima start --cpu 2 --memory 4`) and inspect `docker stats`. |
