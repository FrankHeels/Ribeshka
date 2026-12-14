from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .card_images import card_image_attributes, gallery_image_attributes, prepare_card_image
from .product_slugs import candidate_slug
from .validators import validate_site_image


class Category(models.Model):
    name = models.CharField("Название", max_length=160)
    slug = models.SlugField("Адрес", max_length=180, unique=True)
    description = models.TextField("Описание", blank=True)
    image = models.ImageField("Изображение", upload_to="catalog/categories/", blank=True, validators=[validate_site_image])
    display_order = models.PositiveIntegerField("Порядок показа", default=0)
    seo_title = models.CharField("SEO-заголовок", max_length=180, blank=True)
    seo_description = models.CharField("SEO-описание", max_length=320, blank=True)

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        ordering = ("display_order", "name", "pk")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class ProductQuerySet(models.QuerySet):
    def published(self):
        """Return only products eligible for future public handlers."""
        return self.filter(is_published=True, integration_block_reason="")

    def homepage_bestsellers(self):
        # An unset override inherits the owner's pre-existing homepage selection.
        return self.filter(
            Q(homepage_bestseller=True)
            | Q(homepage_bestseller__isnull=True, homepage_recommendation_slots__isnull=False)
        ).order_by(models.F("homepage_recommendation_slots__slot").asc(nulls_last=True), "display_order", "name", "pk")


