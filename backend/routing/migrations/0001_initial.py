import routing.models
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Trip',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.CharField(default=routing.models.new_slug, max_length=16, unique=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('saved', models.BooleanField(db_index=True, default=False)),
                ('saved_at', models.DateTimeField(blank=True, null=True)),
                ('request', models.JSONField()),
                ('result', models.JSONField()),
                ('facts', models.JSONField()),
                ('briefing', models.TextField(blank=True, default='')),
                ('briefing_model', models.CharField(blank=True, default='', max_length=80)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
    ]
