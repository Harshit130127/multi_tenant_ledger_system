import uuid
from decimal import Decimal

from django.db import models


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    api_key = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Wallet(models.Model):
    class AccountType(models.TextChoices):
        SYSTEM_POOL = "SYSTEM_POOL", "System Pool"
        USER = "USER", "User"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)    # uuid generates cryptographically strong random numbers, for security reasons
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name="wallets",
    )
    owner_reference = models.CharField(max_length=255)
    # it is used to define the type of account, either SYSTEM_POOL or USER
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
        # use by the database to enforce uniqueness and check constraints on wallet model before saving to the DB
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "owner_reference"),
                name="unique_wallet_owner_per_tenant",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(account_type="SYSTEM_POOL")
                    | models.Q(balance__gte=0)    # gte stand for greater than or equal to
                ),
                name="system_pool_or_nonnegative_balance",
            ),
        ]


class Transfer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    idempotency_key = models.CharField(max_length=255)  # a unique tag that ensures that the same transfer request is not processed multiple times
    request_hash = models.CharField(max_length=64)
    from_wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name="outgoing_transfers",  # related_name is used to specify the name of the reverse relation from Wallet to Transfer
    )
    to_wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name="incoming_transfers",
    )
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    status = models.CharField(max_length=20, default="COMPLETED")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "idempotency_key"),
                name="unique_transfer_idempotency_per_tenant",
            ),
        ]


class LedgerEntry(models.Model):
    class EntryType(models.TextChoices):
        DEBIT = "DEBIT", "Debit"
        CREDIT = "CREDIT", "Credit"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transfer = models.ForeignKey(
        Transfer,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name="ledger_entries",
    )
    entry_type = models.CharField(max_length=6, choices=EntryType.choices)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("LedgerEntry records are immutable and cannot be modified.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("LedgerEntry records are immutable and cannot be deleted.")
