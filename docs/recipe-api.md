# Recipe API: integrating another service

*Contract for callers of `/api/recipes` (e.g. the DRF recipe app). Code: `src/api/routes/recipes.py`, `src/services/recipe_jobs.py`, `src/services/recipe_webhook.py`.*

## Flow

1. The caller POSTs a reel url plus its own `callback_url` to `POST /api/recipes/parse`. Octo answers `202` with a `job_id` right away.
2. Octo's worker runs jobs one at a time (llama-swap holds one model at a time), so a job may wait behind others:
   - reuse an earlier successful parse of the same reel with the same config and `force_av`, unless `force`
   - otherwise prepare the reel from the disk cache, scraping it only if it is missing
   - run the named pipeline on the GPU PC
3. When the job ends, Octo POSTs a `RecipeWebhookPayload` to `callback_url`, on success and on failure alike.
4. If the webhook is lost, `GET /api/recipes/parse/{job_id}` returns the same state.

A parse takes from about 30 s to a few minutes.

## Auth

Every route needs `X-API-Key: <RECIPE_API_KEY>`. A missing or wrong key gives `401`. If `RECIPE_API_KEY` is unset on the server, the routes answer `503`.

## Endpoints

### `GET /api/recipes/configs`

```json
[{"name": "base", "keywords": ["qwen27", "base", "golden"], "kind": "asr-ocr-slm",
  "components": {"asr": "whisper-large-v3-turbo", "ocr": "qwen3.5-2b-q8-ocr", "slm": "qwen3.5-27b-q3kxl"}}]
```

### `POST /api/recipes/parse`

```json
{
  "url": "https://www.instagram.com/reel/DcqUwgqugH2/",
  "callback_url": "https://recipes.example/api/octo/webhook/",
  "config": "base",
  "force_av": false,
  "force": false,
  "external_id": "42"
}
```

- `url` must be an Instagram reel or post url. Anything else gives `422`.
- `config` is a name or keyword from `/configs`. The default is `base`. An unknown config gives `422`. The job stores the resolved name.
- `force_av` runs the audio/video stages even when the caption alone gives a complete recipe.
- `force` skips reuse of an earlier result.
- `external_id` is optional (≤255 chars) and is sent back in the webhook.

Response `202`:

```json
{"job_id": "1b4e…", "status": "pending", "config": "base", "log_id": "9c0d…"}
```

`log_id` is also the `X-Request-ID` header. Grep the Octo log for it.

### `GET /api/recipes/parse/{job_id}`

Returns the job row:
- `status`: `pending` | `in_process` | `success` | `failed`
- `recipe`, `error`, `reused_from`
- `webhook_status`: `pending` | `delivered` | `failed`
- `webhook_attempts`, `webhook_error`
- timestamps

An unknown id gives `404`.

## Webhook

`POST <callback_url>` with `Content-Type: application/json` and these headers:
- `X-Octo-Job-Id: <job_id>`
- `X-Octo-Signature: sha256=<hex HMAC-SHA256 of the raw body, key RECIPE_WEBHOOK_SECRET>`. Omitted when the secret is unset.

```json
{
  "job_id": "1b4e…",
  "external_id": "42",
  "url": "https://www.instagram.com/reel/DcqUwgqugH2/",
  "shortcode": "DcqUwgqugH2",
  "config": "base",
  "status": "success",
  "recipe": {
    "title": "Tofu from any legume",
    "servings": 4,
    "ingredients": [{"name": "chickpeas", "quantity": 200, "unit": "g", "notes": "dried"}],
    "steps": [{"order": 1, "instruction": "Soak overnight", "method": null, "temperature": null, "duration_min": null}],
    "cooking_methods": ["boil"],
    "equipment": ["blender"],
    "total_time_min": 60
  },
  "error": null,
  "path": "av",
  "reused": false,
  "models": {"asr": "whisper-large-v3-turbo", "ocr": "qwen3.5-2b-q8-ocr", "slm": "qwen3.5-27b-q3kxl"},
  "stage_seconds": {"caption": 4.1, "asr": 9.8, "ocr": 21.3, "combine": 38.0},
  "parse_seconds": 73.2
}
```

### Payload fields

- `recipe` is `src/recipe_parser/recipe/schemas.Recipe`. All text is English, and `quantity` is a number, a phrase or `null`.
- `status: "failed"` comes with `recipe: null` and an `error`, either `"no_recipe: …"` or `"<ExceptionType>: <message>"`.
- `path` is `caption` when the description alone gave the recipe, and `av` when the audio and video were used.
- `parse_seconds` is the sum of the stage times.
- A `reused` job carries the original job's recipe, models and times.

### Delivery and retries

- Any `2xx` counts as delivered.
- A non-2xx answer, a timeout (`RECIPE_WEBHOOK_TIMEOUT_S`, 10 s) or a connection error is retried up to `RECIPE_WEBHOOK_ATTEMPTS` times (default 5) with exponential backoff (2, 4, 8, 16 s). After that the job keeps `webhook_status: failed`.
- A webhook cut off by an Octo restart is sent again on the next start. The receiver must be idempotent on `job_id`.

## Receiver (Django / DRF)

```python
import hashlib, hmac, json

from django.conf import settings
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
def octo_webhook(request):
    expected = "sha256=" + hmac.new(
        settings.OCTO_WEBHOOK_SECRET.encode(), request.body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("X-Octo-Signature", "")):
        return Response(status=401)
    payload = json.loads(request.body)
    # Upsert by payload["job_id"]; payload["external_id"] is your own id.
    ...
    return Response(status=204)
```

Verify the signature on `request.body`, the raw bytes, before parsing it.

## Server settings (`.env`)

| Setting | Default | Meaning |
|---|---|---|
| `RECIPE_API_KEY` | unset (routes 503) | Shared key callers send as `X-API-Key` |
| `RECIPE_WEBHOOK_SECRET` | unset (unsigned) | HMAC key for `X-Octo-Signature` |
| `RECIPE_WEBHOOK_TIMEOUT_S` | 10 | Per-attempt webhook timeout |
| `RECIPE_WEBHOOK_ATTEMPTS` | 5 | Webhook attempts before `failed` |
| `RECIPE_WORKER_POLL_S` | 30 | Idle worker re-check interval; new jobs wake it at once |

## Network

- Octo must reach the GPU PC's llama-swap (`LLAMA_SWAP_URL`, LAN only).
- The caller's `callback_url` must be reachable from Octo. `localhost` works only when both run on the same host outside Docker.
- Local test receiver: `make webhook-sink` with `callback_url=http://localhost:9000/octo-webhook`.
