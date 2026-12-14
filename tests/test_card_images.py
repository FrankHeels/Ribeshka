"""Card images are lightweight, replaceable and compatible with stored photos."""

import hashlib
from html.parser import HTMLParser
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageCms, ImageOps

from catalog.models import Category, Product, ProductImage


class CardImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_card = False
        self.images = []
        self.all_images = []
        self.picture_sources = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article":
            self.in_card = "product-card" in attrs.get("class", "").split()
        if tag == "picture":
            self.picture_sources = []
        if tag == "source" and self.picture_sources is not None:
            self.picture_sources.append(attrs)
        if tag == "img":
            if self.picture_sources is not None:
                attrs["picture_sources"] = self.picture_sources
            self.all_images.append(attrs)
            if self.in_card:
                self.images.append(attrs)

    def handle_endtag(self, tag):
        if tag == "picture":
            self.picture_sources = None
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

    def page_images(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        parser = CardImageParser()
        parser.feed(response.content.decode())
        return parser.all_images

    def gallery_image(self, photo):
        images = self.page_images(reverse("catalog:product", args=(photo.product.slug,)))
        return next(img for img in images if img.get("src") == photo.image.url)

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

    def test_gallery_serves_uncropped_smaller_images_and_the_original(self):
        photo = self.make_photo(size=(960, 1200), legacy=False)
        image = self.gallery_image(photo)
        self.assertEqual(image.get("fetchpriority"), "high")
        self.assertNotEqual(image.get("loading"), "lazy")
        self.assertIn("100vw", image["sizes"])
        variants = [item.split() for item in image["srcset"].split(",")]
        self.assertEqual(variants[-1], [photo.image.url, "960w"])
        self.assertEqual([width for _, width in variants[:-1]], ["240w", "480w", "768w"])
        for url, descriptor in variants[:-1]:
            path = self.media_path(url)
            self.assertEqual(path.stem, hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertLess(path.stat().st_size, photo.image.size)
            with Image.open(path) as preview:
                self.assertEqual(preview.format, "WEBP")
                self.assertEqual(preview.width, int(descriptor[:-1]))
                self.assertEqual(preview.width * 5, preview.height * 4)
        home_images = self.page_images(reverse("home"))
        sample = next(img for img in home_images if img.get("src") == photo.image.url)
        self.assertEqual(sample["srcset"], image["srcset"])
        self.assertEqual(sample["loading"], "lazy")
        self.assertIn("104px", sample["sizes"])

    def test_existing_v2_index_gains_only_the_missing_card_size(self):
        photo = self.make_photo(legacy=False)
        index_path, = (self.media_root / "catalog/card-image-index").glob("*.json")
        old = json.loads(index_path.read_text())
        old["version"] = 2
        for item in old["variants"]:
            if item["width"] == 768:
                (self.media_root / item["name"]).unlink()
        old["variants"] = [item for item in old["variants"] if item["width"] != 768]
        index_path.write_text(json.dumps(old))
        before = self.card_variants(self.card_image(photo))
        self.assertEqual([width for _, width in before], [320, 480, 640, 800, 960])
        self.assertEqual(json.loads(index_path.read_text()), old)
        gallery = self.gallery_image(photo)

        with patch("catalog.card_images.ImageOps.fit", wraps=ImageOps.fit) as fit:
            self.prepare_images()
            fit.assert_called_once()
            self.assertEqual(fit.call_args.args[1], (768, 576))

        after = self.card_variants(self.card_image(photo))
        self.assertEqual([width for _, width in after], [320, 480, 640, 768, 800, 960])
        self.assertEqual([item for item in after if item[1] != 768], before)
        self.assertEqual(self.gallery_image(photo), gallery)
        self.assertEqual(json.loads(index_path.read_text())["version"], 2)

    def test_missing_mobile_card_falls_back_and_repairs_only_that_file(self):
        photo = self.make_photo(legacy=False)
        before = self.card_image(photo)
        variants = {width: url for url, width in self.card_variants(before)}
        self.assertIn(768, variants)
        missing = self.media_path(variants[768])
        with Image.open(missing) as image:
            self.assertEqual(image.size, (768, 576))
        missing.unlink()
        self.assertEqual(self.card_image(photo)["src"], photo.image.url)
        self.assertFalse(missing.exists())
        with patch("catalog.card_images.ImageOps.fit", wraps=ImageOps.fit) as fit:
            self.prepare_images()
            fit.assert_called_once()
        self.assertEqual(self.card_image(photo), before)
        self.assertTrue(missing.is_file())

    def test_card_widths_respect_crop_height_and_skip_complete_indexes(self):
        for height, expected in ((575, 764), (576, 768), (577, 768)):
            with self.subTest(height=height):
                photo = self.make_photo(slug=f"fish-{height}", size=(1200, height), legacy=False)
                variants = self.card_variants(self.card_image(photo))
                self.assertEqual([width for _, width in variants], [320, 480, 640, expected])
        with patch("catalog.card_images.Image.open") as image_open:
            self.prepare_images()
            image_open.assert_not_called()

    def test_backfill_upgrades_legacy_index_and_repairs_only_missing_gallery_files(self):
        photo = self.make_photo(legacy=False)
        index_path, = (self.media_root / "catalog/card-image-index").glob("*.json")
        index = json.loads(index_path.read_text())
        legacy = {key: index[key] for key in ("version", "source", "variants")}
        index_path.write_text(json.dumps(legacy))
        card = self.card_image(photo)
        self.assertIn("srcset", card)
        self.assertNotIn("srcset", self.gallery_image(photo))
        self.prepare_images()
        image = self.gallery_image(photo)
        self.assertEqual((image["width"], image["height"]), ("1600", "1200"))
        path = self.media_path(image["srcset"].split()[0])
        path.unlink()
        self.assertNotIn("srcset", self.gallery_image(photo))
        self.assertFalse(path.exists())
        self.assertEqual(self.card_image(photo), card)
        self.prepare_images()
        self.assertEqual(self.gallery_image(photo), image)
        self.assertTrue(path.is_file())
        self.assertEqual(self.card_image(photo), card)

    def test_gallery_does_not_upscale_or_publish_stale_variants(self):
        photo = self.make_photo(size=(210, 230), legacy=False)
        image = self.gallery_image(photo)
        self.assertNotIn("srcset", image)
        self.assertEqual((image["width"], image["height"]), ("210", "230"))
        path = Path(photo.image.path)
        path.write_bytes(self.image_bytes(size=(900, 600)))
        self.prepare_images()
        self.assertIn("srcset", self.gallery_image(photo))
        path.write_bytes(self.image_bytes(size=(500, 300)))
        self.assertNotIn("srcset", self.gallery_image(photo))

    def test_gallery_uses_display_dimensions_for_rotated_originals(self):
        photo = self.make_photo()
        orientation = Image.Exif()
        orientation[274] = 6
        with Image.new("RGB", (1200, 960), "navy") as image:
            image.save(photo.image.path, format="JPEG", exif=orientation)
        self.prepare_images()
        attrs = self.gallery_image(photo)
        self.assertEqual((attrs["width"], attrs["height"]), ("960", "1200"))
        self.assertTrue(attrs["srcset"].endswith(f"{photo.image.url} 960w"))
        with Image.open(self.media_path(attrs["srcset"].split()[0])) as preview:
            self.assertEqual(preview.size, (240, 300))

    def test_bad_gallery_entry_does_not_expose_other_files_or_break_card_previews(self):
        photo = self.make_photo(legacy=False)
        card = self.card_image(photo)
        index_path, = (self.media_root / "catalog/card-image-index").glob("*.json")
        index = json.loads(index_path.read_text())
        index["gallery"]["variants"][0]["name"] = "catalog/card-images/../products/other.jpg"
        index_path.write_text(json.dumps(index))
        self.assertNotIn("srcset", self.gallery_image(photo))
        self.assertEqual(self.card_image(photo), card)
        self.prepare_images()
        self.assertIn("srcset", self.gallery_image(photo))

    def test_category_prioritizes_only_the_first_card(self):
        first = self.make_photo(slug="fish-a", legacy=False)
        second = self.make_photo(slug="fish-b", legacy=False)
        first_image = self.card_image(first)
        self.assertNotEqual(first_image.get("loading"), "lazy")
        self.assertEqual(first_image.get("fetchpriority"), "high")
        self.assertFalse(first_image["sizes"].startswith("auto"))
        second_image = self.card_image(second)
        self.assertEqual(second_image["loading"], "lazy")
        self.assertNotIn("fetchpriority", second_image)
        self.assertTrue(second_image["sizes"].startswith("auto"))

    def test_responsive_still_life_prioritizes_only_the_first_screen(self):
        for name, count in (("home", 1), ("content:delivery", 1), ("content:fish_guide", 1),
                            ("content:about", 2), ("content:contacts", 1), ("inquiries:wholesale", 1)):
            with self.subTest(page=name):
                photos = [img for img in self.page_images(reverse(name))
                          if img.get("src", "").endswith("/seafood-table.webp")]
                self.assertEqual(len(photos), count)
                self.assertEqual(photos[0].get("fetchpriority"), "high")
                self.assertNotEqual(photos[0].get("loading"), "lazy")
                for position, img in enumerate(photos):
                    self.assertTrue(img["sizes"])
                    candidates = [entry.split() for entry in img["srcset"].split(",")]
                    self.assertEqual(
                        [descriptor for _, descriptor in candidates],
                        ["672w", "828w", "960w", "1200w", "1320w", "1536w"],
                    )
                    if position == 0 and name != "content:fish_guide":
                        source, = img["picture_sources"]
                        self.assertEqual(source["media"], "(max-width: 480px)")
                        self.assertEqual(source["sizes"], "100vw")
                        self.assertEqual(
                            [entry.split() for entry in source["srcset"].split(",")],
                            candidates[:2],
                        )
                    else:
                        self.assertNotIn("picture_sources", img)
                    for url, descriptor in candidates:
                        path = Path(__file__).resolve().parents[1] / url.lstrip("/")
                        with Image.open(path) as variant:
                            self.assertEqual(variant.width, int(descriptor[:-1]))
                            self.assertEqual(variant.height * 3, variant.width * 2)
                if count > 1:
                    self.assertEqual(photos[1]["loading"], "lazy")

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
