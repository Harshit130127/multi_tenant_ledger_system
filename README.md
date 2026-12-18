# Multi-Tenant Double-Entry Ledger & Wallet Engine

A wallet and money-transfer backend built using **Python, Django, Django REST Framework, PostgreSQL, and Docker**.

This project allows multiple companies (tenants) to manage their wallets and transfer money securely.

It focuses on:
- Preventing users from spending the same money twice.
- Handling multiple transfer requests at the same time.
- Preventing duplicate transfers when requests are repeated.
- Keeping each tenant's data separate.
- Maintaining a record of every money transfer.

---

## Live Project Demo

* **Swagger UI:** https://multi-tenant-ledger-system.onrender.com/api/docs/
* **OpenAPI Schema:** https://multi-tenant-ledger-system.onrender.com/api/schema/
* **Demo API Key:** `demo_live_key`
* **Demo SYSTEM_POOL Wallet ID:** `f8b8cd4e-ec96-442f-aece-d505c432336a`

**How to try the project:**

1. Open the Swagger UI link.
2. Click **Authorize**.
3. Enter `demo_live_key`.
4. Create a wallet using `POST /api/wallets/`.
5. Transfer money from the demo SYSTEM_POOL wallet using `POST /api/transfers/`.

**Note:** The demo API key is public so recruiters can test the project. It is intended only for demo data, not real customer information or funds. The first request may take around 45 seconds because the application runs on Render's free tier.

---

## Main Features

### 1. Double-Entry Accounting

Whenever money is transferred, the system creates:

- One `Transfer` record.
- One `DEBIT` entry for the sender.
- One `CREDIT` entry for the receiver.

For example, when ₹500 is transferred from Wallet A to Wallet B:

| Wallet | Entry | Amount |
|---|---|---:|
| Wallet A | DEBIT | ₹500 |
| Wallet B | CREDIT | ₹500 |

Both ledger entries are created within the same database transaction.

The project also uses `DecimalField` and PostgreSQL `NUMERIC` to handle money without floating-point rounding errors.

The `LedgerEntry` model has application-level protections against updating or deleting existing entries.

### 2. Safe Transfers Under Concurrency

Sometimes multiple requests try to transfer money from the same wallet at the same time.

To handle this, the project uses:

- `transaction.atomic()` to keep transfer operations together.
- `select_for_update()` to lock wallet rows during a transfer.
- `.order_by("id")` to lock wallets in a consistent order.

This prevents two requests from spending the same available balance.

Consistent lock ordering also helps prevent deadlocks.

### 3. Idempotent Transfers

Imagine a user transfers ₹100, but the internet connection fails before the response arrives.

The user retries the same request.

Without idempotency, the money might be transferred twice.

This project uses an `Idempotency-Key` header to handle this situation.

**How it works:**

- First request: The transfer is processed and returns `201 Created`.
- Same request with the same key: The existing result is returned with `200 OK`.
- Same key with a different amount or wallet: The request is rejected with `409 Conflict`.

The project also creates a SHA-256 request hash to check whether the repeated request has the same details.

### 4. Multi-Tenant Data Isolation

Multiple companies can use the same application, but each company can access only its own wallets and transfers.

The project uses:

- Custom API key authentication.
- Tenant-based filtering in API views.
- Database constraints to prevent duplicate wallet references within a tenant.
- Unique idempotency keys for each tenant.

Each request is authenticated using the `X-API-Key` header.

### 5. API Key Hashing

API keys are stored as SHA-256 hashes instead of plain text.

When a tenant sends an API key:

1. Django receives the original key.
2. The application generates its SHA-256 hash.
3. The hash is compared with the value stored in the database.
4. If they match, the tenant is authenticated.

A Django data migration converts existing API keys into hashes.

Existing tenants can continue using their original API keys.

### 6. Wallet Types

The project supports two types of wallets:

* **USER:** A normal wallet. Its balance cannot go below zero.
* **SYSTEM_POOL:** A special funding wallet that can have a negative balance.

Tenants can create normal USER wallets through the API. The `account_type` field is read-only, so tenants cannot create SYSTEM_POOL wallets through the public wallet creation endpoint.

---

## Database Constraints

The project uses PostgreSQL constraints to protect important data.

| Constraint | Purpose |
|---|---|
| Unique tenant and owner reference | Prevents duplicate wallet references within a tenant |
| Unique tenant and idempotency key | Prevents duplicate transfer records for the same key |
| Balance check constraint | Prevents USER wallet balances from going below zero |

---

## Tech Stack

