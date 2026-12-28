from typing import ClassVar

from django.db import migrations


def seed_presented(apps, schema_editor):
    event_type = apps.get_model("badges", "EventType")
    event_type.objects.using(schema_editor.connection.alias).get_or_create(
        code="PRESENTED", defaults={"name": "Presented"}
    )


class Migration(migrations.Migration):
    dependencies: ClassVar[list] = [("badges", "0006_reportcontent")]
    operations: ClassVar[list] = [
        migrations.RunPython(seed_presented, migrations.RunPython.noop)
    ]
