from typing import ClassVar

from django.db import migrations


def set_theme_colours(apps, schema_editor):
    theme = apps.get_model("badges", "Theme")
    colours = {
        "KM": "#00a6e3",
        "HA": "#92d050",
        "BW": "#9966ff",
        "EM": "#f35aba",
        "SF": "#f9b4f4",
        "TA": "#ff9933",
    }
    for code, colour in colours.items():
        theme.objects.using(schema_editor.connection.alias).filter(
            pk=code, colour=""
        ).update(colour=colour)


class Migration(migrations.Migration):
    dependencies: ClassVar[list] = [("badges", "0002_eventtype_member_event")]

    operations: ClassVar[list] = [
        migrations.RunPython(set_theme_colours, migrations.RunPython.noop)
    ]
