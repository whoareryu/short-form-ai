"""메타 웹훅 본문(object=instagram). 쓰는 필드만 적고 모르는 필드는 무시한다. 모양이 틀린 항목은 mappers가 건너뛴다."""

from typing import Any

from pydantic import BaseModel, Field


class IdRef(BaseModel):
    id: str = ""


class CommentValue(BaseModel):
    id: str = ""
    text: str = ""
    from_: IdRef = Field(default_factory=IdRef, alias="from")


class Change(BaseModel):
    field: str = ""
    value: dict[str, Any] = Field(default_factory=dict)  # 필드마다 모양이 달라 comments일 때만 CommentValue로 읽는다


class Message(BaseModel):
    mid: str = ""
    text: str = ""
    is_echo: bool = False


class Messaging(BaseModel):
    sender: IdRef = Field(default_factory=IdRef)
    message: Message | None = None  # 읽음·반응 등 message가 없는 이벤트는 넘긴다


class Entry(BaseModel):
    # 항목마다 따로 읽어 잘못된 항목 하나가 나머지를 버리지 않게 한다(mappers)
    changes: list[dict[str, Any]] = Field(default_factory=list)
    messaging: list[dict[str, Any]] = Field(default_factory=list)


class WebhookBody(BaseModel):
    entry: list[dict[str, Any]] = Field(default_factory=list)
