from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator

from ledger.models import LedgerEntry, Transfer, Wallet


class TransferRequestSerializer(serializers.Serializer):
    from_wallet_id = serializers.UUIDField()
    to_wallet_id = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)

    def validate(self, attrs):
        if attrs["from_wallet_id"] == attrs["to_wallet_id"]:
            raise serializers.ValidationError(
                {"to_wallet_id": "Must be different from from_wallet_id."}
            )
        return attrs

    def validate_amount(self, amount):
        if amount <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return amount


class WalletSerializer(serializers.ModelSerializer):
    tenant = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Wallet
        fields = (
            "id",
            "tenant",
            "owner_reference",
            "account_type",
            "balance",
            "created_at",
        )
        read_only_fields = ("id", "balance", "created_at","account_type")
        validators = [
            UniqueTogetherValidator(
                queryset=Wallet.objects.all(),
                fields=("tenant", "owner_reference"),
            )
        ]


class LedgerEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = LedgerEntry
        fields = ("id", "wallet", "entry_type", "amount", "created_at")


class TransferSerializer(serializers.ModelSerializer):
    entries = LedgerEntrySerializer(many=True, read_only=True)

    class Meta:
        model = Transfer
        fields = (
            "id",
            "idempotency_key",
            "from_wallet",
            "to_wallet",
            "amount",
            "status",
            "created_at",
            "entries",
        )
