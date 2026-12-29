"""Model adapter. The agent only needs `classify`, so the tests run offline.

OfflineModel is deterministic (keyword rules), used for tests and the local demo.
BedrockModel calls a Bedrock model through the Converse API when ORDERS_MODEL_PROVIDER=bedrock
(the AgentCore Runtime container would call it). It needs AWS credentials and is not used in tests.
"""

from __future__ import annotations

from typing import Protocol

from app.config import Settings
from app.tools import find_order_id

INTENTS = ("order_status", "return_policy", "other")
STATUS_WORDS = ("where", "status", "track", "arrive", "delivery", "deliver", "shipped", "order")
RETURN_WORDS = ("return", "refund", "policy", "send back")


class ChatModel(Protocol):
    name: str

    def classify(self, message: str) -> str: ...


class OfflineModel:
    name = "offline-rules-v1"

    def classify(self, message: str) -> str:
        text = message.lower()
        if find_order_id(message):
            return "order_status"
        if any(word in text for word in RETURN_WORDS):
            return "return_policy"
        if any(word in text for word in STATUS_WORDS):
            return "order_status"
        return "other"


class BedrockModel:
    """Classifies with a Bedrock model via Converse. Needs AWS credentials; not used in tests."""

    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def classify(self, message: str) -> str:
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text":
                f"Classify the shopper message as one of {', '.join(INTENTS)}. Reply with the label only.\n\n{message}"}]}],
            inferenceConfig={"maxTokens": 10, "temperature": 0},
        )
        answer = resp["output"]["message"]["content"][0]["text"].strip().lower()
        return answer if answer in INTENTS else "other"


def build_model(settings: Settings) -> ChatModel:
    if settings.model_provider == "bedrock":
        return BedrockModel(settings)
    return OfflineModel()
