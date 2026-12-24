
import hashlib

from ledger.models import Transfer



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
        pass
