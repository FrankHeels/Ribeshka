"""Small public catalog: rank names without loading every description or photo."""

import re

from .models import Product


# Preparation and cut are weaker signals than the fish itself.
_GENERIC = {"копч", "холо", "горя", "вяле", "рыбы", "рыба", "рыбн", "рыб", "речн", "морс", "без", "икра", "голо"}
_CUTS = {"филе", "брюш", "стей", "балы", "юкол", "пров", "тушк", "руле", "хвос"}


def _terms(name):
    # Match common inflections such as форель/форели and скумбрия/скумбрии.
    words = re.findall(r"[а-яa-z]{3,}", name.lower().replace("ё", "е"))
    return {"угор" if word == "угря" else word[:4] for word in words} - _GENERIC


def related_products(product):
    products = list(
        Product.objects.published()
        .order_by("category__display_order", "category_id", "name", "pk")
        .only("name", "slug", "category_id")
    )
    index = next((i for i, item in enumerate(products) if item.pk == product.pk), None)
    if index is None or len(products) < 2:
        return []

    candidates = products[index + 1:] + products[:index]
    terms = _terms(product.name)

    def relevance(item):
        shared = terms & _terms(item.name)
        return len(shared - _CUTS), len(shared), item.category_id == product.category_id

    # Reserve one link for the next public item, wrapping the last to the first.
    # This keeps even single-product categories reachable from other cards.
    related = sorted(candidates, key=relevance, reverse=True)[:3]
    if candidates[0] not in related:
        related[-1] = candidates[0]
    return related
