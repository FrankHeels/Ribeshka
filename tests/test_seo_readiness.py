"""Public search metadata and indexing exclusions for the retail cart."""

import json
from decimal import Decimal
from html import escape
from pathlib import Path
from xml.etree import ElementTree

from django.contrib.staticfiles import finders
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from PIL import Image

from catalog.models import Category, Product, ProductImage
from catalog.related import related_products
from content.fish_guide import SECTIONS
from content.models import ContentPage, SiteSettings
from content.templatetags.search_metadata import search_metadata
from integrations.models import MoySkladProduct
from integrations.moysklad.size_variants import CONSOLIDATED_SIZES
from orders.cart import CART_SESSION_KEY
from tests.moysklad_helpers import ACCOUNT_ID


class CartIndexingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="SEO category", slug="seo-category")
        cls.product = Product.objects.create(
            name="SEO cart fish",
            slug="seo-cart-fish",
            category=cls.category,
            price_per_kg=Decimal("120.00"),
            is_published=True,
        )

    def add_product(self, client):
        response = client.post(
            reverse("orders:cart"),
            {"action": "add", "product_id": self.product.pk, "weight": "2"},
        )
        self.assertRedirects(response, reverse("orders:cart"), fetch_redirect_response=False)
        self.assertEqual(client.session[CART_SESSION_KEY], {str(self.product.pk): "2"})
        return response

    def assert_private_and_excluded(self, response):
        self.assertEqual(response.get("X-Robots-Tag"), "noindex, nofollow")
        cache_directives = {part.strip() for part in response["Cache-Control"].split(",")}
        self.assertTrue({"private", "no-store"}.issubset(cache_directives))

    def test_get_and_head_exclude_empty_and_populated_cart_without_changing_session(self):
        for populated in (False, True):
            with self.subTest(populated=populated):
                client = Client()
                if populated:
                    self.add_product(client)
                for method in ("get", "head"):
                    with self.subTest(method=method):
                        response = getattr(client, method)(reverse("orders:cart"))
                        self.assertEqual(response.status_code, 200)
                        self.assert_private_and_excluded(response)
                        if method == "get":
                            self.assertContains(response, '<meta name="robots" content="noindex, nofollow">')
                            self.assertNotContains(response, '<meta name="robots" content="index, follow">')
                            if populated:
                                self.assertContains(response, self.product.name)
                        else:
                            self.assertEqual(response.content, b"")
                        expected_lines = {str(self.product.pk): "2"} if populated else {}
                        self.assertEqual(client.session.get(CART_SESSION_KEY, {}), expected_lines)

    def test_successful_cart_action_redirect_is_private_and_excluded(self):
        response = self.add_product(self.client)
        self.assert_private_and_excluded(response)

    def test_invalid_update_remains_private_excluded_and_preserves_line(self):
        self.add_product(self.client)
        response = self.client.post(
            reverse("orders:cart"),
            {"action": "update", "cart_line_id": str(self.product.pk), "weight": "0"},
        )
        self.assertEqual(response.status_code, 400)
        self.assert_private_and_excluded(response)
        self.assertContains(response, '<meta name="robots" content="noindex, nofollow">', status_code=400)
        self.assertContains(response, "Вес не сохранён. Исправьте значение.", status_code=400)
        self.assertEqual(self.client.session[CART_SESSION_KEY], {str(self.product.pk): "2"})

    def test_unknown_action_response_is_private_and_excluded(self):
        response = self.client.post(reverse("orders:cart"), {"action": "unknown"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.content.decode(), "Неизвестное действие корзины.")
        self.assert_private_and_excluded(response)
        self.assertEqual(self.client.session.get(CART_SESSION_KEY, {}), {})


class PublicSearchMetadataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(
            name="Public SEO fish",
            slug="public-seo-fish",
            seo_title="Категория & рыба",
            seo_description='Категория "рыба" <для выбора>.',
        )
        cls.products = [
            Product.objects.create(
                name=f"Public SEO fish {number:02d}",
                slug=f"public-seo-fish-{number:02d}",
                category=cls.category,
                price_per_kg=Decimal("120.00"),
                is_published=True,
                seo_title=f"Рыба {number:02d} & ассортимент",
                seo_description=f'Описание "рыбы {number:02d}" <для выбора>.',
            )
            for number in range(13)
        ]
        cls.hidden_category = Category.objects.create(name="Hidden SEO fish", slug="hidden-seo-fish")
        cls.blocked_category = Category.objects.create(name="Blocked SEO fish", slug="blocked-seo-fish")
        cls.empty_category = Category.objects.create(name="Empty SEO fish", slug="empty-seo-fish")
        cls.unavailable_products = [
            Product.objects.create(
                name=f"Unavailable SEO fish {number}",
                slug=f"unavailable-seo-fish-{number}",
                category=category,
                price_per_kg=Decimal("120.00"),
                is_published=published,
                integration_block_reason=reason,
            )
            for number, (category, published, reason) in enumerate(
                (
                    (cls.category, False, ""),
                    (cls.category, True, "archived"),
                    (cls.hidden_category, False, ""),
                    (cls.blocked_category, True, "archived"),
                )
            )
        ]

    def assert_canonical(self, response, path):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'<link rel="canonical" href="https://testserver{path}">', count=1)
        self.assertEqual(response.content.count(b'<link rel="canonical"'), 1)
        self.assertNotContains(response, '<meta name="robots" content="noindex')
        self.assertNotIn("noindex", response.get("X-Robots-Tag", "").lower())

    def test_large_previews_are_limited_to_public_catalog_and_buying_advice(self):
        directive = '<meta name="robots" content="max-image-preview:large">'
        category = reverse("catalog:category", args=(self.category.slug,))
        product = reverse("catalog:product", args=(self.products[0].slug,))
        for path in (reverse("home"), category, category + "?page=2", product, reverse("content:fish_guide")):
            with self.subTest(path=path):
                response = self.client.get(path, secure=True)
                self.assertContains(response, directive, count=1)
                self.assertContains(response, '<meta name="robots"', count=1)

        for route in ("orders:cart", "inquiries:wholesale", "content:about", "content:contacts", "content:delivery"):
            with self.subTest(route=route):
                self.assertNotContains(self.client.get(reverse(route)), "max-image-preview")

    def test_explicit_preview_limits_and_missing_canonical_take_priority(self):
        request = RequestFactory().get("/")
        context = {"request": request, "product": self.products[0]}
        self.assertEqual(search_metadata(context)["robots"], "")
        context["canonical_url"] = request.build_absolute_uri()
        for rule in ("noindex, nofollow", "max-image-preview:none", "max-image-preview:standard"):
            with self.subTest(rule=rule):
                self.assertEqual(search_metadata({**context, "meta_robots": rule})["robots"], rule)

    def test_robots_advertises_absolute_sitemap_and_allows_get_and_head(self):
        response = self.client.get(reverse("robots"), secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(
            response.content.decode(),
            "User-agent: *\nAllow: /\n\nSitemap: https://testserver/sitemap.xml\n",
        )
        head = self.client.head(reverse("robots"), secure=True)
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head["Content-Type"], response["Content-Type"])
        self.assertEqual(head.content, b"")

    def test_sitemap_contains_only_absolute_public_pages_and_eligible_catalog(self):
        response = self.client.get(reverse("sitemap"), secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml; charset=utf-8")
        root = ElementTree.fromstring(response.content)
        locations = [node.text for node in root.findall("{*}url/{*}loc")]
        expected_paths = {
            reverse(name)
            for name in ("home", "inquiries:wholesale", "content:about", "content:delivery", "content:contacts", "content:fish_guide")
        }
        expected_paths.add(reverse("catalog:category", args=(self.category.slug,)))
        expected_paths.update(reverse("catalog:product", args=(product.slug,)) for product in self.products)
        self.assertEqual(set(locations), {f"https://testserver{path}" for path in expected_paths})
        self.assertEqual(len(locations), len(expected_paths))

    def test_sitemap_includes_only_product_photos_for_their_public_pages(self):
        product = self.products[0]
        ProductImage.objects.bulk_create([
            ProductImage(product=product, image="fish.jpg"),
            ProductImage(product=product, image="main.jpg", is_primary=True),
            ProductImage(product=self.unavailable_products[0], image="hidden.jpg"),
            ProductImage(product=self.unavailable_products[1], image="blocked.jpg"),
        ])
        response = self.client.get(reverse("sitemap"), secure=True)
        root = ElementTree.fromstring(response.content)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9",
              "i": "http://www.google.com/schemas/sitemap-image/1.1"}
        photos = {
            entry.findtext("s:loc", namespaces=ns): [img.text for img in entry.findall("i:image/i:loc", ns)]
            for entry in root.findall("s:url", ns) if entry.find("i:image", ns) is not None
        }
        url = "https://testserver" + reverse("catalog:product", args=(product.slug,))
        self.assertEqual(photos, {url: ["https://testserver/media/fish.jpg", "https://testserver/media/main.jpg"]})

    def test_guide_answers_buyers_and_links_only_eligible_products_with_live_prices(self):
        guide = reverse("content:fish_guide")
        fish, hidden, blocked = self.products[0], *self.unavailable_products[:2]
        for product, name in ((fish, "Провесная форель"), (hidden, "Копчёный угорь"), (blocked, "Филе угря")):
            Product.objects.filter(pk=product.pk).update(name=name)
        response = self.client.get(guide, {"ref": "google"}, secure=True)
        self.assert_canonical(response, guide)
        self.assertContains(response, "Что такое провесная форель")
        self.assertContains(response, reverse("catalog:product", args=(fish.slug,)))
        self.assertContains(response, "120,00")
        for product in (hidden, blocked):
            self.assertNotContains(response, product.slug)
        self.assertContains(self.client.get("/"), f'href="{guide}"')
        self.assertContains(self.client.get("/llms.txt"), guide)
        self.assertEqual(self.client.head(guide).status_code, 200)
        self.assertEqual(self.client.post(guide).status_code, 405)
        Product.objects.all().update(is_published=False)
        response = self.client.get(guide)
        self.assertContains(response, "Что такое провесная форель")
        self.assertNotContains(response, fish.slug)
        self.assertNotContains(response, "120,00")

    def test_category_advice_numbered_navigation_and_schema_follow_actual_page(self):
        Category.objects.filter(pk=self.category.pk).update(description="Совет <покупателю>")
        for n in range(13, 49):
            Product.objects.create(name=f"Public SEO fish {n}", category=self.category,
                                   is_published=True, price_per_kg=10)
        path = reverse("catalog:category", args=(self.category.slug,))
        first = self.client.get(path)
        self.assertContains(first, "Совет &lt;покупателю&gt;")
        for n in range(2, 6):
            self.assertContains(first, f'href="?page={n}"')
        last = self.client.get(path + "?page=5", secure=True)
        self.assertNotContains(last, "Совет &lt;покупателю&gt;")
        self.assertContains(last, f'href="{path}"')
        collection = self.graph(last)[1]
        self.assertEqual(collection["url"], "https://testserver" + path + "?page=5")
        items = collection["mainEntity"]["itemListElement"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://testserver/catalog/products/public-seo-fish-48/")
        self.assertEqual(items[0]["position"], 49)

    def test_contacts_show_verified_map_coordinates_only_for_matching_public_address(self):
        settings, _ = SiteSettings.objects.update_or_create(pk=1, defaults={"address": "г. Гурьевск, ул. Каштановая, 1Б"})
        contacts = reverse("content:contacts")
        org = self.graph(self.client.get(contacts))[1]
        self.assertEqual(org["location"]["geo"]["latitude"], 54.764501)
        self.assertEqual(org["location"]["geo"]["longitude"], 20.608287)
        self.assertEqual(org["location"]["address"], settings.address)
        SiteSettings.objects.filter(pk=1).update(address="Новый адрес")
        self.assertNotIn("location", self.graph(self.client.get(contacts))[1])
        ContentPage.objects.update_or_create(key="contacts", defaults={"seo_title": "Наш адрес"})
        self.assertContains(self.client.get(contacts), "<title>Наш адрес</title>")

    def test_product_metadata_is_escaped_and_tracking_does_not_change_canonical(self):
        product = self.products[0]
        path = reverse("catalog:product", args=(product.slug,))
        response = self.client.get(path, {"utm_source": "seo-test", "page": "2"}, secure=True)
        self.assert_canonical(response, path)
        self.assertContains(response, f"<title>{escape(product.seo_title)}</title>")
        self.assertContains(response, f'<meta name="description" content="{escape(product.seo_description)}">')

    def test_category_pagination_has_canonical_for_actual_page_and_crawlable_links(self):
        path = reverse("catalog:category", args=(self.category.slug,))
        for page, expected_suffix in (("1", ""), ("2", "?page=2"), ("999", "?page=2"), ("invalid", "")):
            with self.subTest(page=page):
                response = self.client.get(path, {"page": page, "utm_source": "seo-test"}, secure=True)
                self.assert_canonical(response, path + expected_suffix)
                if expected_suffix:
                    self.assertContains(response, "<title>Категория &amp; рыба — страница 2</title>")
                    self.assertIn("Public SEO fish 12", response.context["meta_description"])
                    self.assertNotIn("Public SEO fish 00", response.context["meta_description"])
                    self.assertIn("страница 2 из 2", response.context["meta_description"])
                    self.assertNotIn("999", response.context["seo_title"])
                else:
                    self.assertContains(response, f"<title>{escape(self.category.seo_title)}</title>")
                    self.assertContains(response, f'<meta name="description" content="{escape(self.category.seo_description)}">')
                other_page = path if expected_suffix else "?page=2"
                self.assertContains(response, f'href="{other_page}"')
                self.assertNotContains(response, 'href="?page=1"')
                for product in self.unavailable_products:
                    self.assertNotContains(response, reverse("catalog:product", args=(product.slug,)))

    def test_category_snippet_names_only_public_products_on_that_page_and_escapes_them(self):
        path = reverse("catalog:category", args=(self.category.slug,))
        Category.objects.filter(pk=self.category.pk).update(seo_title="", seo_description="")
        Product.objects.filter(pk=self.products[-1].pk).update(name='Язь "Домашний" <тест>')
        response = self.client.get(path, {"page": 2})
        self.assertIn("Public SEO fish", response.context["seo_title"])
        self.assertIn("страница 2", response.context["seo_title"])
        description = response.context["meta_description"]
        self.assertIn('Язь "Домашний" <тест>', description)
        self.assertNotIn("Unavailable SEO fish", description)
        self.assertContains(response, f'<meta name="description" content="{escape(description)}">')
        self.assertContains(response, f'<meta property="og:description" content="{escape(description)}">')

    def test_guide_topic_links_have_unique_targets_and_product_matches(self):
        guide = self.client.get(reverse("content:fish_guide"))
        names = []
        for anchor, question, _, examples in SECTIONS:
            with self.subTest(anchor=anchor):
                self.assertContains(guide, f'id="{anchor}"', count=1)
                self.assertContains(guide, f'href="#{anchor}">{escape(question)}</a>', count=1)
                names.extend(examples)
        self.assertEqual(len(names), len(set(names)))

    def test_long_category_title_keeps_subject_and_actual_page_number(self):
        Category.objects.filter(pk=self.category.pk).update(
            seo_title="Рыба холодного копчения в Калининграде — цены за кг",
        )
        path = reverse("catalog:category", args=(self.category.slug,))
        response = self.client.get(path, {"page": 8})
        self.assertContains(response, "<title>Рыба холодного копчения в Калининграде — страница 2</title>")

    def test_guide_anchor_answers_product_question_and_survives_catalog_changes(self):
        guide = reverse("content:fish_guide")
        fish = self.products[0]
        path = reverse("catalog:product", args=(fish.slug,))
        Product.objects.filter(pk=fish.pk).update(name="Юкола судака")
        page = self.client.get(path)
        self.assertContains(page, f'href="{guide}#yukola"')
        self.assertContains(page, "Какую юколу выбрать для нарезки?")
        advice = self.client.get(guide)
        self.assertContains(advice, 'id="yukola"', count=1)
        self.assertContains(advice, f'href="{path}"')
        Product.objects.filter(pk=fish.pk).update(name="Другая рыба")
        self.assertNotContains(self.client.get(path), f'href="{guide}#yukola"')
        self.assertNotContains(self.client.get(guide), f'href="{path}"')

    def test_buyer_advice_links_back_to_available_examples_only(self):
        guide = reverse("content:fish_guide")
        examples = (
            ("bulyon", "Рыбные головы"),
            ("bulyon", "Рыбные хребты"),
            ("forel-bez-golovy", "Форель без головы"),
            ("forel-bez-golovy", "Речная форель холодного копчения"),
            ("seld", "Сельдь горячего копчения"),
            ("seld", "Сельдь холодного копчения"),
            ("seld", "Филе сельди по-датски"),
            ("maslyanaya-ryba", "Филе масляной рыбы"),
            ("maslyanaya-ryba", "Хвосты масляной рыбы"),
        )
        for product, (_, name) in zip(self.products, examples):
            Product.objects.filter(pk=product.pk).update(name=name)

        response = self.client.get(guide)
        for product, (anchor, name) in zip(self.products, examples):
            with self.subTest(name=name):
                path = reverse("catalog:product", args=(product.slug,))
                self.assertContains(response, f'href="{path}">{name} ·', count=1)
                self.assertContains(self.client.get(path), f'href="{guide}#{anchor}"')

        Product.objects.filter(pk__in=[self.products[i].pk for i in (0, 4)]).update(is_published=False)
        Product.objects.filter(pk__in=[self.products[i].pk for i in (2, 7)]).update(integration_block_reason="archived")
        response = self.client.get(guide)
        for index in (0, 2, 4, 7):
            self.assertContains(response, f'id="{examples[index][0]}"', count=1)
            self.assertNotContains(response, self.products[index].slug)
            self.assertContains(response, self.products[index + 1].slug)

    def test_public_page_loads_small_logo_and_square_favicon_but_keeps_social_original(self):
        response = self.client.get(reverse("content:about"), secure=True)
        self.assertContains(response, 'src="/static/img/brand-logo-240.webp"', count=2)
        self.assertContains(response, 'sizes="96x96" href="/static/img/favicon-96.png"')
        self.assertNotContains(response, 'src="/static/img/brand-logo.png"')
        self.assertContains(response, 'property="og:image" content="https://testserver/static/img/brand-logo.png"')
        self.assertLessEqual(len(response.context["seo_title"]), 60)
        for filename, size in (("brand-logo-240.webp", (240, 204)), ("favicon-96.png", (96, 96))):
            file = Path(finders.find("img/" + filename))
            self.assertLess(file.stat().st_size, 50000)
            with Image.open(file) as logo:
                self.assertEqual(logo.size, size)
                self.assertIn("A", logo.getbands())

    def test_consolidated_size_urls_redirect_only_to_public_equivalents(self):
        source_id, target_id = next(iter(CONSOLIDATED_SIZES.items()))
        old, new = f"08-{source_id.hex}", f"1-{target_id.hex}"
        MoySkladProduct.objects.create(account_id=ACCOUNT_ID, external_id=source_id, product=self.unavailable_products[0])
        MoySkladProduct.objects.create(account_id=ACCOUNT_ID, external_id=target_id, product=self.products[0])
        old_path = reverse("catalog:product", args=(old,))
        new_path = reverse("catalog:product", args=(new,))
        Product.objects.filter(pk=self.unavailable_products[0].pk).update(slug=old)
        target = Product.objects.filter(pk=self.products[0].pk)
        target.update(slug=new)
        for method in (self.client.get, self.client.head):
            response = method(old_path + "?next=//invalid.example")
            self.assertRedirects(response, new_path, status_code=301)
        self.assertNotContains(self.client.get(reverse("sitemap")), old)
        self.assertEqual(self.client.post(old_path).status_code, 404)
        target.update(integration_block_reason="archived")
        self.assertEqual(self.client.get(old_path).status_code, 404)
        target.update(integration_block_reason="", is_published=False)
        self.assertEqual(self.client.get(old_path).status_code, 404)
        target.update(is_published=True)
        Product.objects.filter(slug=old).update(is_published=True)
        self.assert_canonical(self.client.get(old_path, secure=True), old_path)

    def test_unpublished_and_blocked_catalog_urls_are_not_public_search_pages(self):
        paths = [reverse("catalog:product", args=(product.slug,)) for product in self.unavailable_products]
        paths.extend(
            reverse("catalog:category", args=(category.slug,))
            for category in (self.hidden_category, self.blocked_category, self.empty_category)
        )
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path, secure=True)
                self.assertEqual(response.status_code, 404)
                self.assertContains(response, '<meta name="robots" content="noindex, nofollow">', status_code=404)
                self.assertNotContains(response, '<link rel="canonical"', status_code=404)

    def graph(self, response):
        markup = response.content.decode()
        self.assertEqual(markup.count('type="application/ld+json"'), 1)
        data = markup.split('<script type="application/ld+json">')[1].split('</script>')[0]
        return json.loads(data)["@graph"]

    def test_home_purchase_intent_and_editable_defaults(self):
        page, _ = ContentPage.objects.update_or_create(key="home", defaults={
            "title": "", "seo_title": "", "seo_description": "",
        })
        response = self.client.get("/?ref=search", secure=True)
        self.assert_canonical(response, "/")
        self.assertContains(response, '<h1 id="home-hero-title">Купить рыбу в Калининграде</h1>', html=True)
        self.assertContains(response, "<title>Купить рыбу в Калининграде — копчёная и вяленая рыба</title>")
        self.assertContains(response, "фото и цены за килограмм")
        self.assertNotContains(response, "свежемороженая рыба")
        description = self.graph(response)[1]["description"]
        self.assertIn("Доставка по Калининграду и области", description)
        self.assertContains(response, f'<meta name="description" content="{description}">')
        self.assertContains(response, f'<meta property="og:description" content="{description}">')
        ContentPage.objects.filter(pk=page.pk).update(title="Своя витрина", seo_title="Наш магазин")
        response = self.client.get("/")
        self.assertContains(response, '<h1 id="home-hero-title">Своя витрина</h1>', html=True)
        self.assertContains(response, "<title>Наш магазин</title>")

    def test_empty_home_does_not_advertise_unpublished_fish(self):
        Product.objects.all().update(is_published=False)
        response = self.client.get("/")
        self.assertContains(response, "Готовим каталог к публикации.")
        self.assertNotContains(response, "Купить рыбу в Калининграде")
        self.assertNotContains(response, "Копчёный угорь")

    def test_home_metadata_uses_public_contacts_and_safe_cms_values(self):
        SiteSettings.objects.update_or_create(pk=1, defaults={
            "phone_primary": "+7 000 000 00 00", "phone_secondary": "private-number",
            "email": "shop@example.test", "address": "",
        })
        payload = '</script><script>alert("test")</script>'
        ContentPage.objects.filter(key="home").update(seo_title="Рыба & море", seo_description=payload)
        response = self.client.get("/?utm_source=test", secure=True)
        organization, site = self.graph(response)
        self.assertEqual(organization["@type"], "Organization")
        self.assertNotIn("telephone", organization)
        contacts = self.client.get(reverse("content:contacts"), secure=True)
        _, contact_org = self.graph(contacts)
        self.assertEqual(contact_org["@id"], organization["@id"])
        self.assertEqual(contact_org["telephone"], "+7 000 000 00 00")
        self.assertEqual(contact_org["email"], "shop@example.test")
        self.assertNotIn("address", contact_org)
        self.assertNotIn("private-number", str(contact_org))
        self.assertEqual(site["@type"], "WebSite")
        self.assertEqual(site["name"], organization["name"])
        self.assertEqual(site["publisher"]["@id"], organization["@id"])
        self.assertEqual(site["url"], "https://testserver/")
        self.assertEqual(site["description"], payload)
        self.assertNotContains(response, payload)
        self.assertContains(response, '<meta property="og:title" content="Рыба &amp; море">')
        self.assertContains(response, '<meta property="og:image" content="https://testserver/static/img/brand-logo.png">')

    def test_catalog_graph_tracks_public_navigation_and_actual_page(self):
        product = self.products[0]
        path = reverse("catalog:product", args=(product.slug,))
        category = reverse("catalog:category", args=(self.category.slug,))
        response = self.client.get(path, {"ref": "test"}, secure=True)
        graph = self.graph(response)
        self.assertEqual(graph[0]["@type"], "BreadcrumbList")
        items = graph[0]["itemListElement"]
        self.assertEqual([x["item"] for x in items], ["https://testserver" + p for p in ("/", category, path)])
        self.assertEqual([x["position"] for x in items], [1, 2, 3])
        self.assertNotIn("Offer", str(graph))
        response = self.client.get(category, {"page": 999, "ref": "test"}, secure=True)
        url = "https://testserver" + category + "?page=2"
        self.assertEqual(self.graph(response)[0]["itemListElement"][-1]["item"], url)
        self.assertContains(response, f'<meta property="og:url" content="{url}">')
        self.assertContains(response, '<h2 class="visually-hidden">Товары категории')

    def test_private_pages_have_no_public_preview_or_schema(self):
        for path in (reverse("orders:cart"), reverse("content:privacy"), "/not-found/"):
            response = self.client.get(path)
            self.assertNotIn(b'property="og:', response.content)
            self.assertNotIn(b'application/ld+json', response.content)

    def test_llms_directory_only_lists_public_categories(self):
        response = self.client.get("/llms.txt", secure=True)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertContains(response, "https://testserver/sitemap.xml")
        self.assertContains(response, "https://testserver/catalog/categories/public-seo-fish/")
        for category in (self.empty_category, self.blocked_category, self.hidden_category):
            self.assertNotContains(response, category.slug)
        self.assertEqual(self.client.head("/llms.txt").status_code, 200)
        self.assertEqual(self.client.post("/llms.txt").status_code, 405)

    def test_product_photo_and_short_description_fallback(self):
        product = self.products[0]
        Product.objects.filter(pk=product.pk).update(seo_description="", short_description="Филе окуня.")
        ProductImage.objects.bulk_create([
            ProductImage(product=product, image="other.jpg"),
            ProductImage(product=product, image="fillet.jpg", is_primary=True, alt_text='Филе "окунь"'),
        ])
        response = self.client.get(reverse("catalog:product", args=(product.slug,)), secure=True)
        entity = self.graph(response)[1]
        self.assertEqual(entity["image"], "https://testserver/media/fillet.jpg")
        self.assertEqual(entity["description"], "Филе окуня.")
        self.assertContains(response, '<meta property="og:image" content="https://testserver/media/fillet.jpg">')
        self.assertContains(response, '<meta property="og:image:alt" content="Филе &quot;окунь&quot;">')
        self.assertContains(response, '<meta name="description" content="Филе окуня. Укажите желаемый вес')

    def test_product_schema_uses_visible_text_and_canonical_without_fallback_logo(self):
        product = self.products[0]
        payload = 'Филе & рыба </script><script>alert("test")</script>'
        Product.objects.filter(pk=product.pk).update(description=payload)
        path = reverse("catalog:product", args=(product.slug,))
        response = self.client.get(path, {"ref": "test"}, secure=True)
        _, entity = self.graph(response)
        self.assertEqual(entity["@type"], "ItemPage")
        self.assertEqual(entity["@id"], f"https://testserver{path}#webpage")
        self.assertEqual(entity["url"], "https://testserver" + path)
        self.assertEqual(entity["name"], product.name)
        self.assertEqual(entity["isPartOf"]["name"], product.category.name)
        self.assertEqual(entity["description"], payload)
        self.assertNotContains(response, payload)
        for key in ("image", "offers", "price", "availability", "aggregateRating", "review"):
            self.assertNotIn(key, entity)
        category = self.client.get(reverse("catalog:category", args=(self.category.slug,)))
        self.assertEqual([item["@type"] for item in self.graph(category)], ["BreadcrumbList", "CollectionPage"])

    def test_public_links_cover_catalog_and_match_product_graph(self):
        other = Product.objects.create(
            name="Другой товар", slug="other-fish", category=self.empty_category,
            price_per_kg=Decimal("100"), is_published=True,
        )
        public = [*self.products, other]
        incoming = set()
        for product in public:
            response = self.client.get(reverse("catalog:product", args=(product.slug,)), secure=True)
            related = response.context["related_products"]
            ids = {item.pk for item in related}
            self.assertEqual(len(related), 3)
            self.assertEqual(len(ids), 3)
            self.assertNotIn(product.pk, ids)
            incoming.update(ids)
            expected = []
            for item in related:
                path = reverse("catalog:product", args=(item.slug,))
                self.assertContains(response, f'<a href="{path}">{escape(item.name)}</a>', html=True)
                expected.append(f"https://testserver{path}")
            self.assertEqual(self.graph(response)[1]["relatedLink"], expected)
            for hidden in self.unavailable_products:
                self.assertNotContains(response, hidden.slug)
        self.assertEqual(incoming, {item.pk for item in public})

    def test_related_fish_across_categories_and_small_catalog(self):
        product = self.products[0]
        Product.objects.filter(pk=product.pk).update(name="Форель холодного копчения")
        trout = Product.objects.create(
            name="Стейк форели", slug="steak", category=self.empty_category,
            price_per_kg=Decimal("100"), is_published=True,
        )
        path = reverse("catalog:product", args=(product.slug,))
        self.assertEqual(self.client.get(path).context["related_products"][0], trout)
        Product.objects.exclude(pk__in=[product.pk, trout.pk]).update(is_published=False)
        self.assertEqual(self.client.get(path).context["related_products"], [trout])
        Product.objects.filter(pk=trout.pk).update(integration_block_reason="archived")
        response = self.client.get(path)
        self.assertNotContains(response, "related-products-title")
        self.assertNotIn("relatedLink", self.graph(response)[1])

    def test_related_links_need_one_query_including_visible_names_and_slugs(self):
        with self.assertNumQueries(1):
            links = [(item.name, item.slug) for item in related_products(self.products[0])]
        self.assertEqual(len(links), 3)
