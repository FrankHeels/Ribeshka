from django.db import migrations
from django.db.models import Value
from django.db.models.functions import Concat, Replace, Substr


DEMO_FOOTER = "Демонстрационная версия. В заявках используйте вымышленные контактные данные."
DEMO_SEO_TITLE_SUFFIX = " | FishSite"
BRAND_SUFFIX = " — Калининградская рыбёшка"
DEMO_SEO_NOTICE = "Демонстрационный каталог FishSite; фото иллюстративное."
DEMO_IMAGE_LABEL = "Демонстрационное фото: "
CATEGORY_DESCRIPTIONS = (
    (
        "kopchenaya-ryba",
        "Примеры рыбы горячего копчения для проверки каталога.",
        "Рыба и закуски горячего и холодного копчения.",
    ),
    (
        "vyalenaya-ryba",
        "Примеры традиционной вяленой рыбы для проверки каталога.",
        "Вяленая рыба и рыбные закуски.",
    ),
    (
        "svezhemorozhennaya-ryba",
        "Примеры свежемороженой рыбы для проверки каталога.",
        "Свежемороженая рыба и рыбные полуфабрикаты.",
    ),
    (
        "slabosolenaya-ryba",
        "Примеры слабосоленой рыбы для проверки каталога.",
        "Слабосолёная рыба.",
    ),
)


def remove_demo_copy(apps, schema_editor):
    database = schema_editor.connection.alias
    site_settings = apps.get_model("content", "SiteSettings").objects.using(database)
    categories = apps.get_model("catalog", "Category").objects.using(database)
    Product = apps.get_model("catalog", "Product")
    products = Product.objects.using(database)
    images = apps.get_model("catalog", "ProductImage").objects.using(database)

    site_settings.filter(footer_notice=DEMO_FOOTER).update(footer_notice="")
    for slug, old_description, description in CATEGORY_DESCRIPTIONS:
        categories.filter(slug=slug, description=old_description).update(description=description)

    max_title_length = Product._meta.get_field("seo_title").max_length
    titles = products.filter(seo_title__endswith=DEMO_SEO_TITLE_SUFFIX).values_list("pk", "seo_title")
    for pk, old_title in titles:
        title = old_title.removesuffix(DEMO_SEO_TITLE_SUFFIX)
        branded_title = title + BRAND_SUFFIX
        products.filter(pk=pk, seo_title=old_title).update(
            seo_title=branded_title if len(branded_title) <= max_title_length else title,
        )

    products.filter(seo_description__contains=DEMO_SEO_NOTICE).update(
        seo_description=Replace("seo_description", Value(DEMO_SEO_NOTICE), Value("Фото иллюстративное.")),
    )
    images.filter(alt_text__startswith=DEMO_IMAGE_LABEL).update(
        alt_text=Concat(Value("Иллюстрация: "), Substr("alt_text", len(DEMO_IMAGE_LABEL) + 1)),
    )


class Migration(migrations.Migration):
    dependencies = [("content", "0011_catalog_editorial_update")]
    operations = [migrations.RunPython(remove_demo_copy, migrations.RunPython.noop)]
