from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0007_remove_legacy_popular_index")]

    operations = [
        migrations.AddField(
            model_name="product",
            name="homepage_bestseller",
            field=models.BooleanField("Хит продаж на главной", null=True, editable=False),
        ),
    ]
