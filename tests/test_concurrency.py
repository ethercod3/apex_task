from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.credits.models import Account
from app.generations.models import Generation


def run_contending_requests(engine, lock_statement, requests):
    """Hold a real row lock until both independent HTTP transactions are waiting in PostgreSQL."""
    with ThreadPoolExecutor(max_workers=2) as executor:
        with engine.begin() as blocker:
            blocker.execute(lock_statement)
            futures = [executor.submit(request) for request in requests]
            deadline = monotonic() + 5
            while monotonic() < deadline:
                with engine.connect() as observer:
                    waiting = observer.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database() "
                            "AND wait_event_type = 'Lock' AND state = 'active'"
                        )
                    )
                if waiting >= 2:
                    break
                sleep(0.02)
            else:
                pytest.fail("Two concurrent database transactions never contended on the held lock")
        return [future.result(timeout=10) for future in futures]


def test_parallel_debits_cannot_overspend_postgresql(client, engine, user_id, fund):
    fund(10)
    responses = run_contending_requests(
        engine,
        select(Account).where(Account.user_id == user_id).with_for_update(),
        [lambda: client.post("/generations", json={"user_id": user_id}) for _ in range(2)],
    )
    assert sorted(response.status_code for response in responses) == [201, 402]
    result = client.get("/balance", params={"user_id": user_id}).json()
    assert result["balance"] == 0
    assert [operation["amount"] for operation in result["operations"]] == [10, -10]
    with engine.connect() as connection:
        assert (
            connection.scalar(
                select(func.count()).select_from(Generation).where(Generation.user_id == user_id)
            )
            == 1
        )


@pytest.mark.parametrize("conflicting", [False, True])
def test_parallel_complete_is_atomic(client, engine, user_id, fund, conflicting):
    fund()
    generation = client.post("/generations", json={"user_id": user_id}).json()
    url = f"/generations/{generation['id']}/complete"
    responses = run_contending_requests(
        engine,
        select(Generation).where(Generation.id == UUID(generation["id"])).with_for_update(),
        [
            lambda: client.post(url, json={"ok": False}),
            lambda: client.post(url, json={"ok": conflicting}),
        ],
    )
    assert sorted(response.status_code for response in responses) == (
        [200, 409] if conflicting else [200, 200]
    )
    winner = next(response.json() for response in responses if response.status_code == 200)
    refunded = winner["status"] == "failed"
    result = client.get("/balance", params={"user_id": user_id}).json()
    assert result["balance"] == (10 if refunded else 0)
    assert sum(operation["kind"] == "refund" for operation in result["operations"]) == int(refunded)


@pytest.mark.parametrize("same_user", [True, False])
def test_parallel_payment_id_is_globally_unique(client, user_id, same_user):
    barrier = Barrier(2)
    payment_id = str(uuid4())

    def topup(target_user):
        barrier.wait(timeout=5)
        return client.post(
            "/topup", json={"user_id": target_user, "payment_id": payment_id, "amount": 20}
        )

    users = [user_id, user_id if same_user else user_id + 1]
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(topup, target_user) for target_user in users]
        responses = [future.result(timeout=15) for future in futures]
    assert sorted(response.status_code for response in responses) == (
        [200, 200] if same_user else [200, 409]
    )
    assert sum(response.json().get("credited", False) for response in responses) == 1
    balances = [
        client.get("/balance", params={"user_id": target_user}).json() for target_user in set(users)
    ]
    assert sum(result["balance"] for result in balances) == 20
    assert sum(len(result["operations"]) for result in balances) == 1
