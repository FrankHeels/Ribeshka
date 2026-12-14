"""Prepare immutable card crops and uncropped gallery previews outside requests."""

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

from .validators import ALLOWED_IMAGE_FORMATS, MAX_IMAGE_BYTES, MAX_IMAGE_DIMENSION, MAX_IMAGE_PIXELS


MOBILE_CARD_WIDTH = 768
CARD_WIDTHS = (320, 480, 640, MOBILE_CARD_WIDTH, 800, 960)
GALLERY_WIDTHS = (240, 480, 768, 1200)
VARIANT_DIRECTORY = "catalog/card-images"
INDEX_DIRECTORY = "catalog/card-image-index"
VARIANT_NAME = re.compile(r"catalog/card-images/[0-9a-f]{64}\.webp\Z")
INDEX_VERSION = 2


def _fingerprint(path):
    stat = path.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _index_path(image):
    digest = hashlib.sha256(image.name.encode("utf-8")).hexdigest()
    return Path(image.storage.path(f"{INDEX_DIRECTORY}/{digest}.json"))


def _read_index(image, fingerprint):
    try:
        index = json.loads(_index_path(image).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(index, dict) or index.get("version") != INDEX_VERSION:
        return {}
    return index if index.get("source") == fingerprint else {}


def _variants(image, variants, widths, *, skip_missing=False):
    if not isinstance(variants, list) or not 1 <= len(variants) <= len(widths) + 1:
        return []
    ready = []
    previous_width = 0
    for variant in variants:
        if not isinstance(variant, dict):
            return []
        width, name = variant.get("width"), variant.get("name")
        if type(width) is not int or not previous_width < width <= widths[-1]:
            return []
        if not isinstance(name, str) or not VARIANT_NAME.fullmatch(name):
            return []
        path = Path(image.storage.path(name))
        if path.is_file() and path.stat().st_size:
            ready.append(variant)
        elif not skip_missing:
            return []
        previous_width = width
    return ready


def _card_attributes(image, variants):
    urls = [(image.storage.url(item["name"]), item["width"]) for item in variants]
    default_url = next((url for url, width in urls if width >= 480), urls[-1][0])
    return {"src": default_url, "srcset": ", ".join(f"{url} {width}w" for url, width in urls)}


def card_image_attributes(image):
    """Use prepared files, falling back when source or preparation has changed."""
    if not image:
        return {}
    try:
        index = _read_index(image, _fingerprint(Path(image.path)))
        variants = _variants(image, index.get("variants"), CARD_WIDTHS)
        return _card_attributes(image, variants) if variants else {}
    except (OSError, ValueError, TypeError, NotImplementedError):
        return {}


def _gallery_attributes(image, gallery):
    # The optional gallery entry keeps existing v2 indexes usable during rollout.
    if not isinstance(gallery, dict):
        return {}
    width, height = gallery.get("width"), gallery.get("height")
    if not all(type(n) is int and 0 < n <= MAX_IMAGE_DIMENSION for n in (width, height)):
        return {}
    attrs = {"width": width, "height": height}
    if gallery.get("variants") == []:
        return attrs
    variants = _variants(image, gallery.get("variants"), GALLERY_WIDTHS)
    if not variants or variants[-1]["width"] >= width:
        return {}
    candidates = [f'{image.storage.url(item["name"])} {item["width"]}w' for item in variants]
    candidates.append(f"{image.url} {width}w")
    attrs["srcset"] = ", ".join(candidates)
    return attrs


def gallery_image_attributes(image):
    if not image:
        return {}
    try:
        index = _read_index(image, _fingerprint(Path(image.path)))
        return _gallery_attributes(image, index.get("gallery"))
    except (OSError, ValueError, TypeError, NotImplementedError):
        return {}


def _write_atomic(path, data, *, immutable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".prepare-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            if immutable:
                try:
                    # Publishing a new hash must never replace existing bytes.
                    os.link(temporary, path)
                except FileExistsError:
                    if path.read_bytes() != data:
                        raise OSError("Existing card image does not match its content hash")
            else:
                os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _store_preview(image, preview, icc_profile, *, quality, size_limit=None):
    output = BytesIO()
    preview.save(output, format="WEBP", quality=quality, method=6, icc_profile=icc_profile)
    data = output.getvalue()
    if size_limit is not None and len(data) >= size_limit:
        return None
    name = f"{VARIANT_DIRECTORY}/{hashlib.sha256(data).hexdigest()}.webp"
    _write_atomic(Path(image.storage.path(name)), data, immutable=True)
    return {"name": name, "width": preview.width}


def _prepare_gallery(image, rendered, icc_profile, source_size):
    variants = []
    for width in GALLERY_WIDTHS:
        if width >= rendered.width:
            break
        height = max(1, round(width * rendered.height / rendered.width))
        preview = rendered.resize((width, height), Image.Resampling.LANCZOS)
        variant = _store_preview(image, preview, icc_profile, quality=82, size_limit=source_size)
        if variant:
            variants.append(variant)
    return {"width": rendered.width, "height": rendered.height, "variants": variants}


def _card_widths(width, height):
    maximum = min(CARD_WIDTHS[-1], width, height * 4 // 3)
    maximum -= maximum % 4
    if not maximum:
        return []
    return [size for size in CARD_WIDTHS if size < maximum] + [maximum]


def prepare_card_image(image):
    """Prepare stored files once, retaining original and previous preview bytes."""
    if not image:
        return False
    try:
        source_path = Path(image.path)
        fingerprint = _fingerprint(source_path)
        if fingerprint["size"] > MAX_IMAGE_BYTES:
            return False
        index = _read_index(image, fingerprint)
        variants = _variants(image, index.get("variants"), CARD_WIDTHS, skip_missing=True)
        existing = {item["width"]: item for item in variants}
        gallery = index.get("gallery")
        gallery_ready = _gallery_attributes(image, gallery)
        if existing and gallery_ready and list(existing) == _card_widths(gallery["width"], gallery["height"]):
            return True

        with Image.open(source_path) as source:
            width, height = source.size
            if (source.format not in ALLOWED_IMAGE_FORMATS
                    or getattr(source, "is_animated", False)
                    or max(width, height) > MAX_IMAGE_DIMENSION
                    or width * height > MAX_IMAGE_PIXELS):
                return False
            oriented = ImageOps.exif_transpose(source)
            icc_profile = oriented.info.get("icc_profile", b"")
            if icc_profile and oriented.mode not in {"RGB", "RGBA"}:
                return False
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            rendered = oriented.convert(mode)
            widths = _card_widths(*rendered.size)
            if not widths:
                return False
            for width in widths:
                if width not in existing:
                    preview = ImageOps.fit(rendered, (width, width * 3 // 4), method=Image.Resampling.LANCZOS)
                    # A limiting crop of exactly 768px already existed in v2.
                    quality = 80 if width == MOBILE_CARD_WIDTH and width < widths[-1] else 86
                    existing[width] = _store_preview(image, preview, icc_profile, quality=quality)
            variants = [existing[width] for width in widths]
            if not gallery_ready:
                gallery = _prepare_gallery(image, rendered, icc_profile, fingerprint["size"])

        if _fingerprint(source_path) != fingerprint:
            return False
        index = {"version": INDEX_VERSION, "source": fingerprint, "variants": variants, "gallery": gallery}
        _write_atomic(_index_path(image), json.dumps(index, sort_keys=True).encode("utf-8"))
        return True
    except (OSError, ValueError, TypeError, NotImplementedError, Image.DecompressionBombError):
        return False
