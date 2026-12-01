"""Seeded relational retail data. Hidden interventions are written only to a local oracle."""

import hashlib
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import numpy as np
from faker import Faker

PROFILES = {"small": (1000, 200, 6000), "medium": (25000, 2000, 150000)}
GENERATOR_VERSION = "1.0.0"


def money(value: float) -> Decimal:
    return Decimal(str(round(float(value), 4)))


def generate(
    seed: int = 42, profile: str = "small", end: date = date(2025, 12, 31)
) -> tuple[UUID, dict[str, list[dict[str, Any]]], dict]:
    if profile not in PROFILES:
        raise ValueError("Supported profiles: small, medium")
    nc, np_, no = PROFILES[profile]
    config = {
        "seed": seed,
        "profile": profile,
        "end": end.isoformat(),
        "version": GENERATOR_VERSION,
    }
    version = uuid5(NAMESPACE_URL, json.dumps(config, sort_keys=True))
    rng = np.random.default_rng(seed)
    fake = Faker("en_GB")
    fake.seed_instance(seed)
    start = date(end.year - 3, 1, 1)
    start_dt = datetime.combine(start, datetime.min.time(), UTC)
    end_dt = datetime.combine(end, datetime.max.time(), UTC)
    data: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def uid(kind: str, number: int) -> UUID:
        return uuid5(version, f"{kind}:{number}")

    def add(table: str, **row: Any) -> None:
        data[table].append({"dataset_version": version, **row})

    countries = [
        ("AE", "United Arab Emirates", "AED", "Asia/Dubai", 1.0),
        ("SA", "Saudi Arabia", "SAR", "Asia/Riyadh", 0.9795),
        ("GB", "United Kingdom", "GBP", "Europe/London", 4.65),
    ]
    dates = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    fx: dict[tuple[date, str], Decimal] = {}
    for code, name, currency, timezone, base in countries:
        add("countries", country_code=code, name=name, currency_code=currency, timezone=timezone)
        add(
            "warehouses",
            warehouse_id=uid("warehouse", len(data["warehouses"])),
            country_code=code,
            name=f"NovaMart {code} fulfillment",
            nominal_daily_capacity=500,
        )
        for i, day in enumerate(dates):
            rate = money(base * (1 + (0.025 * np.sin(i / 180) if currency == "GBP" else 0)))
            fx[day, currency] = rate
            add("fx_rates", date=day, currency_code=currency, aed_per_unit=rate)
            add(
                "country_calendar",
                country_code=code,
                date=day,
                holiday_name="New Year" if day.month == day.day == 1 else None,
                is_business_day=day.weekday() < 5,
                season_tag="year_end" if day.month in (11, 12) else None,
            )
    for day in dates:
        add("calendar", date=day, year=day.year, month=day.month, weekday=day.weekday())
    for i, name in enumerate(["Electronics", "Home & Living", "Fashion", "Wellness", "Outdoors"]):
        add("categories", category_id=uid("category", i), name=name, parent_category_id=None)
    for i in range(10):
        add(
            "suppliers",
            supplier_id=uid("supplier", i),
            name=f"Synthetic supplier {i + 1}",
            country_code=countries[i % 3][0],
            standard_lead_days=7 + i % 5,
        )
    prices = rng.lognormal(4.8, 0.65, np_)
    for i in range(np_):
        add(
            "products",
            product_id=uid("product", i),
            category_id=uid("category", i % 5),
            supplier_id=uid("supplier", i % 10),
            sku=f"NOVA-{i:05d}",
            name=f"{data['categories'][i % 5]['name']} item {i + 1}",
            launched_at=start_dt - timedelta(days=30),
            base_cost_aed=money(prices[i] * 0.55),
        )
    risk = rng.beta(2, 4, nc)
    propensity = rng.gamma(1.5, 1, nc)
    customer_country = rng.choice(3, nc, p=[0.4, 0.35, 0.25])
    for i in range(nc):
        add(
            "customers",
            customer_id=uid("customer", i),
            country_code=countries[int(customer_country[i])][0],
            fictional_name=fake.name(),
            synthetic_contact=f"customer-{i}@novamart.example.invalid",
            registered_at=start_dt - timedelta(days=int(rng.integers(1, 365))),
            acquisition_channel=["search", "social", "organic"][i % 3],
        )
    day_weights = np.array(
        [1 + 0.22 * np.cos(2 * np.pi * (d.timetuple().tm_yday - 335) / 365.25) for d in dates]
    )
    decline_start = end - timedelta(days=89)
    day_weights *= np.array([0.65 if d >= decline_start else 1.0 for d in dates])
    day_indices = np.sort(rng.choice(len(dates), no, p=day_weights / day_weights.sum()))
    product_weights = 1 / np.power(np.arange(np_) + 1, 0.65)
    stock: dict[tuple[int, int], int] = defaultdict(lambda: 10000)
    for country in range(3):
        for product in range(np_):
            stock[country, product] = 10000
            add(
                "inventory_movements",
                movement_id=uid("opening", country * np_ + product),
                product_id=uid("product", product),
                warehouse_id=uid("warehouse", country),
                occurred_at=start_dt,
                quantity_delta=10000,
                movement_type="opening",
                order_item_id=None,
            )
    item_num = 0
    for n, day_idx in enumerate(day_indices):
        day = dates[int(day_idx)]
        recent = day >= decline_start
        weights = propensity * (1 - risk * 0.85 if recent else 1)
        c = int(rng.choice(nc, p=weights / weights.sum()))
        country = int(customer_country[c])
        code, _, currency, _, _ = countries[country]
        when = datetime.combine(day, datetime.min.time(), UTC) + timedelta(
            hours=12, minutes=int(rng.integers(0, 600))
        )
        completed = rng.random() > 0.035
        oid = uid("order", n)
        delay = int(rng.poisson(2 + 8 * risk[c])) + 1
        delivered = when + timedelta(days=delay)
        shipid = uid("shipment", n)
        add(
            "orders",
            order_id=oid,
            customer_id=uid("customer", c),
            country_code=code,
            ordered_at=when,
            completed_at=when + timedelta(minutes=5) if completed else None,
            status="completed" if completed else "cancelled",
            currency_code=currency,
            shipping_amount=money(0),
            tax_amount=money(0),
        )
        total = Decimal(0)
        item_count = int(rng.choice([1, 2, 3, 4], p=[0.2, 0.4, 0.3, 0.1]))
        pweights = product_weights.copy()
        if recent:
            pweights[np.arange(np_) % 5 == 0] *= 0.35
        for _ in range(item_count):
            p = int(rng.choice(np_, p=pweights / pweights.sum()))
            quantity = int(rng.choice([1, 2, 3], p=[0.85, 0.12, 0.03]))
            price = money(prices[p] / float(fx[day, currency]))
            discount = money(
                float(price * quantity) * float(rng.choice([0, 0.05, 0.1], p=[0.7, 0.2, 0.1]))
            )
            iid = uid("item", item_num)
            add(
                "order_items",
                order_item_id=iid,
                order_id=oid,
                product_id=uid("product", p),
                quantity=quantity,
                unit_price=price,
                discount_amount=discount,
                unit_cost_aed=money(prices[p] * 0.55),
            )
            total += price * quantity - discount
            if completed:
                stock[country, p] -= quantity
                add(
                    "inventory_movements",
                    movement_id=uid("sale", item_num),
                    product_id=uid("product", p),
                    warehouse_id=uid("warehouse", country),
                    occurred_at=when,
                    quantity_delta=-quantity,
                    movement_type="sale",
                    order_item_id=iid,
                )
                add("shipment_items", shipment_id=shipid, order_item_id=iid, quantity=quantity)
                if delivered <= end_dt and rng.random() < 0.08:
                    add(
                        "customer_reviews",
                        review_id=uid("review", item_num),
                        customer_id=uid("customer", c),
                        order_item_id=iid,
                        reviewed_at=delivered,
                        rating=max(1, min(5, 5 - delay // 3)),
                        fictional_text=None,
                    )
                if rng.random() < (0.12 if recent else 0.04):
                    requested = when + timedelta(days=delay + 2)
                    refunded = requested + timedelta(days=3)
                    if requested <= end_dt:
                        add(
                            "returns",
                            return_id=uid("return", item_num),
                            order_item_id=iid,
                            quantity=quantity,
                            refund_amount=price * quantity - discount,
                            requested_at=requested,
                            refunded_at=refunded if refunded <= end_dt else None,
                            status="refunded" if refunded <= end_dt else "requested",
                            reason="quality" if recent else "changed_mind",
                        )
            item_num += 1
        if completed:
            add(
                "payments",
                payment_id=uid("payment", n),
                order_id=oid,
                status="captured",
                amount=total,
                currency_code=currency,
                processed_at=when + timedelta(minutes=1),
                method="synthetic_card",
            )
            add(
                "shipments",
                shipment_id=shipid,
                order_id=oid,
                warehouse_id=uid("warehouse", country),
                dispatched_at=when,
                promised_at=when + timedelta(days=3),
                delivered_at=delivered if delivered <= end_dt else None,
                status="delivered" if delivered <= end_dt else "in_transit",
            )
        add(
            "customer_sessions",
            session_id=uid("session", n),
            customer_id=uid("customer", c),
            country_code=code,
            started_at=when - timedelta(minutes=10),
            duration_seconds=int(rng.integers(60, 1800)),
            channel="web",
            converted_order_id=oid if completed else None,
        )
        if delay > 5 and when + timedelta(days=5) <= end_dt and completed:
            opened = when + timedelta(days=5)
            add(
                "support_tickets",
                ticket_id=uid("ticket", n),
                customer_id=uid("customer", c),
                order_id=oid,
                opened_at=opened,
                resolved_at=delivered if delivered <= end_dt else None,
                category="delivery",
                status="closed" if delivered <= end_dt else "open",
                satisfaction=2 if delivered <= end_dt else None,
            )
    for (country, p), on_hand in stock.items():
        add(
            "inventory",
            product_id=uid("product", p),
            warehouse_id=uid("warehouse", country),
            as_of=end_dt,
            on_hand=on_hand,
            reserved=0,
        )
    # Campaign observations are visible; intervention parameters below remain evaluator-only.
    for c, (code, _, currency, _, _) in enumerate(countries):
        for year in range(start.year, end.year + 1):
            cid = uid("campaign", c * 10 + year - start.year)
            add(
                "marketing_campaigns",
                campaign_id=cid,
                country_code=code,
                channel="social",
                starts_at=datetime(year, 1, 1, tzinfo=UTC),
                ends_at=datetime(year, 12, 31, 23, 59, tzinfo=UTC),
                budget_amount=money(50000),
                currency_code=currency,
            )
            add(
                "business_targets",
                target_id=uid("target", c * 10 + year - start.year),
                country_code=code,
                category_id=None,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                metric="net_sales",
                target_value=money(1000000),
                currency_code="AED",
            )
    oracle = {
        "config": config,
        "dataset_version": str(version),
        "interventions": [
            {
                "start": decline_start.isoformat(),
                "order_intensity_multiplier": 0.65,
                "electronics_weight_multiplier": 0.35,
                "return_probability_before": 0.04,
                "return_probability_after": 0.12,
            }
        ],
        "limitations": [
            "Marketing events and stockout-driven demand are not yet generated; do not claim their effects."
        ],
    }
    return version, dict(data), oracle


def validate(data: dict[str, list[dict]]) -> dict:
    from aegis.schema import TABLES

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError(message)

    versions = {row["dataset_version"] for rows in data.values() for row in rows}
    require(len(versions) == 1, "Mixed dataset versions")
    indexes = {
        table: {row[key.split()[0]] for row in data.get(table, [])}
        for table, (key, _, _) in TABLES.items()
    }
    for table, (_key, _, references) in TABLES.items():
        rows = data.get(table, [])
        require(len(indexes[table]) == len(rows), f"Duplicate primary key in {table}")
        for row in rows:
            for column, other, _ in references:
                require(
                    row.get(column) is None or row[column] in indexes[other],
                    f"Invalid foreign key {table}.{column}",
                )
    orders = {r["order_id"]: r for r in data["orders"]}
    customers = {r["customer_id"]: r for r in data["customers"]}
    items = {r["order_item_id"]: r for r in data["order_items"]}
    for order in orders.values():
        require(order["customer_id"] in customers, "Unknown customer")
        require(
            order["ordered_at"] >= customers[order["customer_id"]]["registered_at"],
            "Order predates registration",
        )
        require(
            order["status"] != "completed"
            or (order["completed_at"] is not None and order["completed_at"] >= order["ordered_at"]),
            "Invalid completion time",
        )
    order_amounts: dict[UUID, Decimal] = defaultdict(Decimal)
    for item in items.values():
        require(item["quantity"] > 0 and item["unit_price"] >= 0, "Invalid item quantity or price")
        require(
            0 <= item["discount_amount"] <= item["quantity"] * item["unit_price"],
            "Invalid discount",
        )
        order_amounts[item["order_id"]] += (
            item["quantity"] * item["unit_price"] - item["discount_amount"]
        )
    for payment in data.get("payments", []):
        require(
            payment["processed_at"] >= orders[payment["order_id"]]["ordered_at"],
            "Payment predates order",
        )
        require(
            payment["amount"] == order_amounts[payment["order_id"]], "Payment does not reconcile"
        )
    refunds: dict[UUID, Decimal] = defaultdict(Decimal)
    for row in data.get("returns", []):
        item = items[row["order_item_id"]]
        require(
            row["requested_at"] >= orders[item["order_id"]]["ordered_at"],
            "Return predates purchase",
        )
        require(0 < row["quantity"] <= item["quantity"], "Invalid returned quantity")
        require(
            row["refunded_at"] is None or row["refunded_at"] >= row["requested_at"],
            "Refund predates request",
        )
        refunds[row["order_item_id"]] += row["refund_amount"]
        require(
            refunds[row["order_item_id"]]
            <= item["quantity"] * item["unit_price"] - item["discount_amount"],
            "Refund exceeds item value",
        )
    movements: dict[tuple, int] = defaultdict(int)
    for movement in data["inventory_movements"]:
        movements[movement["product_id"], movement["warehouse_id"]] += movement["quantity_delta"]
    for row in data["inventory"]:
        require(row["on_hand"] >= 0, "Negative stock")
        require(
            row["on_hand"] == movements[row["product_id"], row["warehouse_id"]],
            "Stock ledger does not reconcile",
        )
    for shipment in data["shipments"]:
        require(
            shipment["dispatched_at"] >= orders[shipment["order_id"]]["ordered_at"],
            "Shipment predates order",
        )
        require(
            shipment["delivered_at"] is None
            or shipment["delivered_at"] >= shipment["dispatched_at"],
            "Delivery predates dispatch",
        )
    digest = hashlib.sha256(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()
    return {
        "row_counts": {t: len(rows) for t, rows in data.items()},
        "checksum": digest,
        "valid": True,
    }