* **Programming Language:** Python 3.12
* **Backend:** Django, Django REST Framework
* **Database:** PostgreSQL
* **API Documentation:** OpenAPI 3.0, drf-spectacular, Swagger UI
* **Containerization:** Docker, Docker Compose
* **Deployment:** Render
* **Production Database:** Neon PostgreSQL
* **Server:** Gunicorn
* **Static Files:** WhiteNoise

---

## Project Structure

```text
├── config/
│   ├── settings.py          # Project settings and database configuration
│   └── urls.py              # Main URL routing
│
├── ledger/
│   ├── migrations/
│   │   └── 0004_hash_api_keys.py  # Converts existing API keys into hashes
│   │
│   ├── authentication.py    # API key hashing and tenant authentication
│   ├── models.py            # Tenant, Wallet, Transfer and LedgerEntry models
│   ├── serializers.py       # API input validation and response formatting
│   ├── urls.py              # Wallet and transfer URLs
│   ├── views.py             # Wallet and transfer business logic
│   └── tests.py             # Automated tests
│
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── manage.py
```

---

## Local Setup & Quickstart

### 1. Start the Project

Make sure Docker Desktop is running.

Start the containers:

```bash
docker compose up --build -d
```

Run database migrations:

```bash
docker compose exec web python manage.py migrate
```

### 2. Create a Tenant & System Pool Wallet

Open the Django shell to create a tenant and its funding wallet.

```bash
docker compose exec web python manage.py shell -c "
from ledger.models import Tenant, Wallet
from ledger.authentication import hash_api_key

# API key for local development
raw_api_key = 'acme_test_key'

# Create tenant with a hashed API key
tenant = Tenant.objects.create(
    name='Acme Corp',
    api_key=hash_api_key(raw_api_key)
)

# Create the tenant's SYSTEM_POOL wallet
pool = Wallet.objects.create(
    tenant=tenant,
    owner_reference='pool_main',
    account_type=Wallet.AccountType.SYSTEM_POOL
)

print('API Key:', raw_api_key)
print('Pool Wallet ID:', pool.id)
"
```

**Note:**
- The original API key is given to the tenant.
- Only its hash is stored in the database.
- `acme_test_key` is an example for local development.
- For real tenants, use a long, randomly generated API key and save it securely.

### 3. Open Swagger Documentation

Open this URL in your browser:

```text
http://localhost:8000/api/docs/
```

Click **Authorize** and enter:

```text
acme_test_key
```

You can now test the API directly from Swagger.

### 4. API Quickstart (cURL)

#### Create a User Wallet

**Endpoint:** `POST /api/wallets/`

```bash
curl -X POST http://localhost:8000/api/wallets/ \
  -H "X-API-Key: acme_test_key" \
  -H "Content-Type: application/json" \
  -d '{"owner_reference": "user_alice"}'
```

The API creates a normal USER wallet for the authenticated tenant.

#### Transfer Money

**Endpoint:** `POST /api/transfers/`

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

Replace the wallet IDs with the actual IDs returned by your API.

#### Check Wallet Balance

**Endpoint:** `GET /api/wallets/<wallet_id>/`

```bash
curl -X GET http://localhost:8000/api/wallets/<ALICE_WALLET_UUID>/ \
  -H "X-API-Key: acme_test_key"
```

---

## Running Tests

The project includes automated tests for:

- Tenant data isolation.
- Wallet creation permissions.
- Insufficient balance handling.
- SYSTEM_POOL transfers.
- Duplicate transfer prevention.
- Idempotency key conflicts (`409 Conflict`).
- LedgerEntry update and delete protections.
- API documentation.
- Concurrent transfers and double-spending prevention.

Run the complete test suite:

```bash
docker compose exec web python manage.py test
```

For more detailed output:

```bash
docker compose exec web python manage.py test ledger.tests --verbosity 2
```

---

## Deployment

The application is deployed using Render and Neon PostgreSQL.

The deployment setup includes:

- **GitHub:** Stores the project source code.
- **Render:** Runs the Django application.
- **Neon:** Provides the production PostgreSQL database.
- **Gunicorn:** Runs the Django application in production.

Environment variables are used to configure the production database, Django secret key and other settings.

The `0004_hash_api_keys` migration converts existing tenant API keys into hashes in the database.

---

## API Key Security

The application does not store tenant API keys as plain text.

Instead, it stores their SHA-256 hashes.

The original API key is still used when sending requests through Swagger or cURL. Django hashes the incoming key before checking the database.

This means a person who only gets a database copy cannot directly use the stored hash as the original API key.

The public recruiter demo key remains available for testing:

```text
demo_live_key
```

Since this key is publicly shared, it should only be used with isolated demo data.

---