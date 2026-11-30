"""Public grouping of the existing flat category records."""

from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from .models import Category, Product


SMOKED_CATEGORY_SLUG = "kopchenaya-ryba"
SMOKED_CHILD_SLUGS = ("kholodnoe-kopchenie", "goryachee-kopchenie")


def public_categories(*, top_level=False):
    direct_products = Product.objects.published().filter(category_id=OuterRef("pk"))
    smoked_child_products = Product.objects.published().filter(category__slug__in=SMOKED_CHILD_SLUGS)
    categories = Category.objects.alias(
        _has_public_products=Exists(direct_products),
        _has_public_smoked_children=Exists(smoked_child_products),
    ).filter(
        Q(_has_public_products=True)
        | Q(slug=SMOKED_CATEGORY_SLUG, _has_public_smoked_children=True)
    )
    if top_level:
        categories = categories.alias(
            _smoked_parent_exists=Exists(Category.objects.filter(slug=SMOKED_CATEGORY_SLUG)),
        ).exclude(slug__in=SMOKED_CHILD_SLUGS, _smoked_parent_exists=True)
    return categories.order_by("display_order", "name", "pk")


def public_smoking_categories():
    return public_categories().filter(slug__in=SMOKED_CHILD_SLUGS)


def category_breadcrumbs(category, *, link_current=False):
    breadcrumbs = []
    if category.slug in SMOKED_CHILD_SLUGS:
        parent = Category.objects.filter(slug=SMOKED_CATEGORY_SLUG).first()
        if parent:
            breadcrumbs.append({"label": parent.name, "url": reverse("catalog:category", args=(parent.slug,))})
    current = {"label": category.name}
    if link_current:
        current["url"] = reverse("catalog:category", args=(category.slug,))
    breadcrumbs.append(current)
    return breadcrumbs


def product_breadcrumbs(product):
    return [
        *category_breadcrumbs(product.category, link_current=True),
        {"label": product.name},
    ]
