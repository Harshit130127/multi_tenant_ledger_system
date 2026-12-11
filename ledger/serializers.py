from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator

from ledger.models import Wallet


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
        read_only_fields = ("id", "balance", "created_at")
        validators = [
            UniqueTogetherValidator(
                queryset=Wallet.objects.all(),
                fields=("tenant", "owner_reference"),
            )
        ]
