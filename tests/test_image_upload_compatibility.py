"""Small in-memory upload checks for Django and Pillow dependency updates.

Run .venv/bin/python manage.py test tests.test_image_upload_compatibility
--settings=fishsite.settings_test --noinput. SimpleTestCase forbids database
queries; these fixtures use neither media storage nor external services.
"""

from io import BytesIO

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from catalog.validators import validate_site_image


def image_upload(image_format, extension, size=(2, 2)):
    with BytesIO() as data, Image.new("RGB", size, "blue") as image:
        image.save(data, format=image_format)
        return SimpleUploadedFile(
            f"fixture.{extension}", data.getvalue(), content_type=f"image/{image_format.lower()}"
        )


class ImageUploadCompatibilityTests(SimpleTestCase):
    def test_supported_formats_pass_framework_and_site_validation(self):
        for image_format, extension in (("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")):
            with self.subTest(image_format=image_format):
                upload = forms.ImageField().clean(image_upload(image_format, extension))

                self.assertEqual(upload.image.format, image_format)
                self.assertIsNone(validate_site_image(upload))

    def test_valid_gif_passes_framework_but_site_rejects_its_format(self):
        upload = forms.ImageField().clean(image_upload("GIF", "gif"))

        self.assertEqual(upload.image.format, "GIF")
        with self.assertRaisesMessage(ValidationError, "Разрешены изображения JPEG, PNG и WebP."):
            validate_site_image(upload)

    def test_malformed_jpeg_is_rejected_by_framework_and_site(self):
        validators = (forms.ImageField().clean, validate_site_image)
        for validator in validators:
            with self.subTest(validator=validator.__name__):
                upload = SimpleUploadedFile("invalid.jpg", b"This is not an image.", content_type="image/jpeg")

                with self.assertRaises(ValidationError):
                    validator(upload)

    def test_small_png_above_dimension_limit_is_rejected_by_site(self):
        upload = forms.ImageField().clean(image_upload("PNG", "png", size=(5001, 1)))

        self.assertEqual(upload.image.size, (5001, 1))
        with self.assertRaisesMessage(ValidationError, "не больше 5000 × 5000 пикселей"):
            validate_site_image(upload)
