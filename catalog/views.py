from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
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

# Only the permanent size consolidations in docs/moysklad/MoySklad-catalog-review.md.
# Never infer a replacement from similar names or redirect unrelated hidden records.
CONSOLIDATED_SIZES = {
    # Копчёный угорь
    "08-c3727dd856b711f10a801948001e10bd": "1-db98e0de56b711f10a8004f5001cebf8",
    "1-32e322b0a1f111f10a800cd10022173b": "1-db98e0de56b711f10a8004f5001cebf8",
    "12-f35b460d56b711f10a8008cf001c7e38": "1-db98e0de56b711f10a8004f5001cebf8",
    # Вяленая корюшка и морской окунь горячего копчения
    "25-724eddc6966311f10a800cb0001e5570": "17-250755b5966511f10a800cb0001e92e0",
    "product-0ffa90bab35411f10a801163001418e4": "product-72208bdbadf311f10a800d36001bb1a6",
}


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


def product(request, slug):
    replacement = CONSOLIDATED_SIZES.get(slug)
    if replacement and request.method in ("GET", "HEAD"):
        published = Product.objects.published()
        if not published.filter(slug=slug).exists():
            get_object_or_404(published.only("slug"), slug=replacement)
            return redirect("catalog:product", slug=replacement, permanent=True)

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
