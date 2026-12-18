import hashlib
from django.db import migrations


def hash_keys(apps, schema_editor):
    Tenant = apps.get_model("ledger", "Tenant")

    for tenant in Tenant.objects.using(
        schema_editor.connection.alias
    ).all().iterator():

        hashed_key = hashlib.sha256(
            tenant.api_key.encode("utf-8")
        ).hexdigest()

        Tenant.objects.using(
            schema_editor.connection.alias
        ).filter(pk=tenant.pk).update(
            api_key=hashed_key
        )


class Migration(migrations.Migration):

    dependencies = [
        ("ledger", "0003_remove_tenant_webhook_secret_and_more"),
    ]

    operations = [
        migrations.RunPython(hash_keys),
    ]