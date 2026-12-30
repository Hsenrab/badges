from typing import ClassVar

from django.db import migrations


def seed_award_kinds(apps, schema_editor):
    kind = apps.get_model("badges", "Kind")
    for code, name in (("TA", "Theme award"), ("AW", "Section award")):
        kind.objects.using(schema_editor.connection.alias).get_or_create(
            code=code, defaults={"name": name}
        )


class Migration(migrations.Migration):
    dependencies: ClassVar[list] = [("badges", "0007_presented")]

    operations: ClassVar[list] = [
        migrations.RunPython(seed_award_kinds, migrations.RunPython.noop)
    ]
