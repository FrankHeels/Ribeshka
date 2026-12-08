"""Card images are lightweight, replaceable and compatible with stored photos."""

import hashlib
from html.parser import HTMLParser
from io import BytesIO, StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageCms

from catalog.models import Category, Product, ProductImage


class CardImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_card = False
        self.images = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article":
            self.in_card = "product-card" in attrs.get("class", "").split()
        if tag == "img" and self.in_card:
            self.images.append(attrs)

    def handle_endtag(self, tag):
        if tag == "article":
            self.in_card = False


class CardImageTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media_root = Path(media.name)
        settings = override_settings(MEDIA_ROOT=media.name, MEDIA_URL="/media/")
        settings.enable()
        self.addCleanup(settings.disable)
        self.category = Category.objects.create(name="Рыба", slug="test-fish")

    @staticmethod
    def image_bytes(image_format="JPEG", size=(1600, 1200), color="navy"):
        with BytesIO() as data, Image.new("RGB", size, color) as image:
            image.save(data, format=image_format)
            return data.getvalue()

    def make_photo(self, slug="fish", image_format="JPEG", size=(1600, 1200), legacy=True):
        product = Product.objects.create(
            category=self.category,
            slug=slug,
            name=slug,
            price_per_kg="100.00",
            is_published=True,
        )
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        original = self.image_bytes(image_format, size)
        photo = ProductImage(product=product, alt_text=slug, is_primary=True)
        if legacy:
            photo.image.save(f"{slug}.{extension}", ContentFile(original), save=False)
            ProductImage.objects.bulk_create([photo])
        else:
            photo.image = SimpleUploadedFile(
                f"{slug}.{extension}", original, content_type=f"image/{extension}",
            )
            photo.save()
        return photo

    def card_image(self, photo):
        response = self.client.get(reverse("catalog:category", args=(self.category.slug,)))
        self.assertEqual(response.status_code, 200)
        parser = CardImageParser()
        parser.feed(response.content.decode())
        images = [image for image in parser.images if image.get("alt") == photo.alt_text]
        self.assertEqual(len(images), 1)
        return images[0]

    def media_path(self, url):
        path = unquote(urlsplit(url).path)
        self.assertTrue(path.startswith("/media/"))
        return self.media_root / path.removeprefix("/media/")

    def card_variants(self, image_attrs):
        self.assertIn("srcset", image_attrs)
        self.assertTrue(image_attrs.get("sizes"))
        variants = []
        for candidate in image_attrs["srcset"].split(","):
            url, descriptor = candidate.strip().split()
            self.assertRegex(descriptor, r"^[1-9][0-9]*w$")
            self.assertRegex(url, r"^/media/catalog/card-images/[0-9a-f]{64}\.webp$")
            width = int(descriptor[:-1])
            path = self.media_path(url)
            data = path.read_bytes()
            self.assertEqual(path.stem, hashlib.sha256(data).hexdigest())
            with Image.open(path) as variant:
                self.assertEqual(variant.format, "WEBP")
                self.assertEqual(variant.width, width)
            variants.append((url, width))
        widths = [width for _url, width in variants]
        self.assertEqual(widths, sorted(set(widths)))
        self.assertIn(image_attrs["src"], [url for url, _width in variants])
        return variants

    def prepare_images(self):
        call_command("prepare_card_images", stdout=StringIO())

    def test_existing_photo_uses_original_until_variants_are_prepared(self):
        photo = self.make_photo()

        image = self.card_image(photo)

        self.assertEqual(image["src"], photo.image.url)
        self.assertNotIn("srcset", image)

    def test_backfill_prepares_responsive_webp_for_stored_image_formats(self):
        photos = [
            self.make_photo(slug=image_format.lower(), image_format=image_format)
            for image_format in ("JPEG", "PNG", "WEBP")
        ]

        self.prepare_images()

        for photo in photos:
            with self.subTest(format=photo.product.slug):
                variants = self.card_variants(self.card_image(photo))
                self.assertGreaterEqual(len(variants), 2)
                self.assertLess(self.media_path(variants[0][0]).stat().st_size, photo.image.size)
                self.assertLessEqual(max(width for _url, width in variants), 1600)
                self.assertEqual(Path(photo.image.path).read_bytes(), self.image_bytes(
                    {"jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[photo.product.slug],
                ))

    def test_product_gallery_keeps_original_after_card_backfill(self):
        photo = self.make_photo()
        self.prepare_images()

        response = self.client.get(reverse("catalog:product", args=(photo.product.slug,)))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'<img src="{photo.image.url}"')
        self.assertContains(response, f'<a href="{photo.image.url}"')

    def test_new_photo_upload_prepares_card_variants_without_backfill(self):
        photo = self.make_photo(legacy=False)

        self.card_variants(self.card_image(photo))

    def test_replacement_upload_changes_card_urls_and_preserves_old_files(self):
        photo = self.make_photo(legacy=False)
        previous_variants = self.card_variants(self.card_image(photo))
        previous_data = {
            url: self.media_path(url).read_bytes() for url, _width in previous_variants
        }
        photo.image = SimpleUploadedFile(
            "replacement.jpg", self.image_bytes(color="orange"), content_type="image/jpeg",
        )

        photo.save()

        new_variants = self.card_variants(self.card_image(photo))
        self.assertTrue(set(previous_data).isdisjoint(url for url, _width in new_variants))
        for url, data in previous_data.items():
            self.assertEqual(self.media_path(url).read_bytes(), data)

    def test_repeated_backfill_keeps_card_urls_bytes_and_file_count(self):
        photo = self.make_photo()
        self.prepare_images()
        before_attrs = self.card_image(photo)
        self.card_variants(before_attrs)
        before_files = {
            str(path.relative_to(self.media_root)): path.read_bytes()
            for path in self.media_root.rglob("*") if path.is_file()
        }

        self.prepare_images()

        self.assertEqual(self.card_image(photo), before_attrs)
        self.assertEqual(
            {str(path.relative_to(self.media_root)): path.read_bytes()
             for path in self.media_root.rglob("*") if path.is_file()},
            before_files,
        )

    def test_small_original_is_not_upscaled(self):
        photo = self.make_photo(size=(120, 90))

        self.prepare_images()

        for url, width in self.card_variants(self.card_image(photo)):
            self.assertLessEqual(width, 120)
            with Image.open(self.media_path(url)) as variant:
                self.assertLessEqual(variant.height, 90)

    def test_replaced_bytes_at_original_path_fall_back_until_prepared_again(self):
        photo = self.make_photo()
        self.prepare_images()
        previous_variants = self.card_variants(self.card_image(photo))
        previous_data = {
            url: self.media_path(url).read_bytes() for url, _width in previous_variants
        }
        source = Path(photo.image.path)
        previous_stat = source.stat()
        source.write_bytes(self.image_bytes(color="orange"))
        os.utime(source, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns + 1_000_000_000))

        image = self.card_image(photo)

        self.assertEqual(image["src"], photo.image.url)
        self.assertNotIn("srcset", image)
        self.prepare_images()
        new_variants = self.card_variants(self.card_image(photo))
        self.assertTrue(set(previous_data).isdisjoint(url for url, _width in new_variants))
        for url, data in previous_data.items():
            self.assertEqual(self.media_path(url).read_bytes(), data)

    def test_missing_variant_is_omitted_until_backfill_restores_same_bytes(self):
        photo = self.make_photo()
        self.prepare_images()
        previous_attrs = self.card_image(photo)
        previous_variants = self.card_variants(previous_attrs)
        missing_url, _width = previous_variants[0]
        missing_path = self.media_path(missing_url)
        previous_bytes = missing_path.read_bytes()
        missing_path.unlink()

        image = self.card_image(photo)

        self.assertNotIn(missing_url, image.get("srcset", ""))
        self.assertTrue(self.media_path(image["src"]).is_file())
        if "srcset" in image:
            self.card_variants(image)
        self.prepare_images()
        self.assertEqual(self.card_image(photo), previous_attrs)
        self.assertEqual(missing_path.read_bytes(), previous_bytes)

    def test_profiled_cmyk_photo_uses_original_for_upload_and_backfill(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        with BytesIO() as data, Image.new("CMYK", (1600, 1200), (0, 128, 200, 30)) as source:
            source.save(data, format="JPEG", icc_profile=profile)
            original = data.getvalue()

        for preparation in ("upload", "backfill"):
            with self.subTest(preparation=preparation):
                photo = self.make_photo(slug=f"cmyk-{preparation}")
                if preparation == "upload":
                    photo.image = SimpleUploadedFile(
                        "profiled-cmyk.jpg", original, content_type="image/jpeg",
                    )
                    photo.save()
                else:
                    Path(photo.image.path).write_bytes(original)
                    self.prepare_images()

                image = self.card_image(photo)

                self.assertEqual(image["src"], photo.image.url)
                self.assertNotIn("srcset", image)
                self.assertEqual(Path(photo.image.path).read_bytes(), original)
