from django.db import migrations


def replace_demo_contacts(apps, schema_editor):
    SiteSettings = apps.get_model("content", "SiteSettings")
    site, _ = SiteSettings.objects.using(schema_editor.connection.alias).get_or_create(pk=1)
    changed = []
    if site.phone_primary in ("", "+7 (952) 114-24-28"):
        site.phone_primary = "+7 (906) 210-80-00"
        changed.append("phone_primary")
    if site.email in ("", "lock.your.mean@gmail.com"):
        site.email = "domenia@list.ru"
        changed.append("email")
    if changed:
        site.save(update_fields=changed)


class Migration(migrations.Migration):
    dependencies = [("content", "0012_remove_demo_copy")]
    operations = [migrations.RunPython(replace_demo_contacts, migrations.RunPython.noop)]
