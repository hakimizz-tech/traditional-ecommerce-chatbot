from chatbot.adapters.outbound.queue import sqs_publisher


def test_local_endpoint_uses_development_credentials(monkeypatch) -> None:
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    captured: dict[str, object] = {}

    def fake_client(service_name: str, **kwargs: object) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(sqs_publisher.boto3, "client", fake_client)
    publisher = sqs_publisher.SqsEventPublisher(
        courier_queue_url="http://localhost:4566/000000000000/courier-events",
        events_queue_url="http://localhost:4566/000000000000/chat-events",
    )

    publisher._get_client("http://localhost:4566/000000000000/courier-events")

    assert captured["endpoint_url"] == "http://localhost:4566"
    assert captured["aws_access_key_id"] == "test"
    assert captured["aws_secret_access_key"] == captured["aws_access_key_id"]


def test_aws_endpoint_uses_default_credential_chain(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_client(service_name: str, **kwargs: object) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(sqs_publisher.boto3, "client", fake_client)
    publisher = sqs_publisher.SqsEventPublisher(
        courier_queue_url="https://sqs.af-south-1.amazonaws.com/123456789012/courier-events",
        events_queue_url="https://sqs.af-south-1.amazonaws.com/123456789012/chat-events",
    )

    publisher._get_client("https://sqs.af-south-1.amazonaws.com/123456789012/courier-events")

    assert captured["endpoint_url"] is None
    assert "aws_access_key_id" not in captured
    assert "aws_secret_access_key" not in captured
