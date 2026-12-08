from django.db import migrations


def sync_superuser_roles(apps, schema_editor):
    User = apps.get_model('users', 'User')
    User.objects.filter(is_superuser=True).exclude(role='SUPER_ADMIN').update(role='SUPER_ADMIN')


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0005_company_pos_tax_rate'),
    ]

    operations = [
        migrations.RunPython(sync_superuser_roles, noop),
    ]
