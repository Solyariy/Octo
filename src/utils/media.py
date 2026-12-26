"""Image/video file helpers for stored media: open (HEIC included), probe, thumbnail, mime type.

Importing this module registers the pillow-heif opener, so `PIL.Image.open` reads iPhone HEIC/HEIF
everywhere in the process.
"""

import io
import mimetypes
from pathlib import Path
from typing import NamedTuple

import av
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from src.utils.video import frame_rotation, upright_image, video_duration

register_heif_opener()
for _mime, _suffix in (("image/heic", ".heic"), ("image/heif", ".heif")):
    mimetypes.add_type(_mime, _suffix)

DEFAULT_MIME = "application/octet-stream"
THUMB_MAX_SIDE = 480
THUMB_JPEG_QUALITY = 80


class MediaProbe(NamedTuple):
    width: int | None
    height: int | None
    duration_s: float | None


def open_image(path: Path | str) -> Image.Image:
    """`Image.open` with HEIC support; use it as a context manager like `Image.open`."""
    return Image.open(path)


def guess_mime(path: Path | str) -> str:
    """Mime type from the file suffix; `application/octet-stream` when unknown."""
    mime, _ = mimetypes.guess_type(str(path))
    return mime or DEFAULT_MIME


def with_real_image_suffix(path: Path) -> Path:
    """Rename an image after its actual format, whatever its name says (Instagram serves JPEGs
    under `.png` urls); returns the new path, or `path` when the format is unknown."""
    try:
        with open_image(path) as image:
            mime = image.get_format_mimetype()
    except OSError:
        return path
    suffix = mimetypes.guess_extension(mime) if mime else None
    if suffix is None or guess_mime(path) == mime:
        return path
    return path.rename(path.with_suffix(suffix))


def probe_image(path: Path | str) -> MediaProbe:
    """Display size, EXIF orientation applied."""
    with open_image(path) as image:
        width, height = ImageOps.exif_transpose(image).size
    return MediaProbe(
        width,
        height,
        None,
    )


def probe_video(path: Path | str) -> MediaProbe:
    """Display size of the first video stream (rotation applied) and its duration in seconds."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        width, height = stream.codec_context.width, stream.codec_context.height
        # Phones store portrait clips as landscape frames plus a display rotation.
        frame = next(container.decode(stream), None)
        if frame is not None and frame_rotation(frame) % 180 == 90:
            width, height = height, width
    return MediaProbe(
        width or None,
        height or None,
        video_duration(path),
    )


def image_thumbnail(path: Path | str, max_side: int = THUMB_MAX_SIDE) -> bytes:
    """JPEG bytes, EXIF orientation applied, longest side at most `max_side`."""
    with open_image(path) as image:
        thumb = ImageOps.exif_transpose(image)
        thumb.load()
    return _jpeg(thumb, max_side)


def video_thumbnail(path: Path | str, max_side: int = THUMB_MAX_SIDE) -> bytes:
    """JPEG bytes of a frame near 1 s (mid-clip for shorter videos), longest side `max_side`."""
    return _jpeg(_video_frame(path, at_s=min(1.0, video_duration(path) / 2)), max_side)


def _jpeg(image: Image.Image, max_side: int) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side))
    buffer = io.BytesIO()
    image.save(
        buffer,
        format="JPEG",
        quality=THUMB_JPEG_QUALITY,
    )
    return buffer.getvalue()


def _video_frame(path: Path | str, at_s: float) -> Image.Image:
    """First decodable frame at or after `at_s` (seeks to the keyframe before it)."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        if stream.time_base:
            container.seek(int(at_s / stream.time_base), stream=stream)
        fallback: Image.Image | None = None
        for frame in container.decode(stream):
            image = upright_image(frame)
            if frame.time is None or frame.time >= at_s:
                return image
            fallback = image
    if fallback is None:
        raise RuntimeError(f"No decodable frames in {path}")
    return fallback
