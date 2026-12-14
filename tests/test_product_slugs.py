"""Model URLs and opt-in transition of old imported storefront addresses."""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from PIL import Image

from catalog.admin import ProductAdminForm
from catalog.management.commands.seed_demo_catalog import CATALOG
from catalog.models import Category, Product, ProductQuerySet
from catalog.product_slugs import previous_url_hash
from integrations.models import MoySkladProduct
from integrations.moysklad.catalog_sync import create_product_from_candidate, upsert_product
from integrations.moysklad.size_variants import CONSOLIDATED_SIZES
from tests.moysklad_helpers import ACCOUNT_ID, MOYSKLAD_TEST_CONFIG, product_payload


def path(slug):
    return reverse("catalog:product", kwargs={"slug": slug})


@override_settings(MOYSKLAD=MOYSKLAD_TEST_CONFIG)
class ProductSlugTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Рыба", slug="fish")

    def make_product(self, name="Филе сельди по-датски", **kwargs):
        return Product.objects.create(
            name=name, category=self.category, price_per_kg="100.00",
            is_published=kwargs.pop("is_published", True), **kwargs,
        )

    def imported(self, name="Копчёная треска", **kwargs):
        external_id = kwargs.pop("external_id", None) or uuid4()
        old = kwargs.pop("slug", f"product-{external_id.hex}")
        product = self.make_product(name, **kwargs)
        # Reproduce an existing row written by the old importer.
        Product.objects.filter(pk=product.pk).update(slug=old)
        product.refresh_from_db()
        MoySkladProduct.objects.create(account_id=ACCOUNT_ID, external_id=external_id, product=product)
        return product

    def transition(self, apply=True):
        output = StringIO()
        call_command("shorten_product_slugs", apply=apply, stdout=output)
        return output.getvalue()

    def test_creation_uses_only_the_name_and_keeps_urls_stable(self):
        product = self.make_product()
        self.assertEqual(product.slug, "file-seldi-po-datski")
        self.assertEqual(product.get_absolute_url(), path(product.slug))
        self.assertEqual(self.make_product().slug, "file-seldi-po-datski-2")
        self.assertEqual(self.make_product(slug="special").slug, "file-seldi-po-datski-3")
        product.name = "Другое название"
        product.save(update_fields=["name"])
        product.refresh_from_db()
        self.assertEqual(product.slug, "file-seldi-po-datski")
        self.assertLessEqual(len(self.make_product("Щ" * 180).slug), Product._meta.get_field("slug").max_length)

    def test_uuid_removed_from_names_and_cannot_be_passed_as_a_slug(self):
        uid = uuid4()
        for index, value in enumerate((uid.hex, str(uid).upper()), start=1):
            product = self.make_product(f"Рыба{value} {index}", slug=f"product-{value}")
            self.assertEqual(product.slug, f"ryba-{index}")
            product.slug = f"manually-forged-{value}"
            product.save(update_fields=["slug"])
            product.refresh_from_db()
            self.assertEqual(product.slug, f"ryba-{index}")
        for name in (uid.hex, str(uid), "!!!"):
            with self.assertRaises(ValidationError):
                self.make_product(name)

    def test_admin_ignores_posted_address_and_validates_the_name(self):
        data = {
            "name": "Форель", "slug": f"product-{uuid4().hex}", "category": self.category.pk,
            "price_per_kg": "100", "display_order": "0",
        }
        form = ProductAdminForm(data=data)
        self.assertNotIn("slug", form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().slug, "forel")
        self.assertIn("name", ProductAdminForm(data={**data, "name": "!!!"}).errors)

    def test_drafts_imported_from_moysklad_use_the_same_model_rule(self):
        actor = Mock(is_active=True, is_staff=True)
        actor.has_perm.return_value = True
        self.make_product("Филе судака")
        source = upsert_product(product_payload(name="Филе судака"))
        draft = create_product_from_candidate(
            external_product_id=source.external_id, category_id=self.category.pk, actor=actor,
        )
        self.assertEqual(draft.slug, "file-sudaka-2")
        self.assertFalse(draft.is_published)
        self.assertEqual(draft.moysklad_product.external_id, source.external_id)
        upsert_product(product_payload(source.external_id, name="Другое учётное имя"))
        draft.refresh_from_db()
        self.assertEqual((draft.name, draft.slug), ("Филе судака", "file-sudaka-2"))

    def test_demo_seed_can_be_repeated_with_both_old_and_new_product_addresses(self):
        category = Category.objects.create(name=CATALOG[0]["name"], slug=CATALOG[0]["slug"])
        name, legacy, *_ = CATALOG[0]["products"][0]
        old = Product.objects.create(name=name, category=category, price_per_kg="100")
        Product.objects.filter(pk=old.pk).update(slug=legacy)
        products = [item for section in CATALOG for item in section["products"]]
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            directory = Path(root) / "catalog" / "products"
            directory.mkdir(parents=True)
            with Image.new("RGB", (16, 16)) as photo:
                for item in products:
                    photo.save(directory / item[-1])
            for _ in range(2):
                call_command("seed_demo_catalog", stdout=StringIO())
                self.assertEqual(Product.objects.count(), len(products))
                self.assertTrue(Product.objects.filter(pk=old.pk, slug=legacy).exists())
                self.assertTrue(Product.objects.filter(slug="skumbriya-goryachego-kopcheniya").exists())

    def test_move_random_import_preserves_other_fields_and_all_public_links(self):
        product = self.imported()
        row = Product.objects.filter(pk=product.pk)
        old = product.slug
        before = row.values().get()
        preview = self.transition(apply=False)
        self.assertIn("-> kopchenaya-treska", preview)
        self.assertNotIn(old, preview)
        self.assertEqual(row.values().get(), before)
        self.assertEqual(self.client.get(path(old)).status_code, 200)
        self.assertIn("Изменено: 1.", self.transition())
        self.assertIn("Изменено: 0.", self.transition())
        product.refresh_from_db()
        self.assertEqual(row.values().get(), {**before, "slug": "kopchenaya-treska", "previous_url_hash": previous_url_hash(old)})
        url = product.get_absolute_url()
        self.assertEqual(self.client.post(path(old)).status_code, 404)
        self.assertEqual(self.client.get(path("fake-" + old)).status_code, 404)
        for method in (self.client.get, self.client.head):
            self.assertRedirects(method(path(old) + "?next=//invalid.example"), url, status_code=301)
        response = self.client.get(url + "?ref=test", secure=True)
        self.assertContains(response, f'<link rel="canonical" href="https://testserver{url}">')
        category = self.client.get(reverse("catalog:category", args=(self.category.slug,)), secure=True)
        self.assertContains(category, f'href="{url}"')
        self.assertContains(category, f'"url": "https://testserver{url}"')
        sitemap = self.client.get(reverse("sitemap"), secure=True)
        self.assertContains(sitemap, f"https://testserver{url}")
        for page in (response, category, sitemap):
            self.assertNotContains(page, old)

    def test_same_name_in_batch_and_existing_draft_are_reserved(self):
        self.make_product("Копчёная треска", is_published=False)
        first = self.imported()
        second = self.imported()
        preview = self.transition(apply=False)
        self.assertIn(f"{first.pk} {first.name} -> kopchenaya-treska-2", preview)
        self.assertIn(f"{second.pk} {second.name} -> kopchenaya-treska-3", preview)
        self.transition()
        self.assertEqual(list(Product.objects.published().order_by("pk").values_list("slug", flat=True)),
                         ["kopchenaya-treska-2", "kopchenaya-treska-3"])

    def test_hidden_and_blocked_cards_also_move_without_becoming_public(self):
        a, b = uuid4(), uuid4()
        hidden = self.imported("Тунец", is_published=False, external_id=a, slug=f"12-{a.hex}-1")
        blocked = self.imported("Окунь", integration_block_reason="archived", external_id=b, slug=f"size-{b}-old")
        ordinary = self.make_product("Речная форель")
        self.assertIn("Изменено: 2.", self.transition())
        for product, expected in ((hidden, "tunets"), (blocked, "okun")):
            old_url = product.get_absolute_url()
            product.refresh_from_db()
            self.assertEqual(product.slug, expected)
            self.assertEqual(self.client.get(old_url).status_code, 404)
            self.assertEqual(self.client.get(product.get_absolute_url()).status_code, 404)
            self.assertNotContains(self.client.get(reverse("sitemap")), product.get_absolute_url())
            Product.objects.filter(pk=product.pk).update(is_published=True, integration_block_reason="")
            self.assertRedirects(self.client.get(old_url), product.get_absolute_url(), status_code=301)
        ordinary.refresh_from_db()
        self.assertEqual(ordinary.slug, "rechnaya-forel")
        self.assertIsNone(ordinary.previous_url_hash)

    def test_legacy_address_belongs_to_the_product_even_if_exchange_is_off(self):
        product = self.imported()
        old = product.get_absolute_url()
        self.transition()
        with override_settings(MOYSKLAD={}):
            self.assertRedirects(self.client.get(old), path("kopchenaya-treska"), status_code=301)
        product.refresh_from_db()
        self.assertRedirects(self.client.get(old), product.get_absolute_url(), status_code=301)
        row = Product.objects.filter(pk=product.pk)
        for changes in ({"is_published": False}, {"is_published": True, "integration_block_reason": "archived"}):
            row.update(**changes)
            self.assertEqual(self.client.get(old).status_code, 404)

    def test_old_form_cannot_restore_an_import_address_or_let_another_product_claim_it(self):
        stale = self.imported()
        old = stale.slug
        self.transition()
        stale.description = "Добавлено позже"
        stale.save()
        stale.refresh_from_db()
        self.assertEqual((stale.slug, stale.previous_url_hash), ("kopchenaya-treska", previous_url_hash(old)))
        self.assertNotEqual(self.make_product(slug=old).slug, old)
        self.assertRedirects(self.client.get(path(old)), stale.get_absolute_url(), status_code=301)

    def test_all_merged_sizes_redirect_directly_to_the_current_product(self):
        cards = {uid: self.imported(external_id=uid) for uid in set(CONSOLIDATED_SIZES.values())}
        variants = {
            uid: self.imported(external_id=uid, is_published=False) for uid in CONSOLIDATED_SIZES
        }
        self.transition()
        for card in cards.values():
            card.refresh_from_db()
        for uid, main in CONSOLIDATED_SIZES.items():
            old = variants[uid].get_absolute_url()
            for method in (self.client.get, self.client.head):
                self.assertRedirects(method(old), cards[main].get_absolute_url(), status_code=301)
            self.assertEqual(self.client.post(old).status_code, 404)
            variants[uid].refresh_from_db()
            self.assertEqual(self.client.get(variants[uid].get_absolute_url()).status_code, 404)
            Product.objects.filter(pk=variants[uid].pk).update(is_published=True)
            self.assertRedirects(self.client.get(old), variants[uid].get_absolute_url(), status_code=301)

    def test_wrong_mapping_stops_the_whole_plan(self):
        first = self.imported()
        second = self.imported()
        source = MoySkladProduct.objects.filter(product=second)
        for changes in ({"account_id": uuid4()}, {"account_id": ACCOUNT_ID, "entity_type": "variant"},
                        {"entity_type": "product", "archived": True}, {"archived": False, "external_id": uuid4()}):
            source.update(**changes)
            for apply in (False, True):
                with self.assertRaisesMessage(CommandError, "не соответствует"):
                    self.transition(apply=apply)
            self.assertCountEqual(Product.objects.values_list("slug", flat=True), [first.slug, second.slug])

    def test_database_collision_during_second_write_rolls_back_first_write(self):
        first = self.imported()
        second = self.imported()
        update = ProductQuerySet.update

        def concurrent_collision(queryset, **fields):
            if fields["previous_url_hash"] == previous_url_hash(second.slug):
                raise IntegrityError
            return update(queryset, **fields)

        with patch.object(ProductQuerySet, "update", concurrent_collision), self.assertRaises(CommandError):
            self.transition()
        self.assertCountEqual(Product.objects.values_list("slug", flat=True), [first.slug, second.slug])
        self.assertFalse(Product.objects.exclude(previous_url_hash=None).exists())


class ConcurrentProductSlugTests(TransactionTestCase):
    def test_equal_names_in_parallel_get_distinct_slugs(self):
        category = Category.objects.create(name="Рыба", slug="fish")
        barrier = Barrier(2, timeout=10)
        suggest = Product.suggest_slug

        def simultaneous_suggestion(product, taken):
            slug = suggest(product, taken)
            if slug == "forel":
                barrier.wait()
            return slug

        def create_product():
            try:
                return Product.objects.create(name="Форель", category_id=category.pk, price_per_kg="100").slug
            finally:
                connections.close_all()

        with patch.object(Product, "suggest_slug", simultaneous_suggestion), ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(create_product) for _ in range(2)]
            self.assertCountEqual([job.result(timeout=15) for job in jobs], ["forel", "forel-2"])
