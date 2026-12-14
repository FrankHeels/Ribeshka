from django.conf import settings
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_safe

from catalog.models import Product
from catalog.public_categories import SMOKED_CATEGORY_SLUG, SMOKED_CHILD_SLUGS, public_categories
from .legal_documents import LEGAL_DOCUMENTS, render_legal_document
from .contact_location import CONTACT_LOCATION
from .fish_guide import guide_sections
from .delivery import DELIVERY_LEGEND
from .models import ConsentRevision, ContentPage


PAGE_DEFAULTS = {
    ContentPage.Key.ABOUT: (
        "О компании",
        "Калининградская рыбёшка: копчёная, вяленая и свежемороженая рыба, внимание к качеству и личный подход к каждому заказу.",
        "Информация о компании ещё не предоставлена заказчиком.",
    ),
    ContentPage.Key.DELIVERY: (
        "Доставка и самовывоз",
        "Доставка рыбы по Калининграду, в пригороды и по области. Проверьте стоимость по адресу на карте или выберите самовывоз.",
        "Доступны доставка и самовывоз. Стоимость и срок доставки продавец согласует после заявки. Подробные условия ещё не предоставлены заказчиком.",
    ),
    ContentPage.Key.CONTACTS: (
        "Контакты",
        "Как связаться с «Калининградской рыбёшкой» по вопросам заказа, доставки и самовывоза. Адрес и схема проезда.",
        "Контактные данные пока не опубликованы.",
    ),
    ContentPage.Key.PRIVACY: (
        "Политика обработки персональных данных",
        "Правила обработки персональных данных на сайте «Калининградская рыбёшка».",
        "Проект документа: перед применением заполните отмеченные поля и проверьте описанные условия обработки.",
    ),
}


def home(request):
    page = ContentPage.objects.filter(key=ContentPage.Key.HOME).first()
    published_products = Product.objects.published().select_related("category").prefetch_related("images")
    categories = (
        public_categories(top_level=True).prefetch_related(
            Prefetch(
                "products",
                queryset=published_products.order_by("display_order", "name", "pk"),
                to_attr="published_products",
            )
        )
    )
    for category in categories:
        category.sample_product = category.published_products[0] if category.published_products else None
        if category.slug == SMOKED_CATEGORY_SLUG and not category.image and (
            category.sample_product is None or not category.sample_product.primary_photo
        ):
            category.sample_product = (
                published_products.filter(category__slug__in=SMOKED_CHILD_SLUGS, images__isnull=False)
                .order_by("display_order", "name", "pk")
                .distinct()
                .first()
            )
    request.navigation_categories = categories
    featured_products = list(published_products.homepage_bestsellers())
    catalog_ready = Product.objects.published().exists()
    return render(
        request,
        "home.html",
        {
            "page_title": page.title if page and page.title else "Рыбная продукция",
            "seo_title": (page.seo_title if page else "") or (
                "Купить рыбу в Калининграде — копчёная и вяленая рыба"
                if catalog_ready else "Калининградская рыбёшка"
            ),
            "meta_description": (page.seo_description if page else "") or (
                "Копчёный угорь, скумбрия горячего и холодного копчения, вяленая камбала и корюшка. "
                "Доставка по Калининграду и области, самовывоз по договорённости."
                if catalog_ready else "Коптим и вялим рыбу в Калининграде. Готовим каталог к публикации."
            ),
            "home_title": page.title if page and page.title else "",
            "categories": categories,
            "featured_products": featured_products,
            "catalog_ready": catalog_ready,
            "hero_values": (
                ("img/quality-raw-material.svg", "Сырьё высочайшего класса"),
                ("img/own-production.svg", "Собственное производство"),
                ("img/modern-standards.svg", "Новейшие стандарты"),
            ),
            "about_summary": page.body if page else "",
        },
    )


SEARCH_TITLES = {
    ContentPage.Key.ABOUT: "Калининградская рыбёшка — копчение и вяление рыбы",
    ContentPage.Key.DELIVERY: "Доставка рыбы в Калининграде — стоимость и самовывоз",
    ContentPage.Key.CONTACTS: "Калининградская рыбёшка — адрес в Гурьевске и телефон",
}


def _page(request, *, key, title, description, notice, template="content/page.html", extra_context=None):
    page = ContentPage.objects.filter(key=key).first()
    page_title = page.title if page and page.title else title
    return render(
        request,
        template,
        {
            "page_title": page_title,
            "seo_title": (page.seo_title if page else "") or SEARCH_TITLES.get(key, ""),
            "meta_description": page.seo_description if page and page.seo_description else description,
            "content_notice": notice,
            "page_body": page.body if page else "",
            "breadcrumbs": [{"label": page_title}],
            **(extra_context or {}),
        },
    )


@require_safe
def fish_guide(request):
    return render(request, "content/fish-guide.html", {
        "page_title": "Как выбрать копчёную и вяленую рыбу",
        "seo_title": "Как выбрать рыбу для нарезки, салата и ужина в Калининграде",
        "meta_description": (
            "Чем отличаются горячее и холодное копчение, что такое провесная форель, "
            "как выбрать угря и разделку пеламиды. Советы к столу и цены за кг в Калининграде."
        ),
        "breadcrumbs": [{"label": "Как выбрать рыбу"}],
        "guide_sections": guide_sections(),
    })


def about(request):
    title, description, notice = PAGE_DEFAULTS[ContentPage.Key.ABOUT]
    return _page(
        request,
        key=ContentPage.Key.ABOUT,
        title=title,
        description=description,
        notice=notice,
        template="content/about.html",
    )


