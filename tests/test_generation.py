import copy

import pytest
from aegis.data import generate, validate


@pytest.fixture(scope="module")
def generated():
    return generate()


def test_deterministic_relational_generation_and_hidden_truth(generated):
    version, data, oracle = generated
    manifest = validate(data)
    second_version, second, _ = generate()
    assert version == second_version
    assert manifest["checksum"] == validate(second)["checksum"]
    assert manifest["row_counts"]["orders"] == 6000
    assert len(data["calendar"]) >= 1460
    assert "interventions" in oracle
    assert all("interventions" not in row for rows in data.values() for row in rows)


@pytest.mark.parametrize(
    "corruption", ["over_refund", "unknown_customer", "negative_stock", "bad_payment"]
)
def test_bad_inputs_rejected_before_loading(generated, corruption):
    data = copy.deepcopy(generated[1])
    if corruption == "over_refund":
        data["returns"][0]["refund_amount"] *= 100000
    if corruption == "unknown_customer":
        data["orders"][0]["customer_id"] = "nonexistent"
    if corruption == "negative_stock":
        data["inventory"][0]["on_hand"] = -1
    if corruption == "bad_payment":
        data["payments"][0]["amount"] += 1
    with pytest.raises(ValueError):
        validate(data)
