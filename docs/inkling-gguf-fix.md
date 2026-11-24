# Fix Inkling 2 Mini GGUFs for llama.cpp

*Verified on 2026-11-22 with llama.cpp `afe77e18f` and `unsloth/Inkling-2-Mini-GGUF` revision `ae9327c5`. Q2_K_XL and Q3_K_XL have been patched and run. IQ3_XXS has the same architecture and loop tensor types, but is untested.*

## When to use this

Use this fix when an Unsloth Inkling 2 Mini GGUF fails on a llama.cpp build that includes PR #32694:

```text
error loading model: check_tensor_dims: tensor 'blk.24.attn_q.weight' not found
```

Builds older than that PR fail earlier with `unknown model architecture: 'inkling2'`. Update llama.cpp first.

Check for a re-uploaded GGUF before patching. If Unsloth publishes files with architecture `inkling2_loop`, use those and skip this guide.

## Cause

The model stores **24 physical layers**. Layers 6 to 17 run 3 times, so it applies **48 effective layers**: `6 + (12 × 3) + 6`. The Unsloth files record 48 and use an older loop format, so llama.cpp looks for layers that do not exist.

Changing only `block_count` is not enough. With architecture `inkling2`, llama.cpp does not read the loop tensors, so the load fails its tensor-count check. Bypassing that check would run the model without its loop.

## What the patch changes

| Part | Old | New |
|---|---|---|
| Architecture and key prefix | `inkling2` | `inkling2_loop` |
| Layer count | `block_count = 48` | `block_count = 24` |
| Per-layer arrays | 48 effective-layer values | 24 physical-layer values |
| Loop keys | `num_loops`, `loop.core_start`, `loop.core_end` | `loop.count`, `loop.start`, `loop.end` |
| Controller tensors (144) | `loop_{attn,k,v,mlp}_{down,gain,forget}` | `loop_{q,k,v,ffn}_ctrl_{down,gain,forget}` |
| Message queries | `loop_res_query`, `loop_kv_res_query` | 12 `blk.N.loop_msg_query` tensors, rows `q[2i], kv[2i], kv[2i+1], q[2i+1]` |

All other weights are copied unchanged. The script never edits the source file. It stops if the layout is unexpected, compares every preserved weight byte for byte, and refuses to overwrite an existing output.

## Patch a quant

Run this from the repository root on the Mac. Set `Q` to `Q2_K_XL`, `IQ3_XXS` or `Q3_K_XL`. Each output is about the size of its source.

```bash
Q=Q2_K_XL
awk '/^```python/{f=1;next} /^```/{f=0} f' docs/inkling-gguf-fix.md |
  ssh pc "S=\$(ls -d ~/.cache/huggingface/hub/models--unsloth--Inkling-2-Mini-GGUF/snapshots/* | head -1); python3 -I - \"\$S/Inkling-2-Mini-UD-$Q.gguf\" \"\$HOME/Work/llama/patched/Inkling-2-Mini-UD-$Q-loop.gguf\""
```

A successful run reports `tensors 734 -> 744; renamed 144; added 12` and `global layers: [5, 11, 17, 23]`.

## Run and test

```bash
ssh pc '~/Work/llama.cpp/build/bin/llama-server -m ~/Work/llama/patched/Inkling-2-Mini-UD-Q2_K_XL-loop.gguf --host 127.0.0.1 --port 8091 --n-gpu-layers 999 --flash-attn on --jinja --ctx-size 16384 --parallel 1'
```

Send `reasoning_effort` at the top level of each chat request:

```json
{"messages": [{"role": "user", "content": "What is 17 * 23? Reply with only the number."}], "temperature": 0, "reasoning_effort": "low", "max_tokens": 4096}
```

- **Use `low`.** The template defaults to effort 0.9 and ignores `enable_thinking: false`. `none` still produced reasoning and did worse in the recipe test.
- **Allow about 4,096 tokens.** At 2,048, reasoning can cut off the JSON.
- **Check quality as well as loading.** Test arithmetic, English, Ukrainian and JSON output, and look for garbled text.

