from django.core.management.base import BaseCommand

from catalog.card_images import prepare_card_image
from catalog.models import ProductImage


class Command(BaseCommand):
    help = "Подготовить адаптивные WebP-копии для списков и галерей товаров."

    def handle(self, *args, **options):
        ready = skipped = 0
        for photo in ProductImage.objects.only("pk", "image").iterator(chunk_size=100):
            if prepare_card_image(photo.image):
                ready += 1
            else:
                skipped += 1
        self.stdout.write(f"Фотографий с готовыми вариантами — {ready}, пропущено — {skipped}.")
