# src/embedders DOX

## Purpose

- Load embedding models, keep them cached on local disk, and expose one encode surface per backend to the rest of the service

## Ownership

- `models.py` — `EmbeddersEnum`, `EmbedderSpec`, and the `EMBEDDING_MODEL_CONFIG` registry (backend, output dim, load kwargs)
- `factory.py` — `get_embedding_manager`, the only supported way to build a manager, plus the `MANAGERS` backend table
- `schemas.py` — `CustomVector`, the id+vector shape for carrying embeddings around
- `locks.py` — `EMBED_LOCK`, the `threading.Lock` every caller holds while using the shared app-scoped embedder
- `managers/base.py` — `BaseEmbeddingManager`, the backend-agnostic lifecycle (`load_model`/`encode_text`/`encode_image`/`encode_video`/`unload`/context manager)
- `managers/hf_manager.py` — `GeneralEmbeddingManager`, the sentence-transformers backend
- `managers/omni_manager.py` — `OmniEmbeddingManager(GeneralEmbeddingManager)`, the multimodal sentence-transformers backend for EmbeddingGemma 2: `encode_inputs` takes `(Modality, text-or-path)` pairs and returns one row per input; images open through `src.utils.media.open_image`, so HEIC works
- `managers/cosmos_manager.py` — `CosmosEmbeddingManager`, the `trust_remote_code` `AutoModel` + `AutoProcessor` backend for Cosmos-Embed1

## Local Contracts

- A model is referenced only by an `EmbeddersEnum` member, never by a raw string; adding a model means adding the enum member and its `EMBEDDING_MODEL_CONFIG` entry together. `models.py` raises at import if a member has no entry
- Call sites build managers through `get_embedding_manager(model)`; the concrete class is chosen by `spec.backend`. Do not instantiate a manager class directly
- `spec.dim` is the contract for vector length and is what vector-store collections are sized against: `GeneralEmbeddingManager` passes it as `truncate_dim`, `CosmosEmbeddingManager` emits it natively (768)
- `GeneralEmbeddingManager` is the only path to a `SentenceTransformer`: it checks `MODELS_PATH/<model-id>` on disk first, otherwise downloads with `HF_AUTH_TOKEN` and persists atomically via a sibling `.part` directory. A failed save must leave no partial directory behind and must keep the in-memory model usable
- `CosmosEmbeddingManager` uses the HuggingFace cache layout under `MODELS_PATH` (`cache_dir=`) instead, because `save_pretrained` does not round-trip a remote-code model together with its processor. Both layouts stay inside `MODELS_PATH`
- `load_model()` is idempotent; use the context manager (`with get_embedding_manager(...) as m`) so `unload()` drops references on exit. Exception: the service's `GEMMA2_OMNI` manager is built once in `src.services.container.services_lifespan` and shared, so callers use it under `EMBED_LOCK` and never unload it
- `encode_text` is implemented by every backend; `encode_image` / `encode_video` raise `NotImplementedError` unless the backend has a vision/video tower. Cosmos and EmbeddingGemma 2 each put their modalities in one L2-normalised space, so a dot product is cosine similarity; the two spaces are not comparable with each other
- Cosmos `encode_video` accepts file paths or THWC uint8 frame arrays and stacks every clip of one call into a single batch, so callers must chunk large lists themselves
- `OmniEmbeddingManager.encode_inputs` groups inputs by modality: text gets `prompt_name="Document"` (queries must pass `SearchQuery`), images are opened with Pillow, and videos are decoded in chunks of `VIDEO_CHUNK_SIZE`. Each video is sampled at 1 fps, capped at `VIDEO_MAX_FRAMES` (32), and passed as PIL frames with explicit `video_metadata`. Never hand it video paths/URLs directly: that path decodes through torchcodec
- Model loading and encoding are synchronous and CPU/GPU-blocking; never call them directly inside an async route without offloading
- Video frames are decoded with PyAV (`av`) through `src.utils.video.sample_frames`: `decord` has no macOS wheels and `torchcodec` is deliberately not a dependency because its wheels need FFmpeg dylibs the host lacks — with it installed, even `import sentence_transformers` fails
- Cosmos-Embed1's remote code only loads under transformers 4.x (transformers 5 dropped `find_pruneable_heads_and_indices` and skips the `pos_embed` interpolation hook), while EmbeddingGemma 2 needs transformers ≥5.18 and sentence-transformers ≥6.1. The main env serves Gemma 2; Cosmos runs only from `.venv-cosmos` (recipe in the root `AGENTS.md`), and `require_supported_transformers()` fails loudly if Cosmos is loaded in the main env

## Work Guidance

- Log through `LoggerMixin` (`self.log_info` / `log_warning` / `log_error`), inherited from `BaseEmbeddingManager`
- Device and dtype come from `src.utils.models.pick_device` (cuda/bfloat16 → mps/float32 → cpu/float32)
- Modality assignment (user decision): `GEMMA2_OMNI` (`google/embeddinggemma-2`, 768-d, audio encoder disabled via `config_kwargs`) embeds text, images and video in the service, one shared space. `COSMOS_EMBED1_448P` is kept for manual use from `.venv-cosmos` only
- `GEMMA2_OMNI` is the only model wired into the service; `QWEN3_4B` and `COSMOS_EMBED1_448P` are exercised by smoke scripts. `QWEN3_8B`, `QWEN3_06B`, `JINA5_OMNI` and `GEMMA_03B` are registered but unproven and their `dim` values are unverified

## Verification

- Smoke scripts live in `cli/`: `uv run python -m cli.embeddinggemma`, `uv run python -m cli.qwen`, `.venv-cosmos/bin/python -m cli.nvidia_cosmos`, `uv run python -m cli.embedder_registry` (details in `cli/AGENTS.md`)
