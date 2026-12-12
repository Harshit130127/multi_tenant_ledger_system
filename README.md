# Multi-Tenant Double-Entry Ledger & Wallet Engine

A concurrent, ACID-compliant multi-tenant wallet and double-entry ledger backend built with **Python, Django, Django REST Framework, PostgreSQL, and Docker**.

Designed to guarantee financial data integrity under high concurrency—preventing double-spending, database deadlocks, duplicate network retries, and cross-tenant data leaks.

---

## Core Architecture & Engineering Guarantees

### 1. Double-Entry Accounting Model
Every fund movement creates an atomic `Transfer` record alongside **two immutable `LedgerEntry` rows**:
* **`DEBIT` entry** recorded against `from_wallet`
* **`CREDIT` entry** recorded against `to_wallet`

All monetary values use exact fixed-point decimal representation (`DecimalField(max_digits=15, decimal_places=2)` / PostgreSQL `NUMERIC(15, 2)`) to eliminate IEEE 754 binary floating-point rounding drift.

### 2. Concurrency Control & Deadlock Prevention
Concurrent transfer requests are serialized at the database row level inside an atomic transaction block (`with transaction.atomic():`):
* **Pessimistic Row-Level Locking:** `Wallet.objects.select_for_update()` locks both participating wallet rows in PostgreSQL until the transaction commits, blocking simultaneous requests from reading stale balances and preventing race-condition double spends.
* **Deterministic Lock Ordering:** Wallets are always locked in ascending primary-key order (`.order_by("id")`). If Wallet A transfers to Wallet B at the exact same millisecond Wallet B transfers to Wallet A, both transactions acquire locks in the identical UUID sequence—eliminating circular wait deadlocks.

### 3. Idempotent Transfer Execution
Every `POST /api/transfers/` request requires an `Idempotency-Key` header scoped to the authenticated `Tenant`:
* **First Execution:** Processes the transfer, updates balances, writes double-entry records, and returns `201 Created`.
* **Network Retries:** Detects existing `(tenant, idempotency_key)` records before executing wallet mutations (and handles concurrent race collisions via `IntegrityError` catch + `UniqueConstraint`), returning the original transfer receipt with `200 OK` without moving funds twice.

### 4. Multi-Tenant Isolation & Database-Level Constraints
* **API Key Authentication:** Custom `APIKeyAuthentication` resolves the `X-API-Key` header to a `Tenant` instance (`request.user`), scoping all wallet queries and transfers strictly to that tenant.
* **PostgreSQL Constraints (`Meta.constraints`):**
  * `UniqueConstraint(fields=("tenant", "owner_reference"))` prevents duplicate wallets for the same external user within a tenant while allowing identical `owner_reference` IDs across different tenants.
  * `UniqueConstraint(fields=("tenant", "idempotency_key"))` enforces idempotency at the storage engine level.
  * `CheckConstraint(Q(account_type="SYSTEM_POOL") | Q(balance__gte=0))` allows liquidity pool accounts (`SYSTEM_POOL`) to disburse funds while guaranteeing `USER` wallets can never drop below `0.00`.

---

## Tech Stack

* **Backend:** Python 3.12, Django, Django REST Framework (DRF)
* **Database:** PostgreSQL 16
* **Containerization:** Docker & Docker Compose

---

## Project Structure

```text
├── config/
│   ├── settings.py          # PostgreSQL, DRF, and app configuration
│   └── urls.py              # Root URL routing (/api/)
├── ledger/
│   ├── authentication.py    # Custom X-API-Key tenant authentication
│   ├── models.py            # Tenant, Wallet, Transfer, LedgerEntry + DB constraints
│   ├── serializers.py       # Input validation & nested double-entry serialization
│   ├── urls.py              # Wallet and transfer endpoints
│   ├── views.py             # Atomic transfer engine with select_for_update()
│   └── tests.py             # Isolation, idempotency, and multi-threaded concurrency tests
├── Dockerfile
├── docker-compose.yml
└── manage.py
```

---

## Local Setup & Quickstart

### 1. Start Services with Docker Compose
```bash
docker compose up --build -d
docker compose exec web python manage.py migrate
```

### 2. Create a Tenant & System Pool Wallet
Open the Django shell to provision an API tenant and its funding pool:
```bash
docker compose exec web python manage.py shell -c "
from ledger.models import Tenant, Wallet
tenant = Tenant.objects.create(name='Acme Corp', api_key='acme_test_key')
pool = Wallet.objects.create(tenant=tenant, owner_reference='pool_main', account_type=Wallet.AccountType.SYSTEM_POOL)
print('API Key:', tenant.api_key)
print('Pool Wallet ID:', pool.id)
"
```

### 3. API Quickstart (cURL)

**Create a User Wallet (`POST /api/wallets/`)**
```bash
curl -X POST http://localhost:8000/api/wallets/ \
  -H "X-API-Key: acme_test_key" \
  -H "Content-Type: application/json" \
  -d '{"owner_reference": "user_alice"}'
```

**Execute an Idempotent Transfer (`POST /api/transfers/`)**
```bash
curl -X POST http://localhost:8000/api/transfers/ \
  -H "X-API-Key: acme_test_key" \
  -H "Idempotency-Key: txn_2026_0001" \
  -H "Content-Type: application/json" \
  -d '{
    "from_wallet_id": "<POOL_WALLET_UUID>",
    "to_wallet_id": "<ALICE_WALLET_UUID>",
    "amount": "500.00"
  }'
```

**Check Wallet Balance (`GET /api/wallets/<wallet_id>/`)**
```bash
curl -X GET http://localhost:8000/api/wallets/<ALICE_WALLET_UUID>/ \
  -H "X-API-Key: acme_test_key"
```

---

## Running Tests

Execute the automated test suite—including multi-threaded concurrency race tests (`TransactionTestCase`):

```bash
docker compose exec web python manage.py test
```