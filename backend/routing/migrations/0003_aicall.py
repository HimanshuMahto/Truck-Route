from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('routing', '0002_trip_parent_chatmessage'),
    ]

    operations = [
        migrations.CreateModel(
            name='AICall',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('feature', models.CharField(db_index=True, max_length=20)),
                ('status', models.CharField(choices=[('ok', 'ok'), ('failed', 'failed'), ('quota', 'quota')], max_length=10)),
                ('provider', models.CharField(blank=True, default='', max_length=20)),
                ('model', models.CharField(blank=True, default='', max_length=80)),
                ('fell_back', models.BooleanField(default=False)),
                ('attempts', models.JSONField(blank=True, default=list)),
                ('model_calls', models.PositiveIntegerField(default=0)),
                ('input_tokens', models.PositiveIntegerField(default=0)),
                ('output_tokens', models.PositiveIntegerField(default=0)),
                ('seconds', models.FloatField(default=0)),
                ('error', models.CharField(blank=True, default='', max_length=300)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
    ]
