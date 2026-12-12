import json
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ALICE_ID = "16b0eb60-8c62-4235-b91e-a97ac203795f"
BOB_ID = "ca29f12b-36c7-4420-9826-a6e288ab2ef1"

BASE_URL = "http://localhost:8000"
API_KEY = "swiggy_test_key"
START_BARRIER = threading.Barrier(10)


def decode_response(body):
    text = body.decode("utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def response_message(body):
    payload = decode_response(body)
    if isinstance(payload, dict):
        return payload.get("message") or payload.get("detail") or json.dumps(payload)
    return payload


def post_transfer(number):
    data = json.dumps(
        {
            "from_wallet_id": ALICE_ID,
            "to_wallet_id": BOB_ID,
            "amount": "500.00",
        }
    ).encode("utf-8")
    request = Request(
        f"{BASE_URL}/api/transfers/",
        data=data,
        headers={
            "X-API-Key": API_KEY,
            "Content-Type": "application/json",
            "Idempotency-Key": f"race_{number}",
        },
        method="POST",
    )

    START_BARRIER.wait()
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, response_message(response.read())
    except HTTPError as error:
        return error.code, response_message(error.read())
    except URLError as error:
        return "N/A", str(error.reason)


def get_wallet_balance(wallet_id):
    request = Request(
        f"{BASE_URL}/api/wallets/{wallet_id}/",
        headers={"X-API-Key": API_KEY},
        method="GET",
    )
    try:
        with urlopen(request, timeout=30) as response:
            wallet = decode_response(response.read())
            if isinstance(wallet, dict):
                return response.status, wallet.get("balance", wallet)
            return response.status, wallet
    except HTTPError as error:
        return error.code, response_message(error.read())
    except URLError as error:
        return "N/A", str(error.reason)


def main():
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(post_transfer, number) for number in range(1, 11)]
        for number, future in enumerate(futures, start=1):
            status_code, message = future.result()
            print(f"race_{number}: HTTP {status_code} - {message}")

    alice_status, alice_balance = get_wallet_balance(ALICE_ID)
    bob_status, bob_balance = get_wallet_balance(BOB_ID)
    print(f"Alice balance (HTTP {alice_status}): {alice_balance}")
    print(f"Bob balance (HTTP {bob_status}): {bob_balance}")


if __name__ == "__main__":
    main()
