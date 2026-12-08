from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0009_consolidate_api_state"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="publicformratelimit",
            index=models.Index(fields=("window_started_at", "id"), name="public_form_rate_expiry_idx"),
        ),
    ]