def delivery(request):
    title, description, notice = PAGE_DEFAULTS[ContentPage.Key.DELIVERY]
    return _page(
        request,
        key=ContentPage.Key.DELIVERY,
        title=title,
        description=description,
        notice=notice,
        template="content/delivery.html",
        extra_context={"yandex_maps_api_key": settings.YANDEX_MAPS_API_KEY, "delivery_legend": DELIVERY_LEGEND},
    )


def contacts(request):
    title, description, notice = PAGE_DEFAULTS[ContentPage.Key.CONTACTS]
    return _page(
        request,
        key=ContentPage.Key.CONTACTS,
        title=title,
        description=description,
        notice=notice,
        template="content/contacts.html",
        extra_context={"contact_location": CONTACT_LOCATION, "yandex_maps_api_key": settings.YANDEX_MAPS_API_KEY},
    )


def privacy(request):
    title, description, notice = PAGE_DEFAULTS[ContentPage.Key.PRIVACY]
    document = render_legal_document("policy")
    return _page(
        request,
        key=ContentPage.Key.PRIVACY,
        title=title,
        description=description,
        notice=notice,
        template="content/legal.html",
        extra_context={
            "legal_html": document["html"],
            "legal_draft_notice": document["draft_notice"],
            "legal_current_key": "policy",
            "legal_navigation": _legal_navigation("policy"),
            "meta_robots": "noindex, nofollow",
        },
    )


def _legal_navigation(current_key):
    return [
        {
            "key": key,
            "title": document["title"],
            "url": reverse(document["route"]),
            "current": key == current_key,
        }
        for key, document in LEGAL_DOCUMENTS.items()
        if key != "metrica" or current_key == "metrica"
    ]


def _standalone_legal_page(request, key):
    document = render_legal_document(key)
    return render(
        request,
        "content/legal.html",
        {
            "page_title": document["title"],
            "meta_description": document["description"],
            "meta_robots": "noindex, nofollow",
            "breadcrumbs": [{"label": document["title"]}],
            "legal_html": document["html"],
            "legal_draft_notice": document["draft_notice"],
            "legal_current_key": key,
            "legal_navigation": _legal_navigation(key),
        },
    )


def personal_data_consent(request):
    return _standalone_legal_page(request, "consent")


def consent_revision(request, revision_id):
    revision = get_object_or_404(ConsentRevision, revision_id=revision_id)
    document = render_legal_document("consent", source=revision.text)
    return render(
        request,
        "content/legal.html",
        {
            "page_title": document["title"],
            "meta_description": document["description"],
            "meta_robots": "noindex, nofollow",
            "breadcrumbs": [{"label": document["title"]}],
            "legal_html": document["html"],
            "legal_draft_notice": document["draft_notice"],
            "legal_current_key": "consent",
            "legal_navigation": _legal_navigation("consent"),
            "legal_revision": revision,
        },
    )


def yandex_metrica_consent(request):
    return _standalone_legal_page(request, "metrica")


def not_found(request, exception=None):
    return render(
        request,
        "errors/404.html",
        {"page_title": "Страница не найдена", "meta_robots": "noindex, nofollow"},
        status=404,
    )


@require_safe
def robots(request):
    sitemap_url = request.build_absolute_uri(reverse("sitemap"))
    return HttpResponse(
        f"User-agent: *\nAllow: /\n\nSitemap: {sitemap_url}\n",
        content_type="text/plain; charset=utf-8",
    )


@require_safe
def sitemap(request):
    absolute = request.build_absolute_uri
    entries = [
        {"url": absolute(reverse(name))}
        for name in (
            "home",
            "inquiries:wholesale",
            "content:about",
            "content:fish_guide",
            "content:delivery",
            "content:contacts",
        )
    ]
    entries.extend(
        {"url": absolute(reverse("catalog:category", args=(slug,)))}
        for slug in public_categories().order_by().values_list("slug", flat=True).distinct()
    )
    for product in Product.objects.published().only("slug").prefetch_related("images"):
        entries.append({
            "url": absolute(reverse("catalog:product", args=(product.slug,))),
            "images": [absolute(photo.url) for photo in product.photos if photo.url][:1000],
        })
    return render(
        request,
        "sitemap.xml",
        {"entries": entries},
        content_type="application/xml; charset=utf-8",
    )


@require_safe
def llms(request):
    """Short Markdown directory of public sections for compatible readers."""
    lines = [
        "# Калининградская рыбёшка",
        "",
        "> Рыба в Калининграде оптом и в розницу. Цены ориентировочные. "
        "Наличие, вес и итоговую стоимость подтверждает менеджер.",
        "",
        "## Заказ и получение",
        "",
    ]
    for route, label, summary in (
        ("content:fish_guide", "Как выбрать рыбу", "Копчение, разделка и выбор рыбы для разных блюд."),
        ("home", "Главная и ассортимент", "Выбор рыбы и переход к розничной заявке через корзину."),
        ("inquiries:wholesale", "Оптовая заявка", "Отдельный запрос ассортимента и условий поставки для бизнеса."),
        ("content:delivery", "Доставка и самовывоз", "Зоны доставки и порядок согласования получения заказа."),
        ("content:contacts", "Контакты", "Как связаться с продавцом и найти его на карте."),
        ("content:about", "О компании", "Сведения о производстве и подходе к качеству рыбы."),
        ("sitemap", "Карта сайта", "Полный список публичных страниц, включая отдельные карточки товаров."),
    ):
        lines.append(f"- [{label}]({request.build_absolute_uri(reverse(route))}) — {summary}")

    categories = public_categories().values_list("name", "slug")
    if categories:
        lines.extend(["", "## Категории", ""])
        for name, slug in categories:
            label = " ".join(name.split()).translate(str.maketrans({"\\": r"\\", "[": r"\[", "]": r"\]"}))
            url = request.build_absolute_uri(reverse("catalog:category", args=(slug,)))
            lines.append(f"- [{label}]({url})")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
