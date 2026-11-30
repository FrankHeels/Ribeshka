"""Public assortment groups retain existing category and product routes."""

import re
from xml.etree import ElementTree

from django.test import TestCase
from django.urls import reverse

from catalog.models import Category, Product


class CatalogGroupingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.smoked = Category.objects.create(name="Копчёная рыба", slug="kopchenaya-ryba", display_order=0)
        cls.dried = Category.objects.create(name="Вяленая рыба", slug="vyalenaya-ryba", display_order=1)
        cls.frozen = Category.objects.create(
            name="Свежемороженая рыба", slug="svezhemorozhennaya-ryba", display_order=2,
        )
        cls.cold = Category.objects.create(name="Холодное копчение", slug="kholodnoe-kopchenie", display_order=3)
        cls.hot = Category.objects.create(name="Горячее копчение", slug="goryachee-kopchenie", display_order=4)
        cls.smoked_product = cls.make_product(cls.smoked, "smoked-fish")
        cls.cold_product = cls.make_product(cls.cold, "cold-fish")
        cls.hot_product = cls.make_product(cls.hot, "hot-fish")
        cls.make_product(cls.dried, "dried-fish")
        cls.make_product(cls.frozen, "frozen-fish")
        cls.hidden_product = cls.make_product(cls.cold, "hidden-cold-fish", is_published=False)
        cls.blocked_product = cls.make_product(cls.hot, "blocked-hot-fish", integration_block_reason="archived")

    @staticmethod
    def make_product(category, slug, **extra_fields):
        return Product.objects.create(
            category=category, slug=slug, name=slug, price_per_kg="100.00",
            **{"is_published": True, **extra_fields},
        )

    @staticmethod
    def category_url(category):
        return reverse("catalog:category", args=(category.slug,))

    @staticmethod
    def category_links(fragment):
        return re.findall(r'href="(/catalog/categories/[^"?]+/)"', fragment)

    def page_fragment(self, response, tag, attribute, value):
        match = re.search(
            rf'<{tag}\b[^>]*\b{attribute}="{re.escape(value)}"[^>]*>(.*?)</{tag}>',
            response.content.decode(), re.DOTALL,
        )
        self.assertIsNotNone(match, f"Missing {tag} with {attribute}={value}")
        return match.group(1)

    def test_home_assortment_exposes_three_root_categories(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        assortment = self.page_fragment(response, "section", "id", "assortment")
        self.assertEqual(
            self.category_links(assortment),
            [self.category_url(category) for category in (self.smoked, self.dried, self.frozen)],
        )

    def test_desktop_and_mobile_menus_nest_the_smoking_categories(self):
        for path in (reverse("home"), self.category_url(self.cold)):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            for label in ("Основная навигация", "Мобильная навигация"):
                with self.subTest(path=path, navigation=label):
                    menu = self.page_fragment(response, "nav", "aria-label", label)
                    self.assertEqual(
                        self.category_links(menu),
                        [
                            self.category_url(category)
                            for category in (self.smoked, self.cold, self.hot, self.dried, self.frozen)
                        ],
                    )
                    smoking_list = re.search(
                        rf'<li[^>]*>\s*<a href="{re.escape(self.category_url(self.smoked))}"[^>]*>'
                        r'[^<]+</a>\s*<details\b([^>]*)>\s*<summary\b[^>]*>.*?</summary>'
                        r'\s*<ul\b[^>]*>(.*?)</ul>\s*</details>\s*</li>',
                        menu, re.DOTALL,
                    )
                    self.assertIsNotNone(smoking_list)
                    self.assertNotRegex(smoking_list.group(1), r"\bopen\b")
                    self.assertEqual(
                        self.category_links(smoking_list.group(2)),
                        [self.category_url(self.cold), self.category_url(self.hot)],
                    )

    def test_smoked_category_lists_own_and_child_public_products(self):
        response = self.client.get(self.category_url(self.smoked))
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [product.pk for product in response.context["products"]],
            [self.smoked_product.pk, self.cold_product.pk, self.hot_product.pk],
        )
        for child in (self.cold, self.hot):
            self.assertContains(response, f'href="{self.category_url(child)}"')
        for unavailable in (self.hidden_product, self.blocked_product):
            self.assertNotContains(response, reverse("catalog:product", args=(unavailable.slug,)))

    def test_grouped_products_keep_twelve_item_pagination_and_canonical(self):
        expected_ids = {self.smoked_product.pk, self.cold_product.pk, self.hot_product.pk}
        expected_ids.update(self.make_product(self.cold, f"extra-cold-{number:02d}").pk for number in range(11))
        path = self.category_url(self.smoked)
        first = self.client.get(path)
        second = self.client.get(path, {"page": 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.context["page_obj"].paginator.count, 14)
        first_ids = {product.pk for product in first.context["products"]}
        second_ids = {product.pk for product in second.context["products"]}
        self.assertEqual(len(first_ids), 12)
        self.assertEqual(len(second_ids), 2)
        self.assertFalse(first_ids & second_ids)
        self.assertEqual(first_ids | second_ids, expected_ids)
        self.assertContains(first, 'href="?page=2"')
        self.assertContains(second, f'<link rel="canonical" href="http://testserver{path}?page=2">')

    def test_child_category_retains_own_products_and_parent_breadcrumb(self):
        response = self.client.get(self.category_url(self.cold))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([product.pk for product in response.context["products"]], [self.cold_product.pk])
        self.assertEqual(
            response.context["breadcrumbs"],
            [{"label": self.smoked.name, "url": self.category_url(self.smoked)}, {"label": self.cold.name}],
        )

    def test_child_product_breadcrumb_includes_parent_then_child(self):
        response = self.client.get(reverse("catalog:product", args=(self.hot_product.slug,)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["breadcrumbs"],
            [
                {"label": self.smoked.name, "url": self.category_url(self.smoked)},
                {"label": self.hot.name, "url": self.category_url(self.hot)},
                {"label": self.hot_product.name},
            ],
        )

    def test_invalid_cart_weight_keeps_parent_and_child_product_breadcrumbs(self):
        response = self.client.post(
            reverse("orders:cart"),
            {"action": "add", "product_id": self.hot_product.pk, "weight": "0"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "catalog/product.html")
        self.assertEqual(
            response.context["breadcrumbs"],
            [
                {"label": self.smoked.name, "url": self.category_url(self.smoked)},
                {"label": self.hot.name, "url": self.category_url(self.hot)},
                {"label": self.hot_product.name},
            ],
        )

    def test_parent_without_direct_public_products_stays_public_and_in_sitemap(self):
        Product.objects.filter(pk=self.smoked_product.pk).update(is_published=False)
        path = self.category_url(self.smoked)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [product.pk for product in response.context["products"]],
            [self.cold_product.pk, self.hot_product.pk],
        )
        homepage = self.client.get(reverse("home"))
        assortment = self.page_fragment(homepage, "section", "id", "assortment")
        self.assertIn(path, self.category_links(assortment))
        sitemap = self.client.get(reverse("sitemap"))
        self.assertEqual(sitemap.status_code, 200)
        locations = [node.text for node in ElementTree.fromstring(sitemap.content).findall("{*}url/{*}loc")]
        self.assertIn(f"http://testserver{path}", locations)
        self.assertEqual(len(locations), len(set(locations)))

    def test_missing_parent_leaves_child_categories_accessible(self):
        self.smoked_product.delete()
        self.smoked.delete()
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        assortment = self.page_fragment(response, "section", "id", "assortment")
        links = self.category_links(assortment)
        for child, product in ((self.cold, self.cold_product), (self.hot, self.hot_product)):
            with self.subTest(child=child.slug):
                self.assertIn(self.category_url(child), links)
                child_response = self.client.get(self.category_url(child))
                self.assertEqual(child_response.status_code, 200)
                self.assertEqual([item.pk for item in child_response.context["products"]], [product.pk])
                self.assertEqual(child_response.context["breadcrumbs"], [{"label": child.name}])

    def test_child_without_public_products_is_omitted_from_parent(self):
        Product.objects.filter(category=self.hot).update(is_published=False)
        response = self.client.get(self.category_url(self.smoked))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, f'href="{self.category_url(self.hot)}"')
        self.assertContains(response, f'href="{self.category_url(self.cold)}"')
        menu = self.page_fragment(response, "nav", "aria-label", "Мобильная навигация")
        self.assertIn(self.category_url(self.cold), self.category_links(menu))
        self.assertNotIn(self.category_url(self.hot), self.category_links(menu))
        self.assertEqual(self.client.get(self.category_url(self.hot)).status_code, 404)

    def test_other_public_category_keeps_its_own_entry_and_page(self):
        other = Category.objects.create(name="Слабосолёная рыба", slug="slabosolenaya-ryba", display_order=5)
        product = self.make_product(other, "salted-fish")
        homepage = self.client.get(reverse("home"))
        assortment = self.page_fragment(homepage, "section", "id", "assortment")
        self.assertIn(self.category_url(other), self.category_links(assortment))
        response = self.client.get(self.category_url(other))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.pk for item in response.context["products"]], [product.pk])
