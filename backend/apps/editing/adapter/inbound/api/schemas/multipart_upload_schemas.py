"""나눠 올리기(멀티파트 업로드) 요청·응답 형식."""

from pydantic import BaseModel, ConfigDict, Field

from apps.editing.app.dtos.text import Text

_FORBID = ConfigDict(extra="forbid")  # 공개 요청은 모르는 키를 422로 거부한다
MAX_PARTS = 10_000  # S3·R2 파트 수 상한
UploadId = Field(min_length=1, max_length=1024)
PartNumber = Field(ge=1, le=MAX_PARTS)


class PartUploadResponse(BaseModel):
    part_number: int
    size: int  # 이 파트에 보낼 바이트 수(서명에 묶여 있다)
    upload_url: str  # presigned PUT. 헤더 없이 파일 조각만 보낸다


class MultipartUploadResponse(BaseModel):
    upload_id: str
    part_size: int  # 마지막을 뺀 파트 크기. 파트 n은 파일의 (n-1)*part_size바이트부터
    parts: list[PartUploadResponse]


class PartUrlsResponse(BaseModel):
    parts: list[PartUploadResponse]


class SignPartsRequest(BaseModel):
    model_config = _FORBID

    upload_id: Text = UploadId
    part_numbers: list[int] = Field(min_length=1, max_length=MAX_PARTS)


class UploadedPartRequest(BaseModel):
    model_config = _FORBID

    part_number: int = PartNumber
    etag: Text = Field(min_length=1, max_length=200)  # 파트 PUT 응답의 ETag 헤더 그대로


class CompleteMultipartRequest(BaseModel):
    """파트 1~N을 순서대로 모두 보낸다."""

    model_config = _FORBID

    upload_id: Text = UploadId
    parts: list[UploadedPartRequest] = Field(min_length=1, max_length=MAX_PARTS)


class AbortMultipartRequest(BaseModel):
    model_config = _FORBID

    upload_id: Text = UploadId
