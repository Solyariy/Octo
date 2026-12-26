# src/utils DOX

## Purpose

- Dependency-light helpers shared across the service: logging, retry logging, type aliases, time/id generation, HTTP downloads, device choice, video sampling

## Ownership

- `logs.py` — structlog configuration, `main_logger`, `Logger` static facade, `LoggerMixin`
- `order.py` — `get_model_path`, UTC/Kyiv clocks, `get_uuid_str`, `get_log_id`
- `annotations.py` — `StrUUID`, `LocalFilePath`, `Timestamp` pydantic-annotated `NewType`s
- `basic.py` — `download_file` and `download_and_save_file`, aiohttp downloads that stream to disk with aiofiles; `describe_error`, the `Type: message` failure text (unwraps tenacity `RetryError`) stored by `OmniPipeline` and the recipe worker
- `models.py` — `pick_device`, the torch device/dtype choice shared by every model backend
- `video.py` — `sample_frames` (PyAV frame sampling), `sample_keyframes` (fps sampling as PIL images, near-duplicate frames dropped by 64x64 grayscale diff, capped at `max_frames`) and `video_duration` (stream length in seconds) for video models; `frame_rotation`, `upright_array`, `upright_image`: every decoded frame is turned upright by its display rotation (phones store portrait clips as rotated landscape frames), so both samplers and the thumbnails in `media.py` see what a player shows
- `media.py` — stored-media helpers: importing it registers the pillow-heif opener (HEIC/HEIF for every `Image.open` in the process); `open_image`, `guess_mime` (`application/octet-stream` fallback), `with_real_image_suffix` (renames an image after its actual format), `probe_image`/`probe_video` → `MediaProbe(width, height, duration_s)` (EXIF orientation and video display rotation applied), `image_thumbnail`/`video_thumbnail` → JPEG bytes (longest side 480, video frame near 1 s, upright)
- `audio.py` — `load_audio`, PyAV decode of the first audio stream to mono float32 at 16 kHz (`SPEECH_SAMPLE_RATE`); empty array when there is no audio stream
- `tenacity_logs.py` — `tenacity_log_before` / `tenacity_log_before_sleep` / `tenacity_log_after`, tenacity retry hooks that log each attempt through `Logger`

## Local Contracts

- Modules here must not import from `src.api`, `src.db` or `src.embedders`; only `src.settings`, `src.utils.*`, and third-party packages
- Download helpers take an `aiohttp.ClientSession` as an argument and never create or close one; the session's lifetime belongs to `src.services.container.services_lifespan`
- structlog is configured once, at import of `logs.py`, rendering to stdout with `ConsoleRenderer` at DEBUG level and uvicorn loggers pinned to WARNING; do not reconfigure it elsewhere
- Classes log via `LoggerMixin`, which prefixes `[ClassName]` and passes `increase_depth=2`; free functions call `Logger.info/debug/warning/error` directly
- `Logger` methods are wrapped by `inject_traceback`, which walks the caller frame to attach `(file, line)` — any new log level must keep the `increase_depth` contract or locations will point at the wrong frame
- `Logger.error` always attaches `traceback.format_exc()`, so call it from inside an `except` block
- Every log line carries `log_id` from `get_log_id()`, the only writer of the `LOG_ID` ContextVar defined in `src.settings`: when the var is unset in the current context it generates a UUID and sets it. `src.api.middleware.trace_requests` logs before calling the route, so the id is bound in the request's context and its logs, background tasks and `to_thread` work share it. Outside a request (CLI scripts) the first log line binds one id for the whole run
- `models.py`, `video.py`, `media.py` and `audio.py` may import torch, PyAV and Pillow plugins, but must stay model-agnostic: no HuggingFace model ids, no manager classes

## Work Guidance

- Keep helpers pure and synchronous unless they do I/O; anything needing a datastore or a model belongs in its own package
- `sample_frames` falls back to a full decode pass to count frames when the container header omits it (WebM/Matroska), so it is O(clip length) on those inputs

## Verification

- No automated checks
