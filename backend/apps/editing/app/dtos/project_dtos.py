"""프로젝트 유스케이스 입출력."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class CreateProjectCommand(BaseModel):
    filename: str
    content_type: str
    size_bytes: int


class PersonDto(BaseModel):
    person_id: str
    thumbnail_url: str


class ProjectDto(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    media_kind: str | None
    persons: list[PersonDto]
    protagonist_person_id: str | None
    blur_enabled: bool
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


class CreatedProjectDto(BaseModel):
    project: ProjectDto
    upload_url: str
    upload_headers: dict[str, str]


class SelectProtagonistCommand(BaseModel):
    project_id: UUID
    person_id: str | None
    blur_enabled: bool


class TranscriptSegmentDto(BaseModel):
    segment_id: str
    start: float
    end: float
    text: str


class SegmentEdit(BaseModel):
    segment_id: str
    text: str


class ConfirmTranscriptCommand(BaseModel):
    project_id: UUID
    edits: list[SegmentEdit]


class ShortDto(BaseModel):
    short_id: str
    index: int
    title: str
    style: str
    start: float
    end: float
    download_url: str | None
