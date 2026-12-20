from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def _abort_if_production() -> None:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    if app_env in {"production", "prod"}:
        print("Refusing to seed dev data when APP_ENV is production.", file=sys.stderr)
        sys.exit(1)


def _ensure_sqs_queues() -> None:
    queue_url = os.getenv("COURIER_QUEUE_URL", "http://localhost:4566/000000000000/courier-events")
    endpoint = queue_url.rsplit("/", 2)[0]
    region = os.getenv("AWS_REGION", "af-south-1")
    sqs = boto3.client(
        "sqs",
        region_name=region,
        endpoint_url=endpoint,
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    )

    queue_pairs = [
        ("courier-events", "courier-events-dlq"),
        ("chat-events", "chat-events-dlq"),
    ]
    for main_name, dlq_name in queue_pairs:
        dlq_resp = sqs.create_queue(QueueName=dlq_name)
        dlq_arn = sqs.get_queue_attributes(
            QueueUrl=dlq_resp["QueueUrl"],
            AttributeNames=["QueueArn"],
        )["Attributes"]["QueueArn"]
        sqs.create_queue(
            QueueName=main_name,
            Attributes={
                "VisibilityTimeout": "60",
                "ReceiveMessageWaitTimeSeconds": "20",
                "RedrivePolicy": json.dumps(
                    {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": "5"}
                ),
            },
        )
        print(f"Ensured SQS queue pair: {main_name} -> {dlq_name}")


def _post_wiremock_mapping(base_url: str, mapping: dict[str, Any]) -> None:
    data = json.dumps(mapping).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/__admin/mappings",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()


def _seed_mock_apis() -> None:
    mappings = [
        (
            os.getenv("CATALOG_API_URL", "http://localhost:9001"),
            {
                "request": {"method": "GET", "urlPath": "/catalog/categories"},
                "response": {
                    "status": 200,
                    "headers": {"Content-Type": "application/json"},
                    "jsonBody": {
                        "categories": [
                            {"id": "shoes", "name": "Shoes"},
                            {"id": "apparel", "name": "Apparel"},
                            {"id": "accessories", "name": "Accessories"},
                        ]
                    },
                },
            },
        ),
        (
            os.getenv("INVENTORY_API_URL", "http://localhost:9002"),
            {
                "request": {"method": "GET", "urlPathPattern": "/stock/SKU123.*"},
                "response": {
                    "status": 200,
                    "headers": {"Content-Type": "application/json"},
                    "jsonBody": {
                        "sku": "SKU123",
                        "variant": "42-BLACK",
                        "available": 12,
                        "warehouse": "NBO-1",
                    },
                },
            },
        ),
        (
            os.getenv("OMS_API_URL", "http://localhost:9003"),
            {
                "request": {"method": "GET", "urlPath": "/orders"},
                "response": {
                    "status": 200,
                    "headers": {"Content-Type": "application/json"},
                    "jsonBody": {
                        "orders": [
                            {
                                "order_id": "A1B2C3",
                                "owner_id": "u_1042",
                                "status": "shipped",
                            }
                        ]
                    },
                },
            },
        ),
        (
            os.getenv("COURIER_API_URL", "http://localhost:9004"),
            {
                "request": {"method": "GET", "urlPathPattern": "/orders/.*/shipment"},
                "response": {
                    "status": 200,
                    "headers": {"Content-Type": "application/json"},
                    "jsonBody": {
                        "tracking_number": "TRK-KE-0001",
                        "courier": "DemoExpress",
                        "status": "shipped",
                        "eta": "2026-12-22",
                    },
                },
            },
        ),
    ]

    for base_url, mapping in mappings:
        try:
            _post_wiremock_mapping(base_url, mapping)
            print(f"Seeded WireMock stub: {base_url}")
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"Skipped WireMock stub {base_url}: {exc}", file=sys.stderr)


def main() -> None:
    _abort_if_production()
    try:
        _ensure_sqs_queues()
    except (BotoCoreError, ClientError) as exc:
        print(f"Skipped SQS queue setup: {exc}", file=sys.stderr)
    _seed_mock_apis()


if __name__ == "__main__":
    main()
