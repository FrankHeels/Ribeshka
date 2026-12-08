from django.db import migrations


def correct_storefront_copy(apps, schema_editor):
    database = schema_editor.connection.alias
    Category = apps.get_model("catalog", "Category")
    ContentSection = apps.get_model("content", "ContentSection")

    categories = Category.objects.using(database)
    categories.filter(name="Копченая рыба").update(name="Копчёная рыба")
    categories.filter(name="Свежемороженная рыба").update(name="Свежемороженая рыба")

    ContentSection.objects.using(database).filter(
        page__key="home",
        key="hero_value_1",
        title__in=(
            "Сырье высочайшего качества",
            "Сырьё высочайшего качества",
            "Сырье высочайшего класса",
        ),
    ).update(title="Сырьё высочайшего класса")


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0007_remove_legacy_popular_index"),
        ("content", "0009_site_links"),
    ]

    operations = [migrations.RunPython(correct_storefront_copy, migrations.RunPython.noop)]
