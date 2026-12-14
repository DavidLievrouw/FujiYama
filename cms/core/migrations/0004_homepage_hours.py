from django.db import migrations, models


class Migration(migrations.Migration):
    """The headings of the home page's training-hours section (M4). Existing home pages get the mock-up's texts."""

    dependencies = [
        ("core", "0003_content_models"),
    ]

    operations = [
        migrations.AddField(
            model_name="homepage",
            name="hours_kicker",
            field=models.CharField(default="Trainingsuren", max_length=80, verbose_name="Trainingsuren: kleine titel"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="homepage",
            name="hours_heading",
            field=models.CharField(
                default="Wanneer trainen we?", max_length=120, verbose_name="Trainingsuren: kop"
            ),
            preserve_default=False,
        ),
    ]
