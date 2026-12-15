"""기획 데이터 스키마(docs/plans/commerce-ax-roadmap.md 3장)와 분류 체계·프롬프트 라이브러리 읽기.

원본은 pydantic(strict, extra="forbid", worker/llm/compose.py와 같은 방식). 분류 체계 값은 닫힌 목록
(studio/library/taxonomy.json)에 있는 것만 통과한다. 기획 하나 = JSON 파일 하나(studio/library/plans/<id>.json).
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

LIBRARY = Path(__file__).resolve().parent / "library"
TAXONOMY_PATH = LIBRARY / "taxonomy.json"
PROMPTS = LIBRARY / "prompts"
PLANS = LIBRARY / "plans"

MIN_EVIDENCE = 3  # 기획마다 근거 ID 최소 개수
DEVLOG_ACCOUNT = "@cutpick.devlog"  # 캐릭터 시리즈를 함께 올리는 계정(Q3 결정): AI 가상 캐릭터만
EVIDENCE_RE = re.compile(r"^(yt:[A-Za-z0-9_-]+|naver:\d+:\S.*)$")  # yt:VIDEO_ID, naver:<분야 cid>:<키워드>
PROMPT_REF_RE = r"^[a-z0-9][a-z0-9-]*@v[1-9][0-9]*$"  # 이름@v버전


@cache
def taxonomy(path: Path = TAXONOMY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def taxonomy_version() -> int:
    return taxonomy()["taxonomy_version"]


def taxonomy_values(dimension: str) -> list[str]:
    return list(taxonomy()["dimensions"][dimension]["values"])


def plan_values(dimension: str) -> list[str]:
    """기획에 쓸 수 있는 값: 태깅 전용(tag_only, 예: hook unclear)을 뺀다."""
    values = taxonomy()["dimensions"][dimension]["values"]
    return [k for k, v in values.items() if not v.get("tag_only")]


def _in(dimension: str, *, plan: bool = False):
    def check(value: str) -> str:
        allowed = plan_values(dimension) if plan else taxonomy_values(dimension)
        if value not in allowed:
            raise ValueError(f"{dimension}는 분류 체계 값({', '.join(allowed)}) 중 하나여야 한다: {value!r}")
        return value
    return AfterValidator(check)


def _evidence(value: str) -> str:
    if not EVIDENCE_RE.match(value):
        raise ValueError(f"근거 ID는 yt:<영상 ID> 또는 naver:<분야>:<키워드>여야 한다: {value!r}")
    return value


Hook = Annotated[str, _in("hook")]
PlanHook = Annotated[str, _in("hook", plan=True)]
Format = Annotated[str, _in("format")]
Beat = Annotated[str, _in("beat")]
Cta = Annotated[str, _in("cta")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]*$", max_length=80)]
PromptRef = Annotated[str, StringConstraints(pattern=PROMPT_REF_RE)]
EvidenceId = Annotated[str, AfterValidator(_evidence)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


# ---- 트렌드 항목(1A 수집 결과 + 1B 태깅) ----

class TrendItem(BaseModel):
    """studio/data/*.jsonl 한 줄(1A가 만든다). 로드맵 2장 예시의 필드만 읽고 나머지는 무시한다."""

    model_config = ConfigDict(extra="ignore")
    source: str
    id: str = Field(min_length=1)
    title: str = ""
    description: str = ""  # 로드맵 2장 '설명'. 1A 필드 이름이 다르면 맞춘다
    duration_s: float | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    channel_subs: int | None = None
    published_at: str | None = None
    category: str | None = None

    @property
    def evidence_id(self) -> str:
        return f"yt:{self.id}" if self.source == "youtube" else f"{self.source}:{self.id}"

    def rank_key(self) -> tuple[int, str]:
        """순위: API 원래 값 views, 같으면 published_at 최신. views_per_sub 같은 파생 지표는 YouTube 개발자 정책
        III.E.4.h(API 데이터로 새 지표 만들기 제한) 때문에 쓰지 않는다."""
        return (self.views or 0, self.published_at or "")


class TrendTags(_Strict):
    """외부 트렌드 태그: 메타데이터로 알 수 있는 훅·포맷·CTA만."""

    hook: Hook
    format: Format
    cta: Cta


# ---- 기획(concept·script·storyboard) ----

class Brand(_Strict):
    kind: Literal["virtual", "licensed"]  # licensed는 서면 허락과 그 브랜드가 준 자산만(1D rights.json)
    name: Name


class Product(_Strict):
    name: Name
    category: Name
    asset_ids: list[str] = Field(default_factory=list)


class Disclosure(_Strict):
    ai: Literal[True]  # 생성 콘텐츠는 늘 AI 표시(원칙 5)
    ad: bool
    affiliate: bool


class Concept(_Strict):
    id: Id
    taxonomy_version: int
    brand: Brand
    product: Product
    target: Text
    angle: Text
    hook: PlanHook
    format: Format
    cta: Cta
    evidence: list[EvidenceId] = Field(min_length=MIN_EVIDENCE)
    disclosure: Disclosure

    @model_validator(mode="after")
    def _rules(self):
        if self.taxonomy_version != taxonomy_version():
            raise ValueError(f"taxonomy_version이 {self.taxonomy_version}이다(지금 분류 체계는 {taxonomy_version()})")
        if len(set(self.evidence)) < MIN_EVIDENCE:
            raise ValueError(f"근거 ID가 서로 다른 것으로 {MIN_EVIDENCE}개 이상이어야 한다")
        return self


class Line(_Strict):
    beat: Beat
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    seconds: float = Field(gt=0, le=10)


class Script(_Strict):
    concept_id: Id
    prompt_ref: PromptRef
    lines: list[Line] = Field(min_length=2, max_length=12)


class Subject(_Strict):
    character: str | None = None  # 캐릭터 바이블 ID(ch-...)
    product: str | None = None
    background: str | None = None


class Shot(_Strict):
    n: int = Field(ge=1)
    beat: Beat
    seconds: float = Field(gt=0, le=10)
    camera: Literal["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "handheld"]
    subject: Subject
    render: Literal["still_motion", "i2v"]
    prompt_ref: PromptRef | None = None


class Storyboard(_Strict):
    concept_id: Id
    reference_id: str | None = None  # 권리 있는 레퍼런스(2A 이후). 없으면 None
    shots: list[Shot] = Field(min_length=2, max_length=12)

    @model_validator(mode="after")
    def _numbered(self):
        if [s.n for s in self.shots] != list(range(1, len(self.shots) + 1)):
            raise ValueError("샷 번호 n은 1부터 차례로 매긴다")
        return self


class PlanMeta(_Strict):
    """생성 기록. inputs는 생성 때 모델에게 준 근거 ID 목록이라 plan_check가 근거를 대조한다."""

    prompt_ref: PromptRef
    attempts: int = Field(ge=1, le=2)
    created_at: str
    inputs: list[EvidenceId]


class Plan(_Strict):
    concept: Concept
    script: Script
    storyboard: Storyboard
    meta: PlanMeta | None = None

    @model_validator(mode="after")
    def _linked(self):
        cid = self.concept.id
        if self.script.concept_id != cid or self.storyboard.concept_id != cid:
            raise ValueError("script·storyboard의 concept_id가 concept.id와 같아야 한다")
        return self


# ---- 캐릭터 바이블과 시리즈 ----

class Consent(_Strict):
    document: str = Field(min_length=1)  # 동의서 위치
    scope: str = Field(min_length=1)
    expires: str = Field(min_length=1)


class Look(_Strict):
    hair: Text
    outfit: Text
    palette: list[Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]] = Field(min_length=1)


class CharacterDisclosure(_Strict):
    """영상 내내 'AI 캐릭터' 배지와 캡션 첫 줄 안내(Q3 결정, 원칙 5)."""

    badge: Literal["AI 캐릭터"]
    caption_first_line: Literal[True]


class Character(_Strict):
    id: Annotated[str, StringConstraints(pattern=r"^ch-[a-z0-9-]+$")]
    kind: Literal["ai_virtual", "consented_person"]
    consent: Consent | None
    real_person_likeness: Literal[False]  # 실존 인물 닮음 금지(원칙 1). 참이면 통과하지 않는다
    disclosure: CharacterDisclosure
    name: Name
    age_look: Name
    role: Text
    personality: list[Text] = Field(min_length=1)
    look: Look
    reference_images: list[str] = Field(default_factory=list)
    face_embedding: str | None = None
    voice: str | None = None
    never: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def _consent(self):
        if self.kind == "consented_person" and self.consent is None:
            raise ValueError("consented_person은 consent(동의서 위치·범위·기한)가 있어야 한다")
        if self.kind == "ai_virtual" and self.consent is not None:
            raise ValueError("ai_virtual은 consent를 두지 않는다")
        return self


class Episode(_Strict):
    n: int = Field(ge=1)
    concept_id: Id
    cliffhanger: Text | None = None


class Series(_Strict):
    id: Annotated[str, StringConstraints(pattern=r"^s-[a-z0-9-]+$")]
    title: Name
    account: str = Field(min_length=2)  # 올리는 계정
    characters: list[str] = Field(min_length=1)
    world: Text
    rules: list[Text] = Field(default_factory=list)
    episodes: list[Episode] = Field(default_factory=list)


class SeriesBible(_Strict):
    """캐릭터 바이블과 시리즈 묶음. 시리즈 캐릭터는 바이블에 있어야 하고 devlog 계정이면 AI 가상 캐릭터만."""

    characters: list[Character] = Field(min_length=1)
    series: list[Series] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cast(self):
        kinds = {c.id: c.kind for c in self.characters}
        for s in self.series:
            unknown = [c for c in s.characters if c not in kinds]
            if unknown:
                raise ValueError(f"시리즈 {s.id}의 캐릭터가 바이블에 없다: {unknown}")
            if s.account == DEVLOG_ACCOUNT and any(kinds[c] != "ai_virtual" for c in s.characters):
                raise ValueError(f"{DEVLOG_ACCOUNT}에 올리는 시리즈는 AI 가상 캐릭터(ai_virtual)만 쓴다")
        return self


# ---- 프롬프트 라이브러리 ----

class Prompt(_Strict):
    """studio/library/prompts/<이름>@v<N>.json. 바꾸면 새 버전 파일을 만들고 옛 파일은 지우지 않는다."""

    id: str
    version: int = Field(ge=1)
    text: str = Field(min_length=1)
    variables: list[str]
    model: str
    passed_metrics: dict[str, Any]

    @property
    def ref(self) -> str:
        return f"{self.id}@v{self.version}"


def load_prompt(ref: str, folder: Path = PROMPTS) -> Prompt:
    prompt = Prompt.model_validate(json.loads((folder / f"{ref}.json").read_text(encoding="utf-8")))
    if prompt.ref != ref:
        raise ValueError(f"프롬프트 파일 이름({ref})과 내용({prompt.ref})이 다르다")
    return prompt
