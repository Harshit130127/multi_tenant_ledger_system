import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient, APITestCase

from ledger.authentication import hash_api_key
from ledger.models import LedgerEntry, Tenant, Transfer, Wallet


class TransferAPITests(APITestCase):
    def setUp(self):

        self.tenant_a_raw_key = "tenant-a-key"
        self.tenant_b_raw_key = "tenant-b-key"

        self.tenant_a = Tenant.objects.create(
            name="Tenant A",
            api_key=hash_api_key(self.tenant_a_raw_key),
        )

        self.tenant_b = Tenant.objects.create(
            name="Tenant B",
            api_key=hash_api_key(self.tenant_b_raw_key),
        )

        self.tenant_raw_keys = {
            self.tenant_a.id: self.tenant_a_raw_key,
            self.tenant_b.id: self.tenant_b_raw_key,
        }

        self.alice = Wallet.objects.create(
            tenant=self.tenant_a,
            owner_reference="alice",
            balance="500.00",
        )
        self.bob = Wallet.objects.create(
            tenant=self.tenant_a,
            owner_reference="bob",
            balance="0.00",
        )
        self.tenant_b_wallet = Wallet.objects.create(
            tenant=self.tenant_b,
            owner_reference="tenant-b-user",
            balance="100.00",
        )
        self.charlie = Wallet.objects.create(
            tenant=self.tenant_a,
            owner_reference="charlie",
            balance="0.00",
        )

    def authenticate(self, tenant):
        """Authenticate using the original API key, not the stored hash."""
        self.client.credentials(
            HTTP_X_API_KEY=self.tenant_raw_keys[tenant.id]
        )

    def transfer(self, source, destination, amount, key="test-transfer"):
        return self.client.post(
            "/api/transfers/",
            {
                "from_wallet_id": str(source.id),
                "to_wallet_id": str(destination.id),
                "amount": str(amount),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_tenant_cannot_read_or_transfer_from_another_tenants_wallets(self):
        self.authenticate(self.tenant_b)

        wallet_response = self.client.get(f"/api/wallets/{self.alice.id}/")
        transfer_response = self.transfer(
            self.alice,
            self.tenant_b_wallet,
            "10.00",
            key="cross-tenant-transfer",
        )

        self.assertEqual(wallet_response.status_code, 404)
        self.assertEqual(transfer_response.status_code, 404)
        self.assertFalse(Transfer.objects.exists())
        self.alice.refresh_from_db()
        self.tenant_b_wallet.refresh_from_db()
        self.assertEqual(self.alice.balance, 500)
        self.assertEqual(self.tenant_b_wallet.balance, 100)

    def test_user_wallet_cannot_overdraw(self):
        self.authenticate(self.tenant_a)

        response = self.transfer(self.alice, self.bob, "500.01")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Insufficient funds")
        self.assertFalse(Transfer.objects.exists())
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.balance, 500)
        self.assertEqual(self.bob.balance, 0)

    def test_system_pool_wallet_can_go_negative(self):
        pool = Wallet.objects.create(
            tenant=self.tenant_a,
            owner_reference="system-pool",
            account_type=Wallet.AccountType.SYSTEM_POOL,
            balance="0.00",
        )
        self.authenticate(self.tenant_a)

        response = self.transfer(pool, self.bob, "25.00", key="pool-transfer")

        self.assertEqual(response.status_code, 201)
        pool.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(pool.balance, -25)
        self.assertEqual(self.bob.balance, 25)

    def test_idempotent_retry_moves_money_only_once(self):
        self.authenticate(self.tenant_a)

        first_response = self.transfer(
            self.alice,
            self.bob,
            "125.00",
            key="retryable-transfer",
        )
        retry_response = self.transfer(
            self.alice,
            self.bob,
            "125.00",
            key="retryable-transfer",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(retry_response.status_code, 200)
        self.assertEqual(first_response.data["id"], retry_response.data["id"])
        self.assertEqual(Transfer.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 2)
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.balance, 375)
        self.assertEqual(self.bob.balance, 125)

    def test_idempotency_key_conflicts_when_amount_changes(self):
        self.authenticate(self.tenant_a)
        first_response = self.transfer(
            self.alice,
            self.bob,
            "25.00",
            key="amount-conflict",
        )

        conflict_response = self.transfer(
            self.alice,
            self.bob,
            "30.00",
            key="amount-conflict",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(conflict_response.status_code, 409)
        self.assertEqual(
            conflict_response.data["detail"],
            "Idempotency-Key cannot be reused with a different request payload.",
        )
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.balance, 475)
        self.assertEqual(self.bob.balance, 25)
        self.assertEqual(Transfer.objects.count(), 1)

    def test_idempotency_key_conflicts_when_destination_changes(self):
        self.authenticate(self.tenant_a)
        first_response = self.transfer(
            self.alice,
            self.bob,
            "25.00",
            key="destination-conflict",
        )

        conflict_response = self.transfer(
            self.alice,
            self.charlie,
            "25.00",
            key="destination-conflict",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(conflict_response.status_code, 409)
        self.assertEqual(
            conflict_response.data["detail"],
            "Idempotency-Key cannot be reused with a different request payload.",
        )
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.charlie.refresh_from_db()
        self.assertEqual(self.alice.balance, 475)
        self.assertEqual(self.bob.balance, 25)
        self.assertEqual(self.charlie.balance, 0)
        self.assertEqual(Transfer.objects.count(), 1)

    def test_ledger_entry_cannot_be_updated_or_deleted(self):
        self.authenticate(self.tenant_a)
        response = self.transfer(
            self.alice,
            self.bob,
            "10.00",
            key="immutable-entry",
        )
        self.assertEqual(response.status_code, 201)

        entry = LedgerEntry.objects.get(
            transfer_id=response.data["id"],
            entry_type=LedgerEntry.EntryType.DEBIT,
        )
        entry.amount = "20.00"
        with self.assertRaisesRegex(
            ValueError,
            "LedgerEntry records are immutable and cannot be modified.",
        ):
            entry.save()

        with self.assertRaisesRegex(
            ValueError,
            "LedgerEntry records are immutable and cannot be deleted.",
        ):
            entry.delete()
        self.assertTrue(LedgerEntry.objects.filter(pk=entry.pk).exists())

    def test_api_schema_documents_api_key_and_idempotency_header(self):
        response = self.client.get(
            "/api/schema/",
            HTTP_ACCEPT="application/vnd.oai.openapi+json",
        )

        self.assertEqual(response.status_code, 200)
        schema = json.loads(response.content)
        self.assertEqual(
            schema["components"]["securitySchemes"]["ApiKeyAuth"],
            {
                "type": "apiKey",
                "in": "header",
                "name": "X-API-Key",
            },
        )
        parameters = schema["paths"]["/api/transfers/"]["post"]["parameters"]
        idempotency_parameter = next(
            parameter
            for parameter in parameters
            if parameter["name"] == "Idempotency-Key"
        )
        self.assertTrue(idempotency_parameter["required"])
        self.assertEqual(
            schema["paths"]["/api/wallets/"]["post"]["security"],
            [{"ApiKeyAuth": []}],
        )

    def test_docs_route_and_root_redirect(self):
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/api/docs/")

    def test_tenant_can_create_user_wallet(self):
        self.authenticate(self.tenant_a)

        response = self.client.post(
            "/api/wallets/",
            {"owner_reference": "new-user-wallet"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["account_type"],
            Wallet.AccountType.USER,
        )

        wallet = Wallet.objects.get(
            id=response.data["id"],
            tenant=self.tenant_a,
        )

        self.assertEqual(wallet.owner_reference, "new-user-wallet")
        self.assertEqual(wallet.account_type, Wallet.AccountType.USER)

    def test_tenant_cannot_create_system_pool_wallet(self):
        self.authenticate(self.tenant_a)

        response = self.client.post(
            "/api/wallets/",
            {
                "owner_reference": "my-system-wallet",
                "account_type": Wallet.AccountType.SYSTEM_POOL,
            },
            format="json",
        )

        # The serializer ignores the read-only account_type input and uses USER.
        self.assertEqual(response.status_code, 201)

        wallet = Wallet.objects.get(
            id=response.data["id"],
            tenant=self.tenant_a,
        )

        self.assertEqual(wallet.account_type, Wallet.AccountType.USER)


@skipUnlessDBFeature("has_select_for_update")
class TransferConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        # Keep the raw key for the request; store only its hash in the database.
        self.tenant_raw_key = "race-tenant-key"

        self.tenant = Tenant.objects.create(
            name="Race Tenant",
            api_key=hash_api_key(self.tenant_raw_key),
        )
        self.alice = Wallet.objects.create(
            tenant=self.tenant,
            owner_reference="alice",
            balance="500.00",
        )
        self.bob = Wallet.objects.create(
            tenant=self.tenant,
            owner_reference="bob",
            balance="0.00",
        )

    def test_only_one_concurrent_transfer_can_spend_the_balance(self):
        start_barrier = Barrier(10, timeout=30)

        def send_transfer(number):
            close_old_connections()
            try:
                client = APIClient()
                start_barrier.wait()
                response = client.post(
                    "/api/transfers/",
                    {
                        "from_wallet_id": str(self.alice.id),
                        "to_wallet_id": str(self.bob.id),
                        "amount": "500.00",
                    },
                    format="json",
                    HTTP_X_API_KEY=self.tenant_raw_key,
                    HTTP_IDEMPOTENCY_KEY=f"concurrent-{number}",
                )
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=10) as executor:
            statuses = list(executor.map(send_transfer, range(10)))

        self.assertEqual(statuses.count(201), 1)
        self.assertEqual(statuses.count(400), 9)
        self.assertEqual(Transfer.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 2)
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.balance, 0)
        self.assertEqual(self.bob.balance, 500)
