from __future__ import annotations

import base64
import binascii
import io
import re

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import GatewaySettings

_DATA_URL = re.compile(r"^data:image/([a-z0-9.+-]+);base64,(.*)$", re.IGNORECASE | re.DOTALL)


class PhotoError(ValueError):
    """A photo in the batch is missing, malformed, too large or undecodable."""


def _decode_data_url(value: object, max_bytes: int) -> bytes:
    if not isinstance(value, str) or not value.startswith("data:image/"):
        raise PhotoError("每张照片必须是 data:image/*;base64 数据 URL")
    match = _DATA_URL.match(value)
    if match is None:
        raise PhotoError("照片 data URL 缺少 ;base64 标记")
    payload = match.group(2)
    if not payload or len(payload) > (max_bytes * 4 // 3) + 16:
        raise PhotoError("单张照片超过大小限制")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PhotoError("照片 base64 内容非法") from exc
    if not raw:
        raise PhotoError("照片内容为空")
    if len(raw) > max_bytes:
        raise PhotoError("单张照片超过大小限制")
    return raw


def _to_rgb(image: Image.Image) -> Image.Image:
    has_alpha = image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )
    if has_alpha:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def normalize_photo(value: object, settings: GatewaySettings) -> tuple[bytes, int]:
    """Validate, strip metadata, bound the long edge and re-encode as JPEG.

    Returns ``(normalized_jpeg_bytes, original_decoded_bytes)``.
    """

    raw = _decode_data_url(value, settings.max_photo_bytes)
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            width, height = probe.size
            if width <= 0 or height <= 0 or width * height > settings.max_image_pixels:
                raise PhotoError("照片像素尺寸超出限制")
            probe.load()
            oriented = ImageOps.exif_transpose(probe)
            rgb = _to_rgb(oriented)
            rgb.thumbnail(
                (settings.normalized_max_edge, settings.normalized_max_edge),
                Image.Resampling.LANCZOS,
            )
            output = io.BytesIO()
            rgb.save(
                output,
                format="JPEG",
                quality=settings.normalized_jpeg_quality,
                optimize=True,
                progressive=True,
            )
            normalized = output.getvalue()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise PhotoError("照片不是可解码的图片") from exc
    if not normalized:
        raise PhotoError("照片转码失败")
    return normalized, len(raw)


def normalize_photos(values: list[object], settings: GatewaySettings) -> list[bytes]:
    if not settings.min_photos <= len(values) <= settings.max_photos:
        raise PhotoError(f"photos 必须包含 {settings.min_photos}–{settings.max_photos} 张照片")
    total_raw = 0
    normalized: list[bytes] = []
    for value in values:
        jpeg, raw_size = normalize_photo(value, settings)
        total_raw += raw_size
        if total_raw > settings.max_total_photo_bytes:
            raise PhotoError("照片总大小超过限制")
        normalized.append(jpeg)
    return normalized
