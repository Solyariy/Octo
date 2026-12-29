# Octo Server Deploy & Update Loop

*Day-to-day commands for deploying changes from the dev Mac to the hosted `MacBookPro`. One-time server setup is in `docs/mac-server-setup.md`.*

## Update Loop (from Dev Mac)

1. Sync code (keeps server `.env`, `media_data/`, `qdrant_data/`, `telegram_data/`, `models/`, and `temp/` untouched):
   ```bash
   rsync -av --delete --exclude-from=rsync_exclude.txt ./ <host>:~/Octo/
   ```
2. SSH to `MacBookPro` → attach to the running session → stop the old process (`Ctrl+C`):
   ```bash
   ssh <host>
   tmux attach -t octo
   # press Ctrl+C
   ```
3. If dependencies or Alembic migrations changed:
   ```bash
   uv sync --frozen && uv run alembic upgrade head
   ```
4. Start Octo again and detach:
   ```bash
   uv run python -m src.main
   # wait for startup, then press Ctrl+B, then D
   ```

*(Single-writer rule: always stop the old process before starting the new one so two Telegram pollers never overlap.)*

## Pushing Server `.env` Changes

Only when `.env.server` changes (never part of routine code sync):

```bash
rsync -av --chmod=600 .env.server <host>:~/Octo/.env
```

Then restart Octo (steps 2 & 4 above). If `TELEGRAM_BOT_TOKEN`, `TELEGRAM_API_ID`, or `TELEGRAM_API_HASH` changed, also recreate the Bot API container on the server:

```bash
docker compose up -d --force-recreate telegram-bot-api
```

## Quick Verification

```bash
# On MacBookPro
curl -fsS http://localhost:8123/health
docker compose ps

# From dev Mac (over Tailscale Serve)
curl -fsS https://<macbookpro-magicdns-name>/health
```

## Useful `tmux` Commands

```bash
tmux ls               # list sessions
tmux attach -t octo   # view live logs / stop server
# inside tmux: Ctrl+B then D to detach without stopping
```

*(If you later migrate from `tmux` to `launchd`, replace steps 2 & 4 with `launchctl kickstart -k gui/$(id -u)/com.octo.api`.)*
