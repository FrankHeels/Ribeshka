from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from integrations.moysklad.size_variants import consolidated_product_id
from orders.cart import MIN_RETAIL_WEIGHT

from .models import Product
from .product_slugs import UUID_PATTERN, previous_url_hash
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
    title = category_obj.seo_title or f"{category_obj.name} — Калининградская рыбёшка"
    description = category_obj.seo_description or category_obj.description or f"«{category_obj.name}» в Калининграде."
    canonical_path = reverse("catalog:category", args=(category_obj.slug,))
    if page_obj.number > 1:
        canonical_path += f"?page={page_obj.number}"
        title = category_obj.seo_title or category_obj.name
        suffix = f" — страница {page_obj.number}"
        if len(title + suffix) > 60:
            title = title.partition(" — ")[0]
        title += suffix
        # Reuse the page's queryset cache when rendering cards, without querying a separate slice.
        examples = ", ".join([product.name for product in products][:2])
        description = (
            f"«{category_obj.name}», страница {page_obj.number} из {page_obj.paginator.num_pages}. "
            f"{examples}. Ориентировочные цены за кг и заказ в Калининграде."
        )
    elif not category_obj.seo_description and len(description) < 80:
        description = (
            f"{description.rstrip('.')}."
            " Выберите товары и укажите нужный вес. Менеджер подтвердит наличие и итоговую стоимость."
        )

    return render(
        request,
        "catalog/category.html",
        {
            "page_title": category_obj.name,
            "seo_title": title,
            "meta_description": description[:320],
            "canonical_url": request.build_absolute_uri(canonical_path),
            "category": category_obj,
            "child_categories": child_categories,
            "products": products,
            "page_obj": page_obj,
            "page_numbers": page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2, on_ends=1),
            "breadcrumbs": category_breadcrumbs(category_obj),
        },
    )


def _previous_product(slug):
    if not UUID_PATTERN.search(slug):
        raise Http404
    # Until the one-time transition runs, hidden sizes still have their original slug.
    try:
        original = Product.objects.only("slug", "is_published", "integration_block_reason").get(
            Q(previous_url_hash=previous_url_hash(slug)) | Q(slug=slug)
        )
    except (Product.DoesNotExist, Product.MultipleObjectsReturned):
        raise Http404 from None
    if original.is_published and not original.integration_block_reason:
        if original.slug == slug:
            raise Http404
        return original
    return get_object_or_404(Product.objects.published().only("slug"), pk=consolidated_product_id(original.pk))


def product(request, slug):
    try:
        product_obj = _published_products().get(slug=slug)
    except Product.DoesNotExist:
        if request.method not in ("GET", "HEAD"):
            raise Http404 from None
        return redirect(_previous_product(slug), permanent=True)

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
            "canonical_url": request.build_absolute_uri(product_obj.get_absolute_url()),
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
