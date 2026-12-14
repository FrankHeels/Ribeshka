"""Replace old UUID addresses after checking the local MoySklad links."""

from uuid import UUID

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from catalog.models import Product
from catalog.product_slugs import UUID_PATTERN, previous_url_hash
from integrations.models import MoySkladProduct
from integrations.moysklad.config import get_config


class Command(BaseCommand):
    help = "Проверить переход всех карточек с UUID на адреса из названий. Запись только с --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Применить весь проверенный список одной транзакцией.")

    def handle(self, *args, **options):
        apply = options["apply"]
        account = get_config().account_id
        if not account:
            raise CommandError("Для сверки адресов требуется настроенный аккаунт МойСклад.")
        try:
            with transaction.atomic():
                plan = self._plan(account, lock=apply)
                for product, target in plan:
                    self.stdout.write(f"{product.pk} {product.name} -> {target}")
                    if apply:
                        Product.objects.filter(pk=product.pk).update(
                            previous_url_hash=previous_url_hash(product.slug), slug=target,
                        )
        except IntegrityError as exc:
            raise CommandError("Конфликт при смене адресов. Все изменения отменены.") from exc
        label = "Изменено" if apply else "Проверка без записи, к изменению"
        self.stdout.write(f"{label}: {len(plan)}.")

    def _plan(self, account, *, lock):
        products = Product.objects.only("name", "slug", "previous_url_hash").order_by("pk")
        sources = MoySkladProduct.objects.filter(
            account_id=account, entity_type="product", archived=False, deleted_at__isnull=True, is_deferred=False,
        ).order_by("pk")
        if lock:
            # Follow the same lock order as catalog_sync.remap_product.
            products = products.select_for_update()
            sources = sources.select_for_update()
        candidates = [
            (product, ids) for product in products if (ids := UUID_PATTERN.findall(product.slug))
        ]
        links = dict(sources.filter(
            product_id__in=[product.pk for product, _ in candidates],
        ).values_list("product_id", "external_id"))
        taken = {product.slug for product in products}
        plan = []
        for product, ids in candidates:
            if len(ids) != 1 or links.get(product.pk) != UUID(ids[0]):
                raise CommandError(f"Товар {product.pk}: связь с МойСклад не соответствует адресу.")
            if product.previous_url_hash:
                raise CommandError(f"Товар {product.pk}: прежний адрес уже был перенесён.")
            try:
                target = product.suggest_slug(taken)
            except ValidationError as exc:
                raise CommandError(f"Товар {product.pk}: проверьте название.") from exc
            taken.add(target)
            plan.append((product, target))
        return plan
