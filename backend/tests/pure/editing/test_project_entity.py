"""Project 상태 머신 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import (
    InvalidArtifactName,
    InvalidStateTransition,
    InvalidUpload,
    InvalidValue,
    RetryLimitExceeded,
    TooManyMergedPersons,
    UnknownPerson,
    UnknownSegment,
    UnknownShort,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.end_card import EndCard
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, MediaKind, ProjectStatus, SubtitleStyle
from apps.editing.domain.value_objects.transcript import TranscriptSegment

T0 = datetime(2026, 1, 1, tzinfo=UTC)
T1 = T0 + timedelta(minutes=1)
S = ProjectStatus


def new_project(**kw) -> Project:
    base = dict(project_id=uuid4(), owner_id=uuid4(), filename="a.mp4", content_type="video/mp4", size_bytes=100,
                max_size_bytes=1000, now=T0)
    return Project.create(**{**base, **kw})


def short(i: int) -> Short:
    return Short(f"sh{i}", i, f"t{i}", SubtitleStyle.FULL_SUBTITLE, 0, 5, {})


PERSONS = [Person("p1", "persons/p1.jpg"), Person("p2", "persons/p2.jpg")]
SEGMENTS = [TranscriptSegment("s1", 0, 1, "hello"), TranscriptSegment("s2", 1, 2, "world")]


def at(status: ProjectStatus, media_kind: MediaKind = MediaKind.SPEECH) -> Project:
    """원하는 상태까지 정상 경로로 진행한 프로젝트."""
    p = new_project()
    steps = [
        (S.UPLOADED, lambda: p.mark_uploaded(100, T1)),
        (S.PREPROCESSING, lambda: p.start_preprocessing(T1)),
        (S.AWAITING_PROTAGONIST, lambda: p.record_preprocessing(media_kind, PERSONS, T1)),
        (S.ANALYZING, lambda: p.select_protagonist(["p1"], True, T1)),
        (S.AWAITING_TRANSCRIPT_REVIEW,
         lambda: p.record_analysis(SEGMENTS if media_kind == MediaKind.SPEECH else [], T1)),
        (S.PLANNING, lambda: p.confirm_transcript({}, T1)),
        (S.RENDERING, lambda: p.record_plan([short(0), short(1)], T1)),
        (S.DONE, lambda: p.record_render({"sh0": "out/0.mp4", "sh1": "out/1.mp4"}, T1)),
    ]
    for target, step in steps:
        if p.status == status:
            break
        if target == S.PLANNING and p.status == S.PLANNING:
            continue
        step()
    assert p.status == status
    return p


def test_create_defaults_and_keys():
    pid = uuid4()
    p = new_project(project_id=pid)
    assert p.id == pid and p.status == S.AWAITING_UPLOAD
    assert p.created_at == p.updated_at == T0
    assert p.persons == () and p.transcript == () and p.shorts == ()
    assert p.media_kind is None and p.protagonist_person_ids == () and p.failure_reason is None
    assert p.failure_code is None and p.failed_stage is None
    assert p.source_key == f"projects/{pid}/source"
    assert p.artifact_key("persons/p1.jpg") == f"projects/{pid}/artifacts/persons/p1.jpg"
    with pytest.raises(InvalidArtifactName):
        p.artifact_key("../source")


@pytest.mark.parametrize(
    "kw",
    [{"filename": ""}, {"filename": "a" * 256}, {"content_type": "image/png"}, {"size_bytes": 0},
     {"size_bytes": 1001}, {"content_type": "video/x\r\nX-Evil: 1"}, {"content_type": "video/../text/html"},
     {"content_type": "video/"}, {"content_type": "video/mp4; x=1"}, {"content_type": "video/" + "a" * 102}],
)
def test_create_rejects_bad_upload(kw):
    with pytest.raises(InvalidUpload):
        new_project(**kw)


def test_create_accepts_limits():
    assert new_project(filename="a" * 255, size_bytes=1000).size_bytes == 1000


@pytest.mark.parametrize("content_type", ["video/mp4", "video/quicktime", "video/x-matroska",
                                          "video/vnd.dlna.mpeg-tts", "video/3gpp2"])
def test_create_accepts_video_mime_types(content_type):
    assert new_project(content_type=content_type).content_type == content_type


def test_mark_uploaded():
    p = new_project()
    with pytest.raises(UploadIncomplete):
        p.mark_uploaded(None, T1)
    with pytest.raises(UploadIncomplete):
        p.mark_uploaded(99, T1)
    p.mark_uploaded(100, T1)
    assert p.status == S.UPLOADED and p.updated_at == T1
    with pytest.raises(InvalidStateTransition):
        p.mark_uploaded(100, T1)


def test_start_preprocessing_requires_uploaded():
    with pytest.raises(InvalidStateTransition):
        new_project().start_preprocessing(T1)


def test_record_preprocessing():
    p = at(S.AWAITING_PROTAGONIST)
    assert p.media_kind == MediaKind.SPEECH and p.persons == tuple(PERSONS)
    q = at(S.PREPROCESSING)
    with pytest.raises(InvalidValue):
        q.record_preprocessing(MediaKind.SPEECH, [PERSONS[0], PERSONS[0]], T1)
    with pytest.raises(InvalidStateTransition):
        at(S.UPLOADED).record_preprocessing(MediaKind.SPEECH, [], T1)


def test_select_protagonist():
    p = at(S.AWAITING_PROTAGONIST)
    with pytest.raises(UnknownPerson):
        p.select_protagonist(["p1", "nobody"], True, T1)
    with pytest.raises(InvalidValue):
        p.select_protagonist(["p1", "p1"], True, T1)
    assert p.select_protagonist([], False, T1) is True
    assert p.status == S.ANALYZING and p.protagonist_person_ids == () and p.blur_enabled is False


def test_select_several_ids_merges_them_as_one_protagonist():
    p = at(S.AWAITING_PROTAGONIST)
    p.select_protagonist(["p2", "p1"], True, T1)
    assert p.protagonist_person_ids == ("p2", "p1")


def test_select_protagonist_limit():
    p = at(S.PREPROCESSING)
    persons = [Person(f"p{i}", f"p{i}.jpg") for i in range(21)]
    p.record_preprocessing(MediaKind.SPEECH, persons, T1)
    with pytest.raises(InvalidValue):
        p.select_protagonist([x.person_id for x in persons], True, T1)
    p.select_protagonist([x.person_id for x in persons[:20]], True, T1)
    assert len(p.protagonist_person_ids) == 20


@pytest.mark.parametrize("status", [S.ANALYZING, S.AWAITING_TRANSCRIPT_REVIEW, S.PLANNING, S.RENDERING, S.DONE])
def test_select_protagonist_repeat_is_idempotent(status):
    p = at(status)  # at()은 ["p1"], blur=True로 골랐다
    updated = p.updated_at
    assert p.select_protagonist(["p1"], True, T1 + timedelta(minutes=5)) is False
    assert p.status == status and p.updated_at == updated
    with pytest.raises(InvalidStateTransition):
        p.select_protagonist(["p1"], False, T1)
    with pytest.raises(InvalidStateTransition):
        p.select_protagonist(["p2"], True, T1)


@pytest.mark.parametrize("status", [S.AWAITING_UPLOAD, S.UPLOADED, S.PREPROCESSING])
def test_select_protagonist_before_persons_rejected(status):
    with pytest.raises(InvalidStateTransition):
        at(status).select_protagonist([], True, T1)


def test_select_protagonist_after_failure_rejected():
    p = at(S.ANALYZING)
    p.fail(FailureCode.JOB_FAILED, JobKind.ANALYZE, T1)
    with pytest.raises(InvalidStateTransition):
        p.select_protagonist(["p1"], True, T1)


# 인물 합치기·되돌리기(인물 선택 단계)


def choosing(n: int = 4) -> Project:
    p = at(S.PREPROCESSING)
    p.record_preprocessing(MediaKind.SPEECH, [Person(f"p{i}", f"persons/p{i}.jpg") for i in range(1, n + 1)], T1)
    return p


def visible(p: Project) -> list[str]:
    return [x.person_id for x in p.visible_persons]


def test_members_of_lists_group_in_list_order():
    p = choosing()
    assert [x.person_id for x in p.members_of("p2")] == ["p2"]  # 합치지 않은 인물은 자기 자신만
    p.merge_persons(["p4", "p1", "p2"], T1)
    assert [x.person_id for x in p.members_of("p1")] == ["p1", "p2", "p4"]


def test_merge_persons_keeps_first_listed_as_representative():
    p = choosing()
    assert p.merge_persons(["p3", "p1"], T1 + timedelta(minutes=1)) is True
    assert visible(p) == ["p1", "p2", "p4"]  # 대표는 목록 앞쪽(오래 나온) 인물, 썸네일도 그 인물 것
    assert p.visible_persons[0].thumbnail_name == "persons/p1.jpg"
    assert [x.person_id for x in p.persons] == ["p1", "p2", "p3", "p4"]  # 원래 인물은 그대로 남는다
    assert p.status == S.AWAITING_PROTAGONIST and p.updated_at == T1 + timedelta(minutes=1)


def test_merge_merged_groups_and_hidden_ids_resolve_to_their_group():
    p = choosing()
    p.merge_persons(["p2", "p4"], T1)
    p.merge_persons(["p3", "p4"], T1)  # p4는 p2 묶음으로 풀린다
    assert visible(p) == ["p1", "p2"]
    assert p.merge_persons(["p2", "p3"], T1) is False  # 이미 한 묶음(재전송)
    p.merge_persons(["p1", "p2"], T1)
    assert visible(p) == ["p1"]


def test_merge_persons_rejects_bad_ids():
    p = choosing()
    with pytest.raises(UnknownPerson):
        p.merge_persons(["p1", "nobody"], T1)
    with pytest.raises(InvalidValue):
        p.merge_persons(["p1", "p1"], T1)
    with pytest.raises(InvalidValue):
        p.merge_persons(["p1"], T1)
    assert visible(p) == ["p1", "p2", "p3", "p4"]


@pytest.mark.parametrize("status", [S.PREPROCESSING, S.ANALYZING, S.DONE])
def test_merge_and_reset_only_while_choosing_protagonist(status):
    p = at(status)
    with pytest.raises(InvalidStateTransition):
        p.merge_persons(["p1", "p2"], T1)
    with pytest.raises(InvalidStateTransition):
        p.reset_persons(T1)


def test_reset_persons_restores_preprocess_groups():
    p = choosing()
    assert p.reset_persons(T1) is False  # 합친 것이 없으면 그대로
    p.merge_persons(["p1", "p3"], T1)
    p.merge_persons(["p2", "p4"], T1)
    assert p.reset_persons(T1 + timedelta(minutes=2)) is True
    assert visible(p) == ["p1", "p2", "p3", "p4"] and p.updated_at == T1 + timedelta(minutes=2)


def test_protagonist_of_merged_person_covers_every_member():
    """render는 faces.json의 원래 person_id로 블러를 정하므로 주인공 id는 묶음 안 원래 id 전부다."""
    p = choosing()
    p.merge_persons(["p1", "p3"], T1)
    p.select_protagonist(["p1"], True, T1)
    assert p.protagonist_person_ids == ("p1", "p3")


def test_merged_persons_not_chosen_stay_blurred():
    """주인공이 아닌 묶음의 원래 id는 하나도 주인공 id에 들어가지 않는다(블러 대상으로 남는다)."""
    p = choosing()
    p.merge_persons(["p2", "p4"], T1)
    p.select_protagonist(["p3"], True, T1)
    assert p.protagonist_person_ids == ("p3",)


def test_merge_rejects_group_over_protagonist_limit():
    """고를 때가 아니라 합칠 때 막는다: 펼친 원래 id가 20개를 넘는 묶음은 주인공으로 고를 수 없다."""
    p = choosing(22)
    p.merge_persons([f"p{i}" for i in range(1, 21)], T1)  # 20명 묶음은 된다
    with pytest.raises(TooManyMergedPersons):
        p.merge_persons(["p1", "p21"], T1)
    assert visible(p) == ["p1", "p21", "p22"]  # 거절하면 바뀌지 않는다


def test_protagonist_limit_counts_expanded_ids():
    p = choosing(21)
    p.merge_persons(["p1", "p21"], T1)
    with pytest.raises(InvalidValue):
        p.select_protagonist([f"p{i}" for i in range(1, 21)], True, T1)  # 고른 것은 20개, 펼치면 21개
    p.select_protagonist([f"p{i}" for i in range(1, 20)], True, T1)
    assert len(p.protagonist_person_ids) == 20


def test_selecting_hidden_id_selects_its_group_and_repeat_is_idempotent():
    p = choosing()
    p.merge_persons(["p1", "p3"], T1)
    p.select_protagonist(["p3", "p2"], True, T1)
    assert p.protagonist_person_ids == ("p1", "p3", "p2")
    assert p.select_protagonist(["p2", "p1"], True, T1) is False  # 같은 묶음을 고른 재전송
    with pytest.raises(InvalidStateTransition):
        p.select_protagonist(["p1"], True, T1)


def test_record_analysis_speech():
    p = at(S.ANALYZING)
    with pytest.raises(InvalidValue):
        p.record_analysis([SEGMENTS[0], SEGMENTS[0]], T1)
    p.record_analysis(SEGMENTS, T1)
    assert p.status == S.AWAITING_TRANSCRIPT_REVIEW and p.transcript == tuple(SEGMENTS)


def test_record_analysis_silent_goes_to_planning():
    p = at(S.ANALYZING, MediaKind.SILENT)
    with pytest.raises(InvalidValue):
        p.record_analysis(SEGMENTS, T1)
    p.record_analysis([], T1)
    assert p.status == S.PLANNING


def test_record_analysis_requires_analyzing():
    with pytest.raises(InvalidStateTransition):
        at(S.AWAITING_PROTAGONIST).record_analysis([], T1)


def test_confirm_transcript_edits_text_only():
    p = at(S.AWAITING_TRANSCRIPT_REVIEW)
    with pytest.raises(UnknownSegment):
        p.confirm_transcript({"zz": "x"}, T1)
    p.confirm_transcript({"s2": "WORLD"}, T1)
    assert p.status == S.PLANNING
    assert p.transcript == (SEGMENTS[0], TranscriptSegment("s2", 1, 2, "WORLD"))
    with pytest.raises(InvalidStateTransition):
        p.confirm_transcript({}, T1)


def test_confirm_transcript_stores_end_card():
    p = at(S.AWAITING_TRANSCRIPT_REVIEW)
    assert p.end_card is None
    card = EndCard("채널", "https://example.com/v")
    p.confirm_transcript({}, T1, end_card=card)
    assert p.end_card == card


def test_record_plan():
    p = at(S.PLANNING)
    with pytest.raises(InvalidValue):
        p.record_plan([], T1)
    with pytest.raises(InvalidValue):
        p.record_plan([short(0), Short("sh0", 1, "t", SubtitleStyle.HIGHLIGHT, 0, 1, {})], T1)
    with pytest.raises(InvalidValue):
        p.record_plan([short(1)], T1)
    p.record_plan([short(0), short(1)], T1)
    assert p.status == S.RENDERING and p.shorts == (short(0), short(1))
    with pytest.raises(InvalidStateTransition):
        p.record_plan([short(0)], T1)


def test_record_render():
    p = at(S.RENDERING)
    with pytest.raises(InvalidValue):
        p.record_render({"sh0": "out/0.mp4"}, T1)
    with pytest.raises(InvalidValue):
        p.record_render({"sh0": "a", "sh1": "b", "zz": "c"}, T1)
    with pytest.raises(InvalidArtifactName):
        p.record_render({"sh0": "../a", "sh1": "b"}, T1)
    assert p.status == S.RENDERING
    p.record_render({"sh0": "out/0.mp4", "sh1": "out/1.mp4"}, T1)
    assert p.status == S.DONE
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1.mp4"]


def test_record_render_partial_outputs_after_hook_edit():
    p = at(S.DONE)
    p.edit_hook_title("sh1", "새 제목", T1)
    p.record_render({"sh1": "out/1b.mp4"}, T1)
    assert p.status == S.DONE
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1b.mp4"]


def test_record_render_rejects_empty_outputs():
    # 재렌더 결과가 비어 오면 이전 영상이 새 제목인 척 남는다(Codex 교차 검토).
    # 고친 숏폼이 결과에 꼭 있는지는 유스케이스가 payload short_id 집합과 비교해 본다
    p = at(S.DONE)
    p.edit_hook_title("sh1", "새 제목", T1)
    with pytest.raises(InvalidValue):
        p.record_render({}, T1)
    assert p.status == S.RENDERING


def test_record_render_rejects_unknown_short_in_partial_outputs():
    p = at(S.DONE)
    p.edit_hook_title("sh1", "새 제목", T1)
    with pytest.raises(InvalidValue):
        p.record_render({"zz": "out/z.mp4"}, T1)
    assert p.status == S.RENDERING


def test_record_render_requires_rendering():
    with pytest.raises(InvalidStateTransition):
        at(S.PLANNING).record_render({}, T1)


@pytest.mark.parametrize("status", [s for s in S if s not in (S.DONE, S.FAILED)])
def test_fail_from_active_states(status):
    p = at(status)
    p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
    assert p.status == S.FAILED and p.updated_at == T1
    assert p.failure_code == FailureCode.JOB_FAILED and p.failed_stage == JobKind.PREPROCESS
    assert p.failure_reason == "preprocess 단계 처리에 실패했습니다"


def test_fail_reason_for_lease_expired():
    p = at(S.RENDERING)
    p.fail(FailureCode.LEASE_EXPIRED, JobKind.RENDER, T1)
    assert p.failure_code == FailureCode.LEASE_EXPIRED
    assert p.failure_reason == "render 단계 처리 시간이 초과되었습니다"


@pytest.mark.parametrize("status", [S.DONE])
def test_fail_from_done_rejected(status):
    with pytest.raises(InvalidStateTransition):
        at(status).fail(FailureCode.JOB_FAILED, JobKind.RENDER, T1)


def test_fail_twice_rejected():
    p = new_project()
    p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
    with pytest.raises(InvalidStateTransition):
        p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)


@pytest.mark.parametrize(
    "status,stage",
    [(S.PREPROCESSING, JobKind.PREPROCESS), (S.ANALYZING, JobKind.ANALYZE),
     (S.PLANNING, JobKind.PLAN), (S.RENDERING, JobKind.RENDER)],
)
def test_retry_restores_stage_status(status, stage):
    p = at(status)
    p.fail(FailureCode.JOB_FAILED, stage, T1)
    later = T1 + timedelta(minutes=1)
    assert p.retry(later, max_retries=3) == stage
    assert p.status == status and p.updated_at == later
    assert p.failure_code is None and p.failure_reason is None and p.failed_stage is None


@pytest.mark.parametrize("status", [s for s in S if s != S.FAILED])
def test_retry_requires_failed(status):
    with pytest.raises(InvalidStateTransition):
        at(status).retry(T1, max_retries=3)


def test_state_is_read_only():
    p = new_project()
    with pytest.raises(AttributeError):
        p.status = S.DONE  # type: ignore[misc]


def test_retry_without_failed_stage_rejected():
    """마이그레이션 전부터 실패였던 행은 단계를 모른다. 500이 아니라 상태 오류로 거부한다."""
    p = at(S.PREPROCESSING)
    p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
    legacy = Project(**{**{k.lstrip("_"): v for k, v in vars(p).items()}, "failed_stage": None})
    with pytest.raises(InvalidStateTransition):
        legacy.retry(T1, max_retries=3)


def test_select_protagonist_repeat_in_other_order_is_idempotent():
    p = at(S.AWAITING_PROTAGONIST)
    p.select_protagonist(["p1", "p2"], True, T1)
    assert p.select_protagonist(["p2", "p1"], True, T1 + timedelta(minutes=5)) is False
    assert p.status == S.ANALYZING


def test_retry_limit_per_project():
    """사용자 재시도는 프로젝트마다 max_retries번까지다(G-1)."""
    p = at(S.PREPROCESSING)
    assert p.retry_count == 0
    for n in range(1, 4):
        p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
        p.retry(T1, max_retries=3)
        assert p.retry_count == n
    p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
    with pytest.raises(RetryLimitExceeded) as e:
        p.retry(T1, max_retries=3)
    assert "영상" in str(e.value)
    assert p.status == S.FAILED and p.failed_stage == JobKind.PREPROCESS and p.retry_count == 3


def test_worker_unavailable_retry_does_not_use_retry_count():
    """작업자가 받지 않은 실패는 사용자 잘못이 아니다. 횟수를 다 썼어도 다시 시도할 수 있고 횟수를 쓰지 않는다."""
    p = at(S.PREPROCESSING)
    for _ in range(3):
        p.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T1)
        p.retry(T1, max_retries=3)
    p.fail(FailureCode.WORKER_UNAVAILABLE, JobKind.PREPROCESS, T1)
    assert p.retries_left(3) == 1  # 0이면 화면이 다시 시도를 막는다
    assert p.retry(T1, max_retries=3) == JobKind.PREPROCESS
    assert p.retry_count == 3 and p.status == S.PREPROCESSING
    p.fail(FailureCode.WORKER_UNAVAILABLE, JobKind.PREPROCESS, T1)
    p.retry(T1, max_retries=3)
    assert p.retry_count == 3
    fresh = at(S.PREPROCESSING)
    fresh.fail(FailureCode.WORKER_UNAVAILABLE, JobKind.PREPROCESS, T1)
    assert fresh.retries_left(3) == 3
    fresh.retry(T1, max_retries=3)
    assert fresh.retry_count == 0


def test_error_messages_do_not_echo_input():
    """오류 문구는 고정 문구다. 요청에 들어온 값을 되돌려 주지 않는다(G-11)."""
    with pytest.raises(InvalidUpload) as e:
        new_project(content_type="text/<script>")
    assert "<script>" not in str(e.value)
    p = at(S.AWAITING_PROTAGONIST)
    with pytest.raises(UnknownPerson) as e:
        p.select_protagonist(["<evil>"], True, T1)
    assert "<evil>" not in str(e.value)
    p = at(S.AWAITING_TRANSCRIPT_REVIEW)
    with pytest.raises(UnknownSegment) as e:
        p.confirm_transcript({"<evil>": "x"}, T1)
    assert "<evil>" not in str(e.value)
    p = new_project(size_bytes=999)
    with pytest.raises(UploadIncomplete) as e:
        p.mark_uploaded(777, T1)
    assert "999" not in str(e.value) and "777" not in str(e.value)


# 훅 제목 고치기


def done_with_hook(title: str = "때렸으면") -> Project:
    p = at(S.PLANNING)
    p.record_plan([Short(f"sh{i}", i, f"t{i}", SubtitleStyle.FULL_SUBTITLE, 0, 5,
                         {"version": 1, "hook_title": title}) for i in range(2)], T1)
    p.record_render({"sh0": "out/0.mp4", "sh1": "out/1.mp4"}, T1)
    return p


def test_edit_hook_title_changes_edl_and_moves_to_rendering():
    p = done_with_hook()
    T2 = T1 + timedelta(minutes=1)
    edited = p.edit_hook_title("sh1", "떼쓰면", T2)
    assert edited.short_id == "sh1" and edited.edl == {"version": 1, "hook_title": "떼쓰면"}
    assert p.status == S.RENDERING and p.updated_at == T2
    # 저장된 숏폼은 렌더 결과가 올 때까지 예전 영상·제목 그대로다
    assert [s.edl["hook_title"] for s in p.shorts] == ["때렸으면", "때렸으면"]
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1.mp4"]
    p.record_render({"sh1": "out/1b.mp4"}, T2, edls={"sh1": edited.edl})
    assert p.status == S.DONE and p.shorts[1].edl["hook_title"] == "떼쓰면" and p.shorts[1].output_name == "out/1b.mp4"
    assert p.shorts[0].edl["hook_title"] == "때렸으면"


@pytest.mark.parametrize("code", list(FailureCode))
def test_failed_rerender_returns_to_done_with_previous_result(code):
    p = done_with_hook()
    retries = p.retry_count
    T2 = T1 + timedelta(minutes=1)
    p.edit_hook_title("sh1", "떼쓰면", T2)
    p.fail(code, JobKind.RENDER, T2)
    assert p.status == S.DONE and p.rerender_failed_at == T2 and p.updated_at == T2
    assert p.failure_code is None and p.failed_stage is None and p.retry_count == retries
    assert [s.edl["hook_title"] for s in p.shorts] == ["때렸으면", "때렸으면"]
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1.mp4"]
    # 다시 고치면 표시를 지우고, 성공하면 남지 않는다
    edited = p.edit_hook_title("sh1", "떼쓰면", T2)
    assert edited is not None and p.rerender_failed_at is None
    p.fail(code, JobKind.RENDER, T2)
    edited = p.edit_hook_title("sh0", "다른 제목", T2)
    assert p.rerender_failed_at is None
    p.record_render({"sh0": "out/0b.mp4"}, T2, edls={"sh0": edited.edl})
    assert p.rerender_failed_at is None and p.status == S.DONE


def test_failed_first_render_still_fails_project():
    p = at(S.RENDERING)  # 출력이 아직 없다
    p.fail(FailureCode.JOB_FAILED, JobKind.RENDER, T1)
    assert p.status == S.FAILED and p.rerender_failed_at is None


def test_edit_hook_title_same_value_does_nothing():
    p = done_with_hook()
    assert p.edit_hook_title("sh0", "때렸으면", T1 + timedelta(minutes=1)) is None
    assert p.status == S.DONE and p.updated_at == T1


def test_edit_hook_title_unknown_short():
    with pytest.raises(UnknownShort):
        done_with_hook().edit_hook_title("zz", "제목", T1)


@pytest.mark.parametrize("status", [s for s in S if s != S.DONE])
def test_edit_hook_title_only_when_done(status):
    if status == S.FAILED:
        p = at(S.RENDERING)
        p.fail(FailureCode.JOB_FAILED, JobKind.RENDER, T1)
    else:
        p = at(status)
    with pytest.raises(InvalidStateTransition):
        p.edit_hook_title("sh0", "제목", T1)


def test_edit_hook_title_without_previous_title():
    p = at(S.DONE)  # EDL에 hook_title이 없다
    assert p.edit_hook_title("sh0", "제목", T1).edl == {"hook_title": "제목"}


# 자막 스타일 바꾸기


def test_edit_subtitle_style_moves_to_rendering_and_applies_on_render():
    p = done_with_hook()
    T2 = T1 + timedelta(minutes=1)
    edited = p.edit_subtitle_style("sh1", SubtitleStyle.HIGHLIGHT, T2)
    assert edited.short_id == "sh1" and edited.style == SubtitleStyle.HIGHLIGHT and edited.edl == p.shorts[1].edl
    assert p.status == S.RENDERING and p.updated_at == T2
    # 저장된 숏폼은 렌더 결과가 올 때까지 예전 스타일 그대로다
    assert [s.style for s in p.shorts] == [SubtitleStyle.FULL_SUBTITLE] * 2
    p.record_render({"sh1": "out/1b.mp4"}, T2, edls={"sh1": edited.edl}, styles={"sh1": edited.style})
    assert p.status == S.DONE and [s.style for s in p.shorts] == [SubtitleStyle.FULL_SUBTITLE, SubtitleStyle.HIGHLIGHT]
    assert p.shorts[1].output_name == "out/1b.mp4"


def test_failed_style_rerender_keeps_previous_style():
    p = done_with_hook()
    T2 = T1 + timedelta(minutes=1)
    p.edit_subtitle_style("sh1", SubtitleStyle.HIGHLIGHT, T2)
    p.fail(FailureCode.JOB_FAILED, JobKind.RENDER, T2)
    assert p.status == S.DONE and p.rerender_failed_at == T2 and p.failure_code is None
    assert [s.style for s in p.shorts] == [SubtitleStyle.FULL_SUBTITLE] * 2
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1.mp4"]
    assert p.edit_subtitle_style("sh1", SubtitleStyle.HIGHLIGHT, T2) is not None and p.rerender_failed_at is None


def test_edit_subtitle_style_same_value_does_nothing():
    p = done_with_hook()
    assert p.edit_subtitle_style("sh0", SubtitleStyle.FULL_SUBTITLE, T1 + timedelta(minutes=1)) is None
    assert p.status == S.DONE and p.updated_at == T1


def test_edit_subtitle_style_unknown_short():
    with pytest.raises(UnknownShort):
        done_with_hook().edit_subtitle_style("zz", SubtitleStyle.HIGHLIGHT, T1)


@pytest.mark.parametrize("status", [s for s in S if s != S.DONE])
def test_edit_subtitle_style_only_when_done(status):
    if status == S.FAILED:
        p = at(S.RENDERING)
        p.fail(FailureCode.JOB_FAILED, JobKind.RENDER, T1)
    else:
        p = at(status)
    with pytest.raises(InvalidStateTransition):
        p.edit_subtitle_style("sh0", SubtitleStyle.HIGHLIGHT, T1)


def test_record_render_updates_end_from_duration():
    def rendering() -> Project:
        p = at(S.PLANNING)
        p.record_plan([Short("promo-1", 0, "t", SubtitleStyle.FULL_SUBTITLE, 0, 16, {})], T1)
        return p

    p = rendering()
    p.record_render({"promo-1": "shorts/promo-1.mp4"}, T1, durations={"promo-1": 18.4})
    assert p.status == S.DONE and p.shorts[0].end == 18.4 and p.shorts[0].start == 0
    q = rendering()
    q.record_render({"promo-1": "shorts/promo-1.mp4"}, T1)
    assert q.shorts[0].end == 16


# 결과가 있는 숏폼(평가·다운로드 기록)


def test_record_render_stamps_rendered_at_only_on_rendered_shorts():
    p = at(S.DONE)
    assert [s.rendered_at for s in p.shorts] == [T1, T1]
    T2 = T1 + timedelta(minutes=1)
    p.edit_hook_title("sh1", "새 제목", T2)
    p.record_render({"sh1": "out/1.mp4"}, T2)  # 재렌더도 같은 출력 이름을 쓴다
    assert [s.rendered_at for s in p.shorts] == [T1, T2]


def test_finished_short_in_done_and_while_rerendering():
    p = at(S.DONE)
    assert p.finished_short("sh1").output_name == "out/1.mp4"
    p.edit_hook_title("sh1", "새 제목", T1)
    assert p.status == S.RENDERING
    assert p.finished_short("sh1").output_name == "out/1.mp4"  # 예전 영상이 남아 있다
    with pytest.raises(UnknownShort):
        p.finished_short("zz")


@pytest.mark.parametrize("status", [S.PLANNING, S.RENDERING, S.AWAITING_TRANSCRIPT_REVIEW])
def test_finished_short_needs_a_result(status):
    p = at(status)
    with pytest.raises(InvalidStateTransition):
        p.finished_short("sh0")  # 처음 렌더 중에는 영상이 없다


def test_finished_short_rejects_failed_project():
    p = at(S.RENDERING)
    p.fail(FailureCode.JOB_FAILED, JobKind.RENDER, T1)
    with pytest.raises(InvalidStateTransition):
        p.finished_short("sh0")