## Q2_K_XL results

- It uses about 11.9 GB of VRAM and generates about 45 tokens/s on the RTX 4060 Ti 16 GB.
- With `low`, it returned valid recipe JSON for all 5 cached reels, with 1 retry, in `temp/recipes/runs/20261121T232535Z-inkling2-q2kxl-loop-effort-low/`.
- On single-recipe reels it was the most detailed model reviewed.
- On the five-dish reel it returned only the first dish and still marked the recipe complete.
- There is no official reference output, so correctness is based on these tests and manual review.

## Q3_K_XL results

- It loads with a 16k context and uses about 15.6 GB of the card's 16 GB, so a larger context or another GPU process may not fit.
- It generates about 44 tokens/s and passed arithmetic, Ukrainian translation, Ukrainian reply and JSON smoke prompts with `low`.
- With `low`, it returned valid recipe JSON for all 5 cached reels, with 2 retries, in `temp/recipes/runs/20261121T235453Z-inkling2-q3kxl-loop-effort-low/`. It generated about 41 tokens/s on those longer prompts.
- It showed no clear quality gain over Q2_K_XL. It returned an empty recipe for the five-dish reel, and repeated seasonings in the `test` reel's 32 ingredients.
- Prefer Q2_K_XL: it has similar speed, fewer retries and about 3.7 GB less VRAM use.

## Patch script

