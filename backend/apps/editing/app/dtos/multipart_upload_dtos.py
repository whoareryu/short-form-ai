"""나눠 올리기 유스케이스 입출력."""

from uuid import UUID

from pydantic import BaseModel


class PartUploadDto(BaseModel):
    part_number: int
    size: int  # 이 파트에 보낼 바이트 수(서명에 묶여 있다)
    upload_url: str


class MultipartUploadDto(BaseModel):
    upload_id: str
    part_size: int  # 마지막을 뺀 파트 크기. 파트 n은 파일의 (n-1)*part_size부터
    parts: list[PartUploadDto]


class UploadedPart(BaseModel):
    part_number: int
    etag: str


class CompleteMultipartUploadCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    upload_id: str
    parts: list[UploadedPart]
