"""숏폼 글(post)의 입출력 형식. 작업자 결과·고치기 요청·숏폼 목록이 함께 쓴다. 규칙은 도메인 Post가 정한다."""

import logging
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, WrapValidator, model_validator

from apps.editing.app.dtos.text import Text
from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects import post as p
from apps.editing.domain.value_objects.post import Post, PostSection

logger = logging.getLogger(__name__)
_STRICT = ConfigDict(extra="forbid")
HASHTAG_PATTERN = r"^[^\s#\u0000-\u001f\u007f-\u009f]+$"


class PostSectionDto(BaseModel):
    model_config = _STRICT
    heading: Annotated[Text, Field(min_length=1, max_length=p.MAX_HEADING)]
    text: Annotated[Text, Field(min_length=1, max_length=p.MAX_SECTION_TEXT)]


class PostDto(BaseModel):
    """해시태그는 `#` 없이 쓴다(화면이 붙인다)."""

    model_config = _STRICT
    title: Annotated[Text, Field(min_length=1, max_length=p.MAX_TITLE)]
    caption: Annotated[Text, Field(min_length=1, max_length=p.MAX_CAPTION)]
    # pattern을 JSON Schema에 남기려고 Text 대신 str을 쓴다. 공백·#·제어 문자(Cc, NUL 포함)를 막고 ZWJ는 허용한다
    hashtags: Annotated[list[Annotated[str, Field(min_length=1, max_length=p.MAX_HASHTAG, pattern=HASHTAG_PATTERN)]],
                        Field(max_length=p.MAX_HASHTAGS)]
    body: Annotated[Text, Field(min_length=1, max_length=p.MAX_BODY)] | None = None
    sections: Annotated[list[PostSectionDto], Field(min_length=1, max_length=p.MAX_SECTIONS)] | None = None

    @model_validator(mode="after")
    def _domain_rules(self):
        try:
            self.to_post()
        except InvalidValue as e:
            raise ValueError(str(e)) from e  # pydantic은 ValueError만 검증 오류로 모은다
        return self

    def to_post(self) -> Post:
        sections = None if self.sections is None else [PostSection(s.heading, s.text) for s in self.sections]
        return Post(self.title, self.caption, self.hashtags, self.body, sections)

    @classmethod
    def of(cls, post: Post) -> "PostDto":
        sections = None if post.sections is None else [PostSectionDto(heading=s.heading, text=s.text)
                                                        for s in post.sections]
        return cls(title=post.title, caption=post.caption, hashtags=list(post.hashtags), body=post.body,
                   sections=sections)


_KNOWN_KEYS = set(PostDto.model_fields) | set(PostSectionDto.model_fields)


def _mask(loc: tuple) -> tuple:
    """작업자가 보낸 모르는 키 이름(extra_forbidden)은 로그에 남기지 않고 ?로 가린다. 번호는 그대로 둔다."""
    return tuple(part if isinstance(part, int) or part in _KNOWN_KEYS else "?" for part in loc)


def _drop_invalid(value: Any, handler) -> PostDto | None:
    """작업자 결과의 글은 덤이다. 형식이 틀리면 영상 결과를 살리고 글만 버린다(받은 원문은 로그에 남기지 않는다)."""
    try:
        return handler(value)
    except ValidationError as e:
        errors = [(_mask(err["loc"]), err["type"]) for err in e.errors(include_url=False, include_context=False,
                                                                        include_input=False)]
        logger.warning("작업자 결과의 post가 형식에 맞지 않아 버린다: %s", errors)
        return None


# 작업자 결과의 선택 키 post. 스키마는 PostDto와 같고, 틀리면 None이 된다
OptionalWorkerPost = Annotated[PostDto | None, WrapValidator(_drop_invalid)]