```python
"""Write an inkling2_loop GGUF from an older-layout Inkling 2 GGUF. Never changes the source."""
import os
import re
import struct
import sys

SRC, DST = sys.argv[1:3]
SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
FMT = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
OLD, NEW = "inkling2", "inkling2_loop"
CHUNK = 64 * 1024 * 1024
F32 = 0
CTRL = {"attn": "q", "k": "k", "v": "v", "mlp": "ffn"}


def rd(f, fmt):
    return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]


def rd_str(f):
    return f.read(rd(f, "Q")).decode("utf-8")


def wr_str(text):
    raw = text.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def skip_value(f, kind):
    if kind == 8:
        f.seek(rd(f, "Q"), 1)
    elif kind == 9:
        item = rd(f, "I")
        count = rd(f, "Q")
        if item == 8:
            for _ in range(count):
                f.seek(rd(f, "Q"), 1)
        else:
            f.seek(SIZES[item] * count, 1)
    else:
        f.seek(SIZES[kind], 1)


def align(value, alignment):
    return value + (alignment - value % alignment) % alignment


def parse(path):
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise SystemExit("not a GGUF")
        version = rd(f, "I")
        n_tensors = rd(f, "Q")
        n_kv = rd(f, "Q")
        kvs = []
        for _ in range(n_kv):
            key = rd_str(f)
            kind = rd(f, "I")
            start = f.tell()
            skip_value(f, kind)
            end = f.tell()
            f.seek(start)
            kvs.append((key, kind, f.read(end - start)))
        tensors = []
        for _ in range(n_tensors):
            name = rd_str(f)
            dims = [rd(f, "Q") for _ in range(rd(f, "I"))]
            kind = rd(f, "I")
            tensors.append({"name": name, "dims": dims, "type": kind, "offset": rd(f, "Q")})
        header_end = f.tell()
    alignment = 32
    for key, kind, raw in kvs:
        if key == "general.alignment":
            alignment = struct.unpack("<I", raw)[0]
    data = align(header_end, alignment)
    file_size = os.path.getsize(path)
    for i, t in enumerate(tensors):
        following = tensors[i + 1]["offset"] if i + 1 < len(tensors) else file_size - data
        t["size"] = following - t["offset"]
        if t["size"] <= 0:
            raise SystemExit(f"tensor order is not sequential at {t['name']}")
    return version, kvs, tensors, data, alignment


def scalar(kvs, key):
    for k, kind, raw in kvs:
        if k == key:
            return struct.unpack("<" + FMT[kind], raw)[0]
    raise SystemExit(f"missing key {key}")


def array(raw):
    item, count = struct.unpack("<IQ", raw[:12])
    return item, struct.unpack(f"<{count}{FMT[item]}", raw[12:])


version, kvs, tensors, data_start, alignment = parse(SRC)
by_name = {t["name"]: t for t in tensors}
if scalar(kvs, f"{OLD}.block_count") != 48:
    raise SystemExit("expected block_count 48")
if dict((k, r) for k, _, r in kvs)["general.architecture"][8:].decode() != OLD:
    raise SystemExit("unexpected architecture")
start = scalar(kvs, f"{OLD}.loop.core_start")
end = scalar(kvs, f"{OLD}.loop.core_end")
passes = scalar(kvs, f"{OLD}.num_loops")
core = end - start
physical = len({int(m[1]) for t in tensors if (m := re.match(r"blk\.(\d+)\.", t["name"]))})
if (start, end, passes, physical) != (6, 18, 3, 24) or physical + (passes - 1) * core != 48:
    raise SystemExit("unexpected loop layout")


def to_physical(values):
    """Map the 48 effective-layer values to 24 stored layers, checking each pass agrees."""
    for p in range(passes):
        if values[start + p * core : end + p * core] != values[start:end]:
            raise SystemExit("per-layer values differ between loop passes")
    tail = start + passes * core
    if values[end + (passes - 1) * core : tail] != values[start + core * (passes - 1) + core : tail]:
        raise SystemExit("bad tail")
    return values[:end] + values[tail:]


new_kvs = []
pattern = None
for key, kind, raw in kvs:
    if key == "general.architecture":
        raw = wr_str(NEW)
    elif key == f"{OLD}.block_count":
        raw = struct.pack("<" + FMT[kind], physical)
    elif key in (f"{OLD}.loop.core_start", f"{OLD}.loop.core_end", f"{OLD}.num_loops"):
        raw = struct.pack("<I", struct.unpack("<" + FMT[kind], raw)[0])
        kind = 4
    elif kind == 9 and struct.unpack("<IQ", raw[:12])[1] == 48 and key.startswith(f"{OLD}."):
        item, values = array(raw)
        mapped = to_physical(values)
        if key.endswith("sliding_window_pattern"):
            pattern = mapped
        raw = struct.pack("<IQ", item, len(mapped)) + struct.pack(f"<{len(mapped)}{FMT[item]}", *mapped)
    if key.startswith(f"{OLD}."):
        suffix = key[len(OLD) + 1 :]
        suffix = {"loop.core_start": "loop.start", "loop.core_end": "loop.end", "num_loops": "loop.count"}.get(suffix, suffix)
        key = f"{NEW}.{suffix}"
    new_kvs.append((key, kind, raw))

if pattern is None or len(pattern) != physical:
    raise SystemExit("sliding window pattern was not mapped")
for i in range(physical):
    query = by_name.get(f"blk.{i}.attn_res_query.weight")
    # GGUF omits a trailing dimension of 1, so a one-row query has a single dimension.
    if query and (len(query["dims"]) == 1 or query["dims"][1] == 1) != bool(pattern[i]):
        raise SystemExit(f"window pattern disagrees with attn_res_query shape at layer {i}")

q = by_name["loop_res_query.weight"]
kv = by_name["loop_kv_res_query.weight"]
n_embd = q["dims"][0]
if q["dims"] != [n_embd, 2 * core] or kv["dims"] != q["dims"] or q["type"] != F32 or kv["type"] != F32:
    raise SystemExit("unexpected query tensors")
row = n_embd * 4
with open(SRC, "rb") as f:
    f.seek(data_start + q["offset"])
    q_data = f.read(row * 2 * core)
    f.seek(data_start + kv["offset"])
    kv_data = f.read(row * 2 * core)

kept = []
offset = 0
renamed = 0
for t in tensors:
    if t["name"] in (q["name"], kv["name"]):
        continue
    name = t["name"]
    m = re.fullmatch(r"blk\.(\d+)\.loop_(attn|k|v|mlp)_(down|gain|forget)\.weight", name)
    if m:
        name = f"blk.{m[1]}.loop_{CTRL[m[2]]}_ctrl_{m[3]}.weight"
        renamed += 1
    size = align(t["size"], alignment)
    kept.append({**t, "new_name": name, "new_offset": offset, "new_size": size})
    offset += size
if renamed != 12 * core:
    raise SystemExit(f"renamed {renamed} controller tensors")

added = []
for i in range(core):
    # Same row order as the llama.cpp converter: q[2i], kv[2i], kv[2i+1], q[2i+1]
    blob = (
        q_data[2 * i * row : (2 * i + 1) * row]
        + kv_data[2 * i * row : (2 * i + 1) * row]
        + kv_data[(2 * i + 1) * row : (2 * i + 2) * row]
        + q_data[(2 * i + 1) * row : (2 * i + 2) * row]
    )
    size = align(len(blob), alignment)
    added.append({"name": f"blk.{start + i}.loop_msg_query.weight", "dims": [n_embd, 4], "offset": offset, "blob": blob, "size": size})
    offset += size

header = bytearray(b"GGUF" + struct.pack("<IQQ", version, len(kept) + len(added), len(new_kvs)))
for key, kind, raw in new_kvs:
    header += wr_str(key) + struct.pack("<I", kind) + raw
for t in kept:
    header += wr_str(t["new_name"]) + struct.pack("<I", len(t["dims"]))
    header += struct.pack(f"<{len(t['dims'])}Q", *t["dims"]) + struct.pack("<IQ", t["type"], t["new_offset"])
for t in added:
    header += wr_str(t["name"]) + struct.pack("<I", 2) + struct.pack("<2Q", *t["dims"])
    header += struct.pack("<IQ", F32, t["offset"])
header += b"\0" * (align(len(header), alignment) - len(header))
new_data_start = len(header)

if os.path.exists(DST):
    raise SystemExit("output already exists")
os.makedirs(os.path.dirname(DST), exist_ok=True)
part = DST + ".part"
with open(SRC, "rb") as src, open(part, "wb") as out:
    out.write(header)
    for t in kept:
        src.seek(data_start + t["offset"])
        left = t["size"]
        while left:
            chunk = src.read(min(CHUNK, left))
            if not chunk:
                raise SystemExit("short read")
            out.write(chunk)
            left -= len(chunk)
        out.write(b"\0" * (t["new_size"] - t["size"]))
    for t in added:
        out.write(t["blob"] + b"\0" * (t["size"] - len(t["blob"])))
    out.flush()
    os.fsync(out.fileno())

# Verify from disk before publishing the file.
_, check_kvs, check_tensors, check_start, _ = parse(part)
if len(check_tensors) != len(kept) + len(added) or check_start != new_data_start:
    raise SystemExit("verification failed: header")
if scalar(check_kvs, f"{NEW}.block_count") != 24 or scalar(check_kvs, f"{NEW}.loop.count") != 3:
    raise SystemExit("verification failed: metadata")
compared = 0
with open(SRC, "rb") as a, open(part, "rb") as b:
    for t in kept:
        a.seek(data_start + t["offset"])
        b.seek(new_data_start + t["new_offset"])
        left = t["size"]
        while left:
            n = min(CHUNK, left)
            if a.read(n) != b.read(n):
                raise SystemExit(f"verification failed: {t['name']}")
            left -= n
            compared += n
    for t in added:
        b.seek(new_data_start + t["offset"])
        if b.read(len(t["blob"])) != t["blob"]:
            raise SystemExit(f"verification failed: {t['name']}")
os.replace(part, DST)
print(f"written {DST}")
print(f"tensors {len(tensors)} -> {len(check_tensors)}; renamed {renamed}; added {len(added)}")
print(f"weights compared byte-for-byte: {compared / 1024**3:.2f} GiB")
print(f"global layers: {[i for i, v in enumerate(pattern) if not v]}")
print(f"size: {os.path.getsize(DST) / 1024**3:.2f} GiB")
```
