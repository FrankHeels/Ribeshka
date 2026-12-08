"""Prepare immutable card previews outside the public request path."""

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

from .validators import ALLOWED_IMAGE_FORMATS, MAX_IMAGE_BYTES, MAX_IMAGE_DIMENSION, MAX_IMAGE_PIXELS


CARD_WIDTHS = (320, 480, 640, 800, 960)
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


def _read_variants(image, fingerprint):
    index = json.loads(_index_path(image).read_text(encoding="utf-8"))
    if not isinstance(index, dict) or index.get("version") != INDEX_VERSION:
        return []
    if index.get("source") != fingerprint:
        return []
    variants = index.get("variants")
    if not isinstance(variants, list) or not 1 <= len(variants) <= len(CARD_WIDTHS) + 1:
        return []
    previous_width = 0
    for variant in variants:
        if not isinstance(variant, dict):
            return []
        width, name = variant.get("width"), variant.get("name")
        if type(width) is not int or not previous_width < width <= CARD_WIDTHS[-1]:
            return []
        if not isinstance(name, str) or not VARIANT_NAME.fullmatch(name):
            return []
        path = Path(image.storage.path(name))
        if not path.is_file() or path.stat().st_size == 0:
            return []
        previous_width = width
    return variants


def _card_attributes(image, variants):
    urls = [(image.storage.url(item["name"]), item["width"]) for item in variants]
    default_url = next((url for url, width in urls if width >= 480), urls[-1][0])
    return {"src": default_url, "srcset": ", ".join(f"{url} {width}w" for url, width in urls)}


def card_image_attributes(image):
    """Use prepared files, falling back when source or preparation has changed."""
    if not image:
        return {}
    try:
        variants = _read_variants(image, _fingerprint(Path(image.path)))
        return _card_attributes(image, variants) if variants else {}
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


def prepare_card_image(image):
    """Prepare stored files once, retaining original and previous preview bytes."""
    if not image:
        return False
    try:
        source_path = Path(image.path)
        fingerprint = _fingerprint(source_path)
        if fingerprint["size"] > MAX_IMAGE_BYTES:
            return False
        try:
            if _read_variants(image, fingerprint):
                return True
        except (OSError, ValueError, TypeError):
            pass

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
            maximum_width = min(CARD_WIDTHS[-1], rendered.width, rendered.height * 4 // 3)
            maximum_width -= maximum_width % 4
            if maximum_width < 4:
                return False
            widths = sorted({width for width in CARD_WIDTHS if width <= maximum_width} | {maximum_width})
            variants = []
            for width in widths:
                preview = ImageOps.fit(rendered, (width, width * 3 // 4), method=Image.Resampling.LANCZOS)
                output = BytesIO()
                preview.save(output, format="WEBP", quality=86, method=6,
                             icc_profile=icc_profile)
                data = output.getvalue()
                digest = hashlib.sha256(data).hexdigest()
                name = f"{VARIANT_DIRECTORY}/{digest}.webp"
                _write_atomic(Path(image.storage.path(name)), data, immutable=True)
                variants.append({"name": name, "width": width})

        if _fingerprint(source_path) != fingerprint:
            return False
        index = {"version": INDEX_VERSION, "source": fingerprint, "variants": variants}
        _write_atomic(_index_path(image), json.dumps(index, sort_keys=True).encode("utf-8"))
        return True
    except (OSError, ValueError, TypeError, NotImplementedError, Image.DecompressionBombError):
        return False
