from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse


class StorefrontCopyTests(TransactionTestCase):
    def test_existing_category_links_show_corrected_copy_after_migration(self):
        executor = MigrationExecutor(connection)
        previous = [
            ("content", "0009_site_links") if app == "content" else (app, name)
            for app, name in executor.loader.graph.leaf_nodes()
        ]
        self.addCleanup(self.restore_latest_migrations)
        executor.migrate(previous)
        old_apps = executor.loader.project_state(previous).apps
        Category = old_apps.get_model("catalog", "Category")
        Product = old_apps.get_model("catalog", "Product")
        ContentPage = old_apps.get_model("content", "ContentPage")
        ContentSection = old_apps.get_model("content", "ContentSection")

        home, _ = ContentPage.objects.get_or_create(key="home")
        benefit, _ = ContentSection.objects.update_or_create(
            page_id=home.pk, key="hero_value_1",
            defaults={"title": "Сырье высочайшего качества"},
        )
        categories = (
            ("kopchenaya-ryba", "Копченая рыба", "Копчёная рыба"),
            ("svezhemorozhennaya-ryba", "Свежемороженная рыба", "Свежемороженая рыба"),
        )
        for slug, old_name, _ in categories:
            category = Category.objects.create(slug=slug, name=old_name)
            Product.objects.create(
                category_id=category.pk, slug=f"{slug}-product", name="Рыба",
                price_per_kg="100.00", is_published=True,
            )

        self.restore_latest_migrations()

        benefit.refresh_from_db()
        self.assertEqual(benefit.title, "Сырьё высочайшего класса")
        homepage = self.client.get(reverse("home"))
        self.assertContains(
            homepage,
            "Копчёная, вяленая и свежемороженая рыба в Калининграде. Сами коптим и вялим рыбу. "
            "Продаем в розницу и оптом. В каталоге также есть свежемороженая рыба.",
        )
        self.assertContains(homepage, "Сырьё высочайшего класса")
        self.assertContains(homepage, '<h2 id="request-steps-title">Как заказать</h2>', html=True)
        for slug, old_name, corrected_name in categories:
            with self.subTest(slug=slug):
                self.assertContains(homepage, corrected_name)
                self.assertNotContains(homepage, old_name)
                url = reverse("catalog:category", args=(slug,))
                self.assertContains(homepage, f'href="{url}"')
                category_page = self.client.get(url)
                self.assertContains(category_page, f"<h1>{corrected_name}</h1>", html=True)
                self.assertContains(category_page, reverse("catalog:product", args=(f"{slug}-product",)))

    def test_wholesale_hero_offers_assortment_and_supply_terms(self):
        response = self.client.get(reverse("inquiries:wholesale"))
        self.assertContains(
            response,
            "Подберём ассортимент и согласуем условия поставки для вашего магазина, кафе или ресторана.",
        )
        self.assertNotContains(response, "выгодные условия, которые обсудим")

    @staticmethod
    def restore_latest_migrations():
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
