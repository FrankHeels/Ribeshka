"""Public search and sharing metadata derived from the rendered page."""

import json

from django import template
from django.templatetags.static import static
from django.urls import reverse


register = template.Library()
BRAND = "Калининградская рыбёшка"


def _organization(context, home, *, include_contacts=False):
    organization = {
        "@type": "Organization",
        "@id": home + "#organization",
        "name": BRAND,
        "url": home,
        "logo": context["request"].build_absolute_uri(static("img/brand-logo.png")),
    }
    settings = context.get("site_settings")
    if include_contacts and settings:
        for key, value in (
            ("telephone", settings.phone_primary),
            ("email", settings.email),
            ("address", settings.address),
        ):
            if value.strip():
                organization[key] = value.strip()
        location = context.get("contact_location")
        if location and organization.get("address") == location["address"]:
            longitude, latitude = location["coordinates"]
            organization["location"] = {
                "@type": "Place",
                "address": location["address"],
                "geo": {"@type": "GeoCoordinates", "latitude": latitude, "longitude": longitude},
                "hasMap": location["map_url"],
            }
    return organization


def _homepage_entities(context, home, description):
    organization = _organization(context, home)
    return [
        organization,
        {
            "@type": "WebSite",
            "@id": home + "#website",
            "name": BRAND,
            "url": home,
            "description": description,
            "inLanguage": "ru",
            "publisher": {"@id": organization["@id"]},
        },
    ]


def _breadcrumbs(context, home, canonical):
    items = [{"@type": "ListItem", "position": 1, "name": "Главная", "item": home}]
    for position, crumb in enumerate(context["breadcrumbs"], start=2):
        items.append({
            "@type": "ListItem",
            "position": position,
            "name": crumb["label"],
            "item": context["request"].build_absolute_uri(crumb["url"]) if crumb.get("url") else canonical,
        })
    return {"@type": "BreadcrumbList", "itemListElement": items}


def _product_page(context, canonical):
    # The order is a request. No firm offer or verified reviews for a Product snippet.
    product = context["product"]
    absolute = context["request"].build_absolute_uri
    entity = {
        "@type": "ItemPage",
        "@id": canonical + "#webpage",
        "url": canonical,
        "name": product.name,
        "isPartOf": {
            "@type": "CollectionPage",
            "url": absolute(reverse("catalog:category", args=(product.category.slug,))),
            "name": product.category.name,
        },
    }
    description = product.short_description.strip() or product.description.strip()
    if description:
        entity["description"] = description
    photo = product.primary_photo
    if photo and photo.url:
        entity["image"] = absolute(photo.url)
    if context.get("related_products"):
        entity["relatedLink"] = [
            absolute(reverse("catalog:product", args=(item.slug,)))
            for item in context["related_products"]
        ]
    return entity


def _category_page(context, canonical):
    absolute = context["request"].build_absolute_uri
    items = [
        {
            "@type": "ListItem",
            "position": position,
            "name": product.name,
            "url": absolute(reverse("catalog:product", args=(product.slug,))),
        }
        for position, product in enumerate(context["products"], start=context["page_obj"].start_index())
    ]
    return {
        "@type": "CollectionPage",
        "url": canonical,
        "name": context["category"].name,
        "mainEntity": {"@type": "ItemList", "itemListElement": items},
    }


def _preview_image(context):
    product = context.get("product")
    category = context.get("category")
    if product:
        photo = product.primary_photo
        if photo and photo.url:
            return photo.url, photo.alt_text or product.name
    if category and category.image:
        return category.image.url, category.name
    if context.get("guide_sections"):
        return static("img/about/seafood-table.webp"), "Рыбная тарелка со скумбрией и красной рыбой"
    return static("img/brand-logo.png"), BRAND


@register.inclusion_tag("partials/search-metadata.html", takes_context=True)
def search_metadata(context):
    page_title = context.get("page_title")
    title = context.get("seo_title") or (f"{page_title} — {BRAND}" if page_title else BRAND)
    description = context.get("meta_description") or "Ассортимент рыбной продукции и информация о способах заказа."
    robots = context.get("meta_robots") or ""
    result = {"title": title, "description": description, "robots": robots}
    canonical = context.get("canonical_url")
    if not canonical or "noindex" in robots.lower():
        return result

    request = context["request"]
    home = request.build_absolute_uri(reverse("home"))
    if not robots and (
        canonical == home or context.get("category") or context.get("product") or context.get("guide_sections")
    ):
        result["robots"] = "max-image-preview:large"
    image, alt = _preview_image(context)
    result.update(brand=BRAND, canonical=canonical, image=request.build_absolute_uri(image), image_alt=alt)
    entities = []
    if canonical == home:
        entities = _homepage_entities(context, home, description)
    elif context.get("breadcrumbs"):
        entities = [_breadcrumbs(context, home, canonical)]
        if context.get("product"):
            entities.append(_product_page(context, canonical))
        elif context.get("category") and context.get("page_obj"):
            entities.append(_category_page(context, canonical))
        elif canonical == request.build_absolute_uri(reverse("content:contacts")):
            entities.append(_organization(context, home, include_contacts=True))
    if entities:
        # Keep CMS text inside the JSON script, including literal closing tags.
        data = json.dumps({"@context": "https://schema.org", "@graph": entities}, ensure_ascii=False)
        result["json_ld"] = data.translate({ord("<"): r"\u003C", ord(">"): r"\u003E", ord("&"): r"\u0026"})
    return result
