"""Editorial migration preserves owner content, product identity and prices."""

import uuid

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class CatalogEditorialMigrationTests(TransactionTestCase):
    def test_known_copy_and_confirmed_sausages_update_without_overwriting_owner_data(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        previous = [node for node in latest if node[0] != "content"] + [("content", "0010_storefront_copy")]
        self.addCleanup(self.restore_latest_migrations)
        executor.migrate(previous)
        old = executor.loader.project_state(previous).apps
        Category = old.get_model("catalog", "Category")
        Product = old.get_model("catalog", "Product")
        Image = old.get_model("catalog", "ProductImage")
        ExternalProduct = old.get_model("integrations", "MoySkladProduct")

        smoked = Category.objects.create(name="Копчёная рыба", slug="kopchenaya-ryba")
        cold = Category.objects.create(name="Холодное копчение", slug="kholodnoe-kopchenie")
        dried = Category.objects.create(name="Вяленая рыба", slug="vyalenaya-ryba")
        now = timezone.now()

        def make_product(slug, name, description, **fields):
            return Product.objects.create(
                slug=slug, name=name, description=description,
                price_per_kg="321.45", price_revision=7, price_changed_at=now,
                price_source="moysklad", mapping_revision=3, is_published=True,
                **{"category_id": smoked.pk, **fields},
            )

        pelamida = make_product(
            "product-96272c7a79df11f10a80002d0008fd11", "Пеламида",
            "Пеламида холодного копчения выпотрошена и разделана без головы. У пеламиды плотная мякоть и "
            "глубокий, выраженный рыбный вкус. Холодное копчение даёт ей ещё один оттенок, который хорошо "
            "чувствуется после первого кусочка, когда во рту остаётся вкус самой рыбы. Пеламида подойдёт тем, "
            "кто выбирает для закуски плотную, мясистую рыбу и ценит в копчении именно послевкусие.",
            short_description="Пеламида холодного копчения, разделка ПБГ.",
            seo_description="Пеламида холодного копчения, разделка ПБГ. Текст владельца.",
        )
        owner_body = "Владелец обновил описание после первоначальной подготовки каталога."
        missing_target = make_product(
            "product-b597601c66fd11f10a8017cb0026551c", "Треска владельца", owner_body,
        )
        owner_category = make_product(
            "product-5d027dbb874e11f10a80053d000c11b4", "Тунец владельца", owner_body,
            category_id=dried.pk,
        )
        external = ExternalProduct.objects.create(
            account_id=uuid.UUID("10000000-0000-4000-8000-000000000001"),
            external_id=uuid.UUID("20000000-0000-4000-8000-000000000001"), product_id=pelamida.pk,
            name="Учётное имя ПБГ", last_checked_price="321.45", price_checked_at=now,
        )
        external_before = ExternalProduct.objects.filter(pk=external.pk).values().get()

        sausage_data = (
            (
                "product-f570fe8dd69611f10a8018b400463392", "Острые колбаски гриль",
                "Острота и аромат горячего копчения — две главные черты этих колбасок гриль. Копчёная нота "
                "заметна с первого кусочка, а острота ощущается и после него, добавляя тепла послевкусию. "
                "Даже в небольшой порции оба оттенка остаются различимыми. Такие колбаски хороши для "
                "любителей острых закусок и как самостоятельное блюдо, если к ужину хочется чего-то поострее.",
                "Острые колбаски гриль горячего копчения.", "Колбаски гриль «с халапенью»",
                "Рыбные колбаски горячего копчения с халапенью.",
            ),
            (
                "product-1efdc863d69711f10a80131500478c0c", "Колбаски гриль с грибами",
                "У колбасок гриль с грибами вкус строится на сочетании грибной ноты и аромата горячего копчения. "
                "Грибной оттенок хорошо заметен в небольшом кусочке и остаётся во вкусе рядом с копчёным. "
                "Аромат копчения дополняет грибное послевкусие и добавляет ему глубины. Такие колбаски подойдут "
                "на домашний ужин с простым гарниром, на фоне которого грибная нота останется заметной.",
                "Колбаски гриль с грибами горячего копчения.", "Рыбные колбаски гриль с грибами",
                "Рыбные колбаски горячего копчения с грибами.",
            ),
            (
                "product-9df816cfe01111f10a801d5500259a54", "Колбаски гриль с томатами",
                "Колбаски гриль с томатами сочетают томатный оттенок и аромат горячего копчения. Вкус томатов "
                "остаётся различимым рядом с дымной нотой, поэтому даже небольшая порция даёт почувствовать оба "
                "оттенка. С простым гарниром это сочетание особенно заметно, а сами колбаски легко становятся "
                "главным блюдом. Они пригодятся для быстрого ужина с выразительным копчёным и томатным вкусом.",
                "Колбаски гриль с томатами горячего копчения.", "Рыбные колбаски гриль с томатами",
                "Рыбные колбаски горячего копчения с томатами.",
            ),
        )
        sausages = []
        for slug, old_name, description, short_description, new_name, new_short_description in sausage_data:
            sausage = make_product(slug, old_name, description, short_description=short_description)
            photo = Image.objects.create(product_id=sausage.pk, image=f"catalog/products/{slug}.webp", alt_text=old_name)
            custom_photo = Image.objects.create(
                product_id=sausage.pk, image=f"catalog/products/{slug}-owner.webp", alt_text="Подпись владельца",
            )
            sausages.append((sausage, photo, custom_photo, new_name, new_short_description))

        preserved_fields = (
            "pk", "slug", "price_per_kg", "price_revision", "price_changed_at", "price_source",
            "price_changed_by_id", "mapping_revision", "is_published", "homepage_bestseller",
        )
        before = list(Product.objects.order_by("pk").values(*preserved_fields))
        self.restore_latest_migrations()

        self.assertEqual(list(Product.objects.order_by("pk").values(*preserved_fields)), before)
        self.assertEqual(ExternalProduct.objects.filter(pk=external.pk).values().get(), external_before)
        self.assertEqual(Category.objects.count(), 3)
        pelamida.refresh_from_db()
        self.assertEqual(pelamida.category_id, cold.pk)
        self.assertEqual(pelamida.description, "У пеламиды плотная мякоть и выраженный рыбный вкус с дымной нотой.")
        self.assertEqual(pelamida.short_description, "Пеламида холодного копчения, потрошёная, без головы.")
        self.assertEqual(
            pelamida.seo_description,
            "Пеламида холодного копчения, потрошёная, без головы. Текст владельца.",
        )
        for product, expected_category in ((missing_target, smoked), (owner_category, dried)):
            product.refresh_from_db()
            self.assertEqual(product.description, owner_body)
            self.assertEqual(product.category_id, expected_category.pk)
        for sausage, photo, custom_photo, new_name, new_short_description in sausages:
            with self.subTest(slug=sausage.slug):
                sausage.refresh_from_db()
                photo.refresh_from_db()
                custom_photo.refresh_from_db()
                self.assertEqual(sausage.name, new_name)
                self.assertEqual(sausage.short_description, new_short_description)
                self.assertEqual(
                    sausage.description,
                    "В основу входят кусочки филе форели, филе горбуши, фарш минтая, пеламида и скумбрия.",
                )
                self.assertEqual(photo.alt_text, new_name)
                self.assertEqual(photo.image.name, f"catalog/products/{sausage.slug}.webp")
                self.assertEqual(custom_photo.alt_text, "Подпись владельца")

    @staticmethod
    def restore_latest_migrations():
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
