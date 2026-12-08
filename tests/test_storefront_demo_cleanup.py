from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse


class StorefrontDemoCleanupTests(TransactionTestCase):
    def test_legacy_copy_is_cleaned_and_existing_editorial_content_is_preserved(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        previous = [node for node in latest if node[0] != "content"] + [("content", "0011_catalog_editorial_update")]
        self.addCleanup(self.restore_latest_migrations)
        executor.migrate(previous)
        old = executor.loader.project_state(previous).apps
        Category = old.get_model("catalog", "Category")
        Product = old.get_model("catalog", "Product")
        Image = old.get_model("catalog", "ProductImage")
        SiteSettings = old.get_model("content", "SiteSettings")

        site, _ = SiteSettings.objects.update_or_create(pk=1, defaults={
            "footer_notice": "Демонстрационная версия. В заявках используйте вымышленные контактные данные.",
        })
        smoked = Category.objects.create(
            slug="kopchenaya-ryba", name="Копчёная рыба",
            description="Примеры рыбы горячего копчения для проверки каталога.",
        )
        dried = Category.objects.create(
            slug="vyalenaya-ryba", name="Вяленая рыба", description="Описание владельца",
        )
        product = Product.objects.create(
            slug="demo-cleanup-product", name="Пеламида", category_id=smoked.pk,
            price_per_kg="100.00", is_published=True,
            seo_title="Пеламида | FishSite",
            seo_description="Рыба холодного копчения. Демонстрационный каталог FishSite; фото иллюстративное.",
        )
        image = Image.objects.create(
            product_id=product.pk, image="catalog/products/illustration.webp",
            alt_text="Демонстрационное фото: скумбрия холодного копчения",
        )
        custom_image = Image.objects.create(
            product_id=product.pk, image="catalog/products/custom.webp", alt_text="Текст владельца",
        )

        self.restore_latest_migrations()

        for instance in (site, smoked, dried, product, image, custom_image):
            instance.refresh_from_db()
        self.assertEqual(site.footer_notice, "")
        self.assertEqual(smoked.description, "Рыба и закуски горячего и холодного копчения.")
        self.assertEqual(dried.description, "Описание владельца")
        self.assertEqual(product.seo_title, "Пеламида — Калининградская рыбёшка")
        self.assertEqual(product.seo_description, "Рыба холодного копчения. Фото иллюстративное.")
        self.assertEqual(image.alt_text, "Иллюстрация: скумбрия холодного копчения")
        self.assertEqual(custom_image.alt_text, "Текст владельца")
        page = self.client.get(reverse("catalog:product", args=(product.slug,)))
        self.assertNotContains(page, "Демонстрационная версия")
        self.assertNotContains(page, "Демонстрационный каталог")
        self.assertContains(page, "Фото иллюстративное.")

    @staticmethod
    def restore_latest_migrations():
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
