"""프로젝트 API 요청·응답 형식."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from apps.editing.app.dtos.text import Text


class CreateProjectRequest(BaseModel):
    filename: Text = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)


class PersonResponse(BaseModel):
    person_id: str
    thumbnail_url: str


class ProjectResponse(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    media_kind: str | None
    persons: list[PersonResponse]
    protagonist_person_id: str | None
    blur_enabled: bool
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


class CreatedProjectResponse(BaseModel):
    project: ProjectResponse
    upload_url: str
    upload_headers: dict[str, str]


class SelectProtagonistRequest(BaseModel):
    person_id: str | None = Field(max_length=100)
    blur_enabled: bool = True


class TranscriptSegmentResponse(BaseModel):
    segment_id: str
    start: float
    end: float
    text: str


class TranscriptResponse(BaseModel):
    segments: list[TranscriptSegmentResponse]


class SegmentEditRequest(BaseModel):
    segment_id: str = Field(min_length=1, max_length=100)
    text: Text = Field(max_length=2000)


class ConfirmTranscriptRequest(BaseModel):
    edits: list[SegmentEditRequest] = []


class ShortResponse(BaseModel):
    short_id: str
    index: int
    title: str
    style: str
    start: float
    end: float
    download_url: str | None


class ShortsResponse(BaseModel):
    shorts: list[ShortResponse]