class Product(models.Model):
    class PriceSource(models.TextChoices):
        MANUAL = "manual", "Админка"
        MOYSKLAD = "moysklad", "МойСклад"

    name = models.CharField("Название", max_length=180)
    slug = models.SlugField("Адрес", max_length=200, unique=True)
    previous_url_hash = models.CharField(
        "Хеш прежнего адреса", max_length=64, null=True, blank=True, editable=False, db_index=True,
    )
    category = models.ForeignKey(
        Category,
        verbose_name="Категория",
        related_name="products",
        on_delete=models.PROTECT,
    )
    short_description = models.CharField("Краткое описание", max_length=240, blank=True)
    description = models.TextField("Описание", blank=True)
    price_per_kg = models.DecimalField(
        "Цена за кг",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    minimum_weight = models.DecimalField(
        "Минимальный вес, кг",
        max_digits=8,
        decimal_places=3,
        default=Decimal("0.1"),
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    weight_step = models.DecimalField(
        "Шаг веса, кг",
        max_digits=8,
        decimal_places=3,
        default=Decimal("0.1"),
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    is_published = models.BooleanField("Опубликован", default=False, db_index=True)
    integration_block_reason = models.CharField("Причина блокировки МойСклад", max_length=64, blank=True)
    mapping_revision = models.PositiveIntegerField("Редакция связи с МойСклад", default=0, editable=False)
    display_order = models.PositiveIntegerField("Порядок показа", default=0)
    homepage_bestseller = models.BooleanField("Хит продаж на главной", null=True, editable=False)
    # Historical catalog badge, independent of the homepage selection.
    is_popular = models.BooleanField("Хит продаж", default=False)
    seo_title = models.CharField("SEO-заголовок", max_length=180, blank=True)
    seo_description = models.CharField("SEO-описание", max_length=320, blank=True)
    price_revision = models.PositiveIntegerField("Редакция цены", default=0, editable=False)
    price_changed_at = models.DateTimeField("Цена изменена", null=True, blank=True, editable=False)
    price_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Кто изменил цену",
        null=True,
        blank=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="catalog_price_changes",
    )
    price_source = models.CharField(
        "Источник цены",
        max_length=16,
        choices=PriceSource.choices,
        default=PriceSource.MANUAL,
        editable=False,
    )

    objects = ProductQuerySet.as_manager()

    class Meta:
        verbose_name = "товар"
        verbose_name_plural = "товары"
        ordering = ("display_order", "name", "pk")
        constraints = [
            models.CheckConstraint(condition=Q(price_per_kg__gt=0), name="product_price_positive"),
            models.CheckConstraint(condition=Q(minimum_weight__gt=0), name="product_min_weight_positive"),
            models.CheckConstraint(condition=Q(weight_step__gt=0), name="product_weight_step_positive"),
        ]
        permissions = [("change_product_price", "Может изменять цены товаров")]

    def __str__(self):
        return self.name

    @property
    def photos(self):
        """Images in deterministic display order, using the prefetch cache when present."""
        return list(self.images.all())

    @property
    def primary_photo(self):
        photos = self.photos
        return next((photo for photo in photos if photo.is_primary), photos[0] if photos else None)

    def get_absolute_url(self):
        return reverse("catalog:product", args=(self.slug,))

    def suggest_slug(self, taken):
        base = candidate_slug(self.name)
        slug = base
        number = 2
        while slug in taken:
            slug = f"{base}-{number}"
            number += 1
        return slug

    def clean(self):
        super().clean()
        if self.name:
            # ModelForm excludes the read-only slug. Report unusable names before saving.
            candidate_slug(self.name)

    def _create_with_slug(self, db, *args, **kwargs):
        products = type(self).objects.using(db)
        base = candidate_slug(self.name)
        taken = set(products.filter(slug__startswith=base).values_list("slug", flat=True))
        while True:
            self.slug = self.suggest_slug(taken)
            try:
                # A concurrent insert can win either before validation or before INSERT.
                with transaction.atomic(using=db):
                    self.full_clean()
                    return super().save(*args, **kwargs)
            except (ValidationError, IntegrityError):
                if not products.filter(slug=self.slug).exists():
                    raise
                taken.add(self.slug)

    def save(self, *args, **kwargs):
        using = kwargs.get("using") or self._state.db or "default"
        if self._state.adding:
            self.previous_url_hash = None
            self.price_revision = 1
            self.price_changed_at = timezone.now()
            return self._create_with_slug(using, *args, **kwargs)

        protected_price_fields = {
            "price_per_kg", "price_revision", "price_changed_at", "price_changed_by", "price_source",
        }
        url_fields = {"slug", "previous_url_hash"}
        stored = type(self).objects.using(using).values(*protected_price_fields, *url_fields).get(pk=self.pk)
        update_fields = kwargs.get("update_fields")
        if update_fields is None:
            if self.price_per_kg != stored["price_per_kg"]:
                raise ValidationError("Изменяйте цену через сервис catalog.pricing.change_product_price().")
            # Prices, homepage selection and existing URLs each have a dedicated writer.
            kwargs["update_fields"] = tuple(
                field.name
                for field in self._meta.concrete_fields
                if field.name not in protected_price_fields
                and field.name not in url_fields
                and field.name != "homepage_bestseller"
                and not field.primary_key
                and not field.generated
            )
        else:
            update_fields = set(update_fields) - url_fields
            if (protected_price_fields | {"price_changed_by_id"}).intersection(update_fields):
                raise ValidationError("Изменяйте цену через сервис catalog.pricing.change_product_price().")
            kwargs["update_fields"] = update_fields
        self.slug = stored["slug"]
        self.previous_url_hash = stored["previous_url_hash"]
        self.price_per_kg = stored["price_per_kg"]
        self.price_revision = stored["price_revision"]
        self.price_changed_at = stored["price_changed_at"]
        self.price_changed_by_id = stored["price_changed_by"]
        self.price_source = stored["price_source"]
        self.full_clean(exclude={"slug"})
        return super().save(*args, **kwargs)


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        verbose_name="Товар",
        related_name="images",
        on_delete=models.CASCADE,
    )
    image = models.ImageField("Файл изображения", upload_to="catalog/products/", validators=[validate_site_image])
    alt_text = models.CharField("Альтернативный текст", max_length=240, blank=True)
    display_order = models.PositiveIntegerField("Порядок показа", default=0)
    is_primary = models.BooleanField("Основное фото", default=False)

    class Meta:
        verbose_name = "фотография товара"
        verbose_name_plural = "фотографии товаров"
        ordering = ("display_order", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("product",),
                condition=Q(is_primary=True),
                name="one_primary_photo_per_product",
            ),
        ]

    def __str__(self):
        return self.alt_text or f"Фото: {self.product}"

    @property
    def url(self):
        return self.image.url if self.image else ""

    @property
    def card_image(self):
        return card_image_attributes(self.image)

    @property
    def gallery_image(self):
        return gallery_image_attributes(self.image)

    def save(self, *args, **kwargs):
        self.full_clean()
        result = super().save(*args, **kwargs)
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "image" in update_fields:
            prepare_card_image(self.image)
        return result
