from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('reader', '0010_alter_translationcache_language'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='TranslationFeedback',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('page_number', models.PositiveIntegerField()),
                ('language', models.CharField(choices=[('hindi', 'Hindi'), ('hinglish', 'Hinglish'), ('english', 'English')], max_length=10)),
                ('rating', models.PositiveSmallIntegerField(choices=[(1, 'Needs improvement'), (5, 'Helpful')])),
                ('comment', models.CharField(blank=True, default='', max_length=500)),
                ('created_at', models.DateTimeField(auto_now=True)),
                ('book', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='translation_feedback', to='reader.book')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='translation_feedback', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='translationfeedback',
            constraint=models.UniqueConstraint(fields=('user', 'book', 'page_number', 'language'), name='unique_translation_feedback_per_user_page'),
        ),
    ]
