from typing import ClassVar

from django.db import migrations, models


def seed_people(apps, schema_editor):
    person = apps.get_model("access", "Person")
    person.objects.using(schema_editor.connection.alias).bulk_create(
        [
            person(email="owner@example.invalid", level="owner"),
            person(email="viewer@example.invalid", level="view_only"),
        ]
    )


class Migration(migrations.Migration):
    initial = True

    dependencies: ClassVar[list] = []

    operations: ClassVar[list] = [
        migrations.CreateModel(
            name="Person",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("email", models.EmailField(max_length=254, unique=True)),
                ("provider_account_id", models.CharField(blank=True, max_length=255)),
                (
                    "level",
                    models.CharField(
                        choices=[("owner", "Owner"), ("view_only", "View only")],
                        max_length=9,
                    ),
                ),
                ("active", models.BooleanField(default=True)),
            ],
        ),
        migrations.RunPython(seed_people, migrations.RunPython.noop),
    ]
