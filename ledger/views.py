from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ledger.authentication import APIKeyAuthentication
from ledger.models import LedgerEntry, Transfer, Wallet
from ledger.serializers import (
    TransferRequestSerializer,
    TransferSerializer,
    WalletSerializer,
)


class WalletListCreateView(APIView):
    authentication_classes = [APIKeyAuthentication]

    def post(self, request):
        serializer = WalletSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        wallet = serializer.save(tenant=request.user)
        return Response(
            WalletSerializer(wallet).data,
            status=status.HTTP_201_CREATED,
        )


class WalletDetailView(APIView):
    authentication_classes = [APIKeyAuthentication]

    def get(self, request, id):
        wallet = get_object_or_404(
            Wallet,
            id=id,
            tenant=request.user,
        )
        return Response(WalletSerializer(wallet).data)






        """
TransferCreateView
It does five important things:
1. Identifies who is making the request.
2. Checks whether the request has already been processed (idempotency).
3. Locks the relevant wallets to prevent concurrent balance modifications.
4. Updates wallet balances and creates a transfer record.
5. Creates corresponding debit and credit ledger entries.

        """
class TransferCreateView(APIView):
    authentication_classes = [APIKeyAuthentication]

    def post(self, request):
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key:
            return Response(
                {"detail": "Idempotency-Key header is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(idempotency_key) > 255:
            return Response(
                {"detail": "Idempotency-Key must be 255 characters or fewer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = TransferRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from_wallet_id = serializer.validated_data["from_wallet_id"]
        to_wallet_id = serializer.validated_data["to_wallet_id"]
        amount = serializer.validated_data["amount"]
        tenant = request.user

        try:
            with transaction.atomic():   # to ensure atomic feature of the transfer operation, so that either all operations succeed or none do
                existing_transfer = Transfer.objects.filter(
                    tenant=tenant,
                    idempotency_key=idempotency_key,
                ).first()
                if existing_transfer is not None:
                    return Response(
                        TransferSerializer(existing_transfer).data,
                        status=status.HTTP_200_OK,
                    )

                wallets = list(
                    Wallet.objects.select_for_update()   # locks the selected rows until the end of the transaction, preventing other transactions from modifying them and ensure data consistency during transfer process
                    .filter(
                        tenant=tenant,
                        id__in=[from_wallet_id, to_wallet_id],
                    )
                    .order_by("id")
                )
                if len(wallets) != 2:
                    return Response(
                        {"detail": "Wallet not found."},
                        status=status.HTTP_404_NOT_FOUND,
                    )

                existing_transfer = Transfer.objects.filter(
                    tenant=tenant,
                    idempotency_key=idempotency_key,
                ).first()
                if existing_transfer is not None:
                    return Response(
                        TransferSerializer(existing_transfer).data,
                        status=status.HTTP_200_OK,
                    )

                wallets_by_id = {wallet.id: wallet for wallet in wallets}
                from_wallet = wallets_by_id[from_wallet_id]
                to_wallet = wallets_by_id[to_wallet_id]

                if (
                    from_wallet.account_type == Wallet.AccountType.USER
                    and from_wallet.balance < amount
                ):
                    return Response(
                        {"detail": "Insufficient funds"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                from_wallet.balance -= amount
                to_wallet.balance += amount
                from_wallet.save(update_fields=("balance",))
                to_wallet.save(update_fields=("balance",))

                transfer = Transfer.objects.create(
                    tenant=tenant,
                    idempotency_key=idempotency_key,
                    from_wallet=from_wallet,
                    to_wallet=to_wallet,
                    amount=amount,
                )
                LedgerEntry.objects.create(
                    transfer=transfer,
                    wallet=from_wallet,
                    entry_type=LedgerEntry.EntryType.DEBIT,
                    amount=amount,
                )
                LedgerEntry.objects.create(
                    transfer=transfer,
                    wallet=to_wallet,
                    entry_type=LedgerEntry.EntryType.CREDIT,
                    amount=amount,
                )

                return Response(
                    TransferSerializer(transfer).data,
                    status=status.HTTP_201_CREATED,
                )
        except IntegrityError:  # to counter any database integrity issues that may arise during the transfer process, such as unique constraint violations or foreign key constraint violations
            existing_transfer = Transfer.objects.filter(
                tenant=tenant,
                idempotency_key=idempotency_key,
            ).first()
            if existing_transfer is None:
                raise
            return Response(
                TransferSerializer(existing_transfer).data,
                status=status.HTTP_200_OK,
            )
