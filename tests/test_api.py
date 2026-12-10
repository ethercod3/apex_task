import json
import logging
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select

from app.core.logging import JsonFormatter, request_id_context
from app.credits.models import Operation, Payment
from app.credits.schemas import MAX_CREDITS
from app.generations.models import Generation


def balance(client, user_id):
    response = client.get("/balance", params={"user_id": user_id})
    assert response.status_code == 200
    result = response.json()
    assert result["balance"] == sum(operation["amount"] for operation in result["operations"])
    return result


def create(client, user_id):
    response = client.post("/generations", json={"user_id": user_id})
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "pending"
    return response.json()


def test_unknown_user_has_zero_balance(client, user_id):
    assert balance(client, user_id) == {"user_id": user_id, "balance": 0, "operations": []}


@pytest.mark.parametrize("amount", [0, -1, 1.5, "10", True, MAX_CREDITS + 1])
def test_invalid_topup_amount(client, user_id, amount):
    response = client.post(
        "/topup", json={"user_id": user_id, "payment_id": str(uuid4()), "amount": amount}
    )
    assert response.status_code == 422
    assert balance(client, user_id)["operations"] == []


@pytest.mark.parametrize("amount", [0, 9])
def test_insufficient_credits(client, engine, user_id, fund, amount):
    if amount:
        fund(amount)
    assert client.post("/generations", json={"user_id": user_id}).status_code == 402
    result = balance(client, user_id)
    assert result["balance"] == amount
    assert not any(operation["kind"] == "debit" for operation in result["operations"])
    with engine.connect() as connection:
        assert (
            connection.scalar(
                select(func.count()).select_from(Generation).where(Generation.user_id == user_id)
            )
            == 0
        )


def test_duplicate_payment_is_not_credited_twice(client, user_id, fund):
    payment_id = str(uuid4())
    first = fund(25, payment_id=payment_id)
    create(client, user_id)
    second = fund(25, payment_id=payment_id)
    assert first["credited"] is True
    assert second["credited"] is False
    assert second["balance"] == 15
    result = balance(client, user_id)
    assert len(result["operations"]) == 2
    assert [operation["amount"] for operation in result["operations"]] == [25, -10]


@pytest.mark.parametrize("change", ["amount", "user_id"])
def test_duplicate_payment_with_changed_parameters_conflicts(client, user_id, fund, change):
    payment_id = str(uuid4())
    fund(10, payment_id=payment_id)
    payload = {"user_id": user_id, "payment_id": payment_id, "amount": 10}
    payload[change] += 1
    response = client.post("/topup", json=payload)
    assert response.status_code == 409
    assert balance(client, user_id)["balance"] == 10
    if change == "user_id":
        assert balance(client, payload["user_id"])["operations"] == []


def test_failure_refunds_credits(client, user_id, fund):
    fund(25)
    generation = create(client, user_id)
    assert balance(client, user_id)["balance"] == 15
    response = client.post(f"/generations/{generation['id']}/complete", json={"ok": False})
    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    result = balance(client, user_id)
    assert result["balance"] == 25
    assert [operation["kind"] for operation in result["operations"]] == ["topup", "debit", "refund"]
    assert (
        result["operations"][1]["generation_id"]
        == result["operations"][2]["generation_id"]
        == generation["id"]
    )


@pytest.mark.parametrize("ok", [True, False])
def test_complete_is_idempotent_and_rejects_conflicting_result(client, user_id, fund, ok):
    fund()
    generation = create(client, user_id)
    url = f"/generations/{generation['id']}/complete"
    first = client.post(url, json={"ok": ok})
    second = client.post(url, json={"ok": ok})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == ("done" if ok else "failed")
    assert client.post(url, json={"ok": not ok}).status_code == 409
    result = balance(client, user_id)
    assert result["balance"] == (0 if ok else 10)
    assert len(result["operations"]) == (2 if ok else 3)


