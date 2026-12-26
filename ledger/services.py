
import hashlib

from django.db import IntegrityError, transaction

from ledger.models import LedgerEntry, Transfer, Wallet


# Custom business exceptions

class InsufficientFundsError(Exception):
    pass


class WalletNotFoundError(Exception):
    pass


class IdempotencyConflictError(Exception):
    pass


class TransferService:

    @staticmethod
    def create_transfer(
        *,
        tenant,
        from_wallet_id,
        to_wallet_id,
        amount,
        idempotency_key,
    ):
        # Generate a hash of the transfer request.
        request_hash = TransferService._generate_request_hash(
            from_wallet_id,
            to_wallet_id,
            amount,
        )

        try:
            with transaction.atomic():

                # Step 1: Check whether this request was already processed.
                existing_transfer = TransferService._check_existing_transfer(
                    tenant,
                    idempotency_key,
                    request_hash,
                )

                if existing_transfer is not None:
                    return existing_transfer, False

                # Step 2: Lock both wallets.
                wallets = list(
                    Wallet.objects.select_for_update()
                    .filter(
                        tenant=tenant,
                        id__in=[from_wallet_id, to_wallet_id],
                    )
                    .order_by("id")
                )

                if len(wallets) != 2:
                    raise WalletNotFoundError("Wallet not found.")

                wallets_by_id = {
                    wallet.id: wallet for wallet in wallets
                }

                from_wallet = wallets_by_id[from_wallet_id]
                to_wallet = wallets_by_id[to_wallet_id]

                # Step 3: Check idempotency again after locking wallets.
                existing_transfer = TransferService._check_existing_transfer(
                    tenant,
                    idempotency_key,
                    request_hash,
                )

                if existing_transfer is not None:
                    return existing_transfer, False

                # Step 4: Check whether the source wallet has sufficient funds.
                if (
                    from_wallet.account_type == Wallet.AccountType.USER
                    and from_wallet.balance < amount
                ):
                    raise InsufficientFundsError("Insufficient funds")

                # Step 5: Update wallet balances.
                from_wallet.balance -= amount
                to_wallet.balance += amount

                from_wallet.save(update_fields=("balance",))
                to_wallet.save(update_fields=("balance",))

                # Step 6: Create the transfer record.
                transfer = Transfer.objects.create(
                    tenant=tenant,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    from_wallet=from_wallet,
                    to_wallet=to_wallet,
                    amount=amount,
                )

                # Step 7: Create the debit ledger entry.
                LedgerEntry.objects.create(
                    transfer=transfer,
                    wallet=from_wallet,
                    entry_type=LedgerEntry.EntryType.DEBIT,
                    amount=amount,
                )

                # Step 8: Create the credit ledger entry.
                LedgerEntry.objects.create(
                    transfer=transfer,
                    wallet=to_wallet,
                    entry_type=LedgerEntry.EntryType.CREDIT,
                    amount=amount,
                )

                # Return the transfer and indicate that it was newly created.
                return transfer, True

        except IntegrityError:
            # The failed atomic transaction has rolled back.
            # Check whether a concurrent request created this transfer.
            existing_transfer = TransferService._check_existing_transfer(
                tenant,
                idempotency_key,
                request_hash,
            )

            if existing_transfer is None:
                raise

            return existing_transfer, False

    @staticmethod
    def _generate_request_hash(from_wallet_id, to_wallet_id, amount):
        payload = f"{from_wallet_id}:{to_wallet_id}:{amount}"

        return hashlib.sha256(
            payload.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _check_existing_transfer(tenant, idempotency_key, request_hash):
        existing_transfer = Transfer.objects.filter(
            tenant=tenant,
            idempotency_key=idempotency_key,
        ).first()

        if existing_transfer is None:
            return None

        if existing_transfer.request_hash != request_hash:
            raise IdempotencyConflictError(
                "Idempotency-Key cannot be reused with a different "
                "request payload."
            )

        return existing_transfer
