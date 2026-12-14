"""Transliterate a product name for its first public URL."""

import re
from hashlib import sha256

from django.core.exceptions import ValidationError
from django.utils.text import slugify


UUID_PATTERN = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32}", re.IGNORECASE)

_TRANSLITERATION = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})


def candidate_slug(name):
    text = UUID_PATTERN.sub(" ", name or "").lower().translate(_TRANSLITERATION).replace("_", "-")
    # Normalization can itself join hex fragments into an identifier.
    slug = slugify(UUID_PATTERN.sub(" ", slugify(text)))[:80].rstrip("-")
    if not slug:
        raise ValidationError({"name": "Укажите название товара, из которого можно составить адрес."})
    return slug


def previous_url_hash(slug):
    """Match only the exact old address without retaining a second slug."""
    return sha256(slug.encode()).hexdigest()