def test_missing_generation_returns_404(client):
    assert client.post(f"/generations/{uuid4()}/complete", json={"ok": True}).status_code == 404


@pytest.mark.parametrize("ok", ["false", 0, None])
def test_complete_requires_boolean(client, user_id, fund, ok):
    fund()
    generation = create(client, user_id)
    assert (
        client.post(f"/generations/{generation['id']}/complete", json={"ok": ok}).status_code == 422
    )
    assert balance(client, user_id)["balance"] == 0


def test_balances_are_isolated(client, user_id, fund):
    fund(30)
    other_user = user_id + 1
    fund(20, target_user=other_user)
    create(client, user_id)
    assert balance(client, user_id)["balance"] == 20
    other = balance(client, other_user)
    assert other["balance"] == 20
    assert len(other["operations"]) == 1


def test_refund_after_large_topup_does_not_overflow(client, user_id, fund):
    fund(MAX_CREDITS)
    generation = create(client, user_id)
    fund(10)
    assert (
        client.post(f"/generations/{generation['id']}/complete", json={"ok": False}).status_code
        == 200
    )
    assert balance(client, user_id)["balance"] == MAX_CREDITS + 10


@pytest.mark.parametrize("operation", ["topup", "debit", "refund"])
def test_ledger_failure_rolls_back_whole_transaction(client, engine, user_id, fund, operation):
    fund(20)
    generation = create(client, user_id) if operation == "refund" else None
    before = balance(client, user_id)
    payment_id = str(uuid4())

    def fail_ledger_write(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO operations"):
            raise RuntimeError("simulated ledger failure")

    event.listen(engine, "before_cursor_execute", fail_ledger_write)
    try:
        if operation == "topup":
            response = client.post(
                "/topup", json={"user_id": user_id, "payment_id": payment_id, "amount": 10}
            )
        elif operation == "debit":
            response = client.post("/generations", json={"user_id": user_id})
        else:
            response = client.post(f"/generations/{generation['id']}/complete", json={"ok": False})
    finally:
        event.remove(engine, "before_cursor_execute", fail_ledger_write)

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    UUID(response.headers["x-request-id"])
    assert balance(client, user_id) == before
    with engine.connect() as connection:
        if operation == "topup":
            assert (
                connection.scalar(
                    select(Payment.payment_id).where(Payment.payment_id == payment_id)
                )
                is None
            )
        elif operation == "debit":
            assert (
                connection.scalar(
                    select(func.count())
                    .select_from(Generation)
                    .where(Generation.user_id == user_id)
                )
                == 0
            )
        else:
            assert (
                connection.scalar(
                    select(Generation.status).where(Generation.id == UUID(generation["id"]))
                )
                == "pending"
            )


def test_request_id_matches_json_log_on_success_and_error(client, user_id, caplog):
    caplog.set_level(logging.INFO, logger="app.requests")
    success = client.get("/health", headers={"X-Request-ID": "untrusted-client-input"})
    failure = client.post("/generations", json={"user_id": user_id})
    assert success.status_code == 200
    assert failure.status_code == 402
    ids = {success.headers["x-request-id"], failure.headers["x-request-id"]}
    assert len(ids) == 2
    for request_id in ids:
        UUID(request_id)
    assert request_id_context.get() is None
    records = [record for record in caplog.records if record.name == "app.requests"]
    assert {record.status_code for record in records} == {200, 402}
    logs = [json.loads(JsonFormatter().format(record)) for record in records]
    assert {record["request_id"] for record in logs} == ids
    assert all(record["message"] == "request_completed" for record in logs)


def test_history_has_only_one_debit_per_generation(client, engine, user_id, fund):
    fund()
    generation = create(client, user_id)
    with engine.connect() as connection:
        assert (
            connection.scalar(
                select(func.count())
                .select_from(Operation)
                .where(Operation.generation_id == UUID(generation["id"]))
            )
            == 1
        )
