from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0008_product_homepage_bestseller")]

    operations = [
        migrations.AddField(
            model_name="product",
            name="previous_url_hash",
            field=models.CharField(
                "Хеш прежнего адреса", max_length=64, null=True, blank=True, editable=False, db_index=True,
            ),
        ),
    ]
