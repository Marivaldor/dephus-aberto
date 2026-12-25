from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("github", "0003_envio_de_codigo"),
    ]

    operations = [
        migrations.AddField(
            model_name="repository",
            name="can_read_code",
            field=models.BooleanField(default=False),
        ),
    ]
