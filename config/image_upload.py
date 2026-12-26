"""Shared helpers to keep image uploads validated and small on shared hosting."""

from __future__ import annotations

from io import BytesIO

from django.core.files.uploadedfile import InMemoryUploadedFile
from rest_framework.exceptions import ValidationError as DRFValidationError

MAX_IMAGE_PIXELS = 40_000_000
_FORMAT_EXT = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp", "BMP": "bmp"}


def safe_image_filename(uploaded, *, default_stem="image", force_ext=None) -> str:
    import re

    raw = (getattr(uploaded, "name", "") or default_stem).replace("\\", "/").split("/")[-1]
    stem, dot, ext = raw.rpartition(".")
    if not dot:
        stem, ext = raw, "jpg"
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-_") or default_stem
    ext = (force_ext or ext or "jpg").lower().lstrip(".")
    if ext not in {"jpg", "jpeg", "png", "webp", "gif", "bmp"}:
        ext = "jpg"
    if ext == "jpeg":
        ext = "jpg"
    return f"{stem[:60]}.{ext}"


def prepare_image_upload(
    uploaded,
    *,
    field_name: str = "image",
    default_stem: str = "image",
    max_edge: int = 1600,
    reencode_over_bytes: int = 700_000,
    jpeg_quality: int = 82,
) -> InMemoryUploadedFile:
    """
    Copy upload into memory and optionally downscale large images.
    Avoids closed TemporaryUploadedFile issues after PIL on Passenger.
    """
    try:
        uploaded.seek(0)
    except Exception:
        pass
    data = uploaded.read()
    try:
        uploaded.seek(0)
    except Exception:
        pass

    if not data:
        raise DRFValidationError("ملف الصورة فارغ أو لم يصل إلى الخادم.")

    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError:
        Image = None

    content_type = getattr(uploaded, "content_type", "") or "application/octet-stream"
    name = safe_image_filename(uploaded, default_stem=default_stem)

    if Image is not None:
        try:
            with Image.open(BytesIO(data)) as probe:
                probe.verify()
            with Image.open(BytesIO(data)) as im:
                width, height = im.size
                detected_format = (im.format or "").upper()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise DRFValidationError("تعذر قراءة الصورة. استخدم ملف JPG أو PNG صالح.") from exc

        actual_ext = _FORMAT_EXT.get(detected_format)
        if not actual_ext:
            raise DRFValidationError("نوع الصورة غير مدعوم. استخدم JPG أو PNG.")
        if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
            raise DRFValidationError("أبعاد الصورة كبيرة جداً.")

        needs_reencode = len(data) > reencode_over_bytes or max(width, height) > max_edge
        if needs_reencode:
            try:
                with Image.open(BytesIO(data)) as im:
                    im = im.convert("RGB")
                    w, h = im.size
                    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
                    if max(w, h) > max_edge:
                        scale = max_edge / float(max(w, h))
                        im = im.resize(
                            (max(1, int(w * scale)), max(1, int(h * scale))),
                            resample,
                        )
                    out = BytesIO()
                    im.save(out, format="JPEG", quality=jpeg_quality, optimize=True)
                    data = out.getvalue()
                name = safe_image_filename(uploaded, default_stem=default_stem, force_ext="jpg")
                content_type = "image/jpeg"
            except DRFValidationError:
                raise
            except Exception as exc:
                raise DRFValidationError("تعذر معالجة الصورة. استخدم ملف JPG أو PNG صالح.") from exc
        else:
            # Keep bytes as-is, but name/type follow the actual decoded format.
            name = safe_image_filename(uploaded, default_stem=default_stem, force_ext=actual_ext)
            content_type = f"image/{'jpeg' if actual_ext == 'jpg' else actual_ext}"

    buf = BytesIO(data)
    return InMemoryUploadedFile(
        buf,
        field_name=field_name,
        name=name,
        content_type=content_type,
        size=len(data),
        charset=None,
    )
