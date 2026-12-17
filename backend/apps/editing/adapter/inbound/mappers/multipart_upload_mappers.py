"""나눠 올리기 schema ↔ dto 변환."""

from uuid import UUID

from apps.editing.adapter.inbound.api.schemas.multipart_upload_schemas import (
    CompleteMultipartRequest,
    MultipartUploadResponse,
    PartUploadResponse,
    PartUrlsResponse,
)
from apps.editing.app.dtos.multipart_upload_dtos import (
    CompleteMultipartUploadCommand,
    MultipartUploadDto,
    PartUploadDto,
    UploadedPart,
)


def to_multipart_response(dto: MultipartUploadDto) -> MultipartUploadResponse:
    return MultipartUploadResponse.model_validate(dto.model_dump())


def to_part_urls_response(dtos: list[PartUploadDto]) -> PartUrlsResponse:
    return PartUrlsResponse(parts=[PartUploadResponse.model_validate(d.model_dump()) for d in dtos])


def to_complete_multipart_command(project_id: UUID, owner_id: UUID,
                                  req: CompleteMultipartRequest) -> CompleteMultipartUploadCommand:
    return CompleteMultipartUploadCommand(
        project_id=project_id, owner_id=owner_id, upload_id=req.upload_id,
        parts=[UploadedPart(part_number=p.part_number, etag=p.etag) for p in req.parts],
    )
