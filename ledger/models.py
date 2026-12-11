import uuid
from decimal import Decimal

from django.db import models


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    api_key = models.CharField(max_length=255, unique=True)
    webhook_url = models.URLField()
    webhook_secret = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)


class Wallet(models.Model):
    class AccountType(models.TextChoices):
        SYSTEM_POOL = "SYSTEM_POOL", "System Pool"
        USER = "USER", "User"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name="wallets",
    )
    owner_reference = models.CharField(max_length=255)
    account_type = models.CharField(
        max_length=11,
        choices=AccountType.choices,
        default=AccountType.USER,
    )
    balance = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "owner_reference"),
                name="unique_wallet_owner_per_tenant",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(account_type="SYSTEM_POOL")
                    | models.Q(balance__gte=0)
                ),
                name="system_pool_or_nonnegative_balance",
            ),
        ]
