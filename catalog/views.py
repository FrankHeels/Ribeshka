from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from orders.cart import MIN_RETAIL_WEIGHT

from .models import Product
from .public_categories import (
    SMOKED_CATEGORY_SLUG,
    SMOKED_CHILD_SLUGS,
    category_breadcrumbs,
    product_breadcrumbs,
    public_categories,
    public_smoking_categories,
)
from .related import related_products


PRODUCTS_PER_PAGE = 12


def _published_products():
    return Product.objects.published().select_related("category").prefetch_related("images")


def _page_products(request, queryset):
    page_obj = Paginator(queryset, PRODUCTS_PER_PAGE).get_page(request.GET.get("page"))
    return page_obj, page_obj.object_list


def category(request, slug):
    category_obj = get_object_or_404(public_categories(), slug=slug)
    category_slugs = (category_obj.slug,)
    child_categories = []
    if category_obj.slug == SMOKED_CATEGORY_SLUG:
        category_slugs += SMOKED_CHILD_SLUGS
        child_categories = public_smoking_categories()
    queryset = _published_products().filter(category__slug__in=category_slugs)
    queryset = queryset.order_by("display_order", "name", "pk")
    page_obj, products = _page_products(request, queryset)
    description = category_obj.description or f"«{category_obj.name}» в Калининграде."
    if len(description) < 80:
        description = (
            f"{description.rstrip('.')}."
            " Выберите товары и укажите нужный вес. Менеджер подтвердит наличие и итоговую стоимость."
        )
    canonical_path = reverse("catalog:category", args=(category_obj.slug,))
    if page_obj.number > 1:
        canonical_path += f"?page={page_obj.number}"

    return render(
        request,
        "catalog/category.html",
        {
            "page_title": category_obj.name,
            "seo_title": category_obj.seo_title or f"{category_obj.name} — Калининградская рыбёшка",
            "meta_description": (category_obj.seo_description or description)[:320],
            "canonical_url": request.build_absolute_uri(canonical_path),
            "category": category_obj,
            "child_categories": child_categories,
            "products": products,
            "page_obj": page_obj,
            "page_numbers": page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2, on_ends=1),
            "breadcrumbs": category_breadcrumbs(category_obj),
        },
    )


def product(request, slug):
    product_obj = get_object_or_404(_published_products(), slug=slug)
    meta_description = product_obj.seo_description
    if not meta_description:
        meta_description = (product_obj.short_description or product_obj.description or product_obj.name).strip()
        if len(meta_description) < 80:
            meta_description = (
                f"{meta_description.rstrip('.')}."
                " Укажите желаемый вес в заявке. Менеджер подтвердит наличие, вес и итоговую цену."
            )

    return render(
        request,
        "catalog/product.html",
        {
            "page_title": product_obj.name,
            "seo_title": product_obj.seo_title or f"{product_obj.name} — Калининградская рыбёшка",
            "meta_description": meta_description[:320],
            "product": product_obj,
            "related_products": related_products(product_obj),
            "forms_enabled": True,
            "field_errors": {},
            "initial_weight": MIN_RETAIL_WEIGHT,
            "breadcrumbs": product_breadcrumbs(product_obj),
        },
    )
