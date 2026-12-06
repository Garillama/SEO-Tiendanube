from django.db import migrations


def seed_queue(apps, schema_editor):
    apps.get_model("audits", "QueueState").objects.using(schema_editor.connection.alias).get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [("audits", "0001_initial")]
    operations = [migrations.RunPython(seed_queue, migrations.RunPython.noop)]
