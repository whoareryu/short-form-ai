"""인스타 자동 응답 판단(docs/design/instagram-autoreply.md). 보내기와 기록은 가짜다."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest

from apps.instagram.app.dtos.webhook_dtos import IncomingEvent
from apps.instagram.app.use_cases.autoreply_use_cases import ReceiveWebhookService, SendRepliesService
from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult
from apps.instagram.domain.value_objects.reply_texts import KeywordReply, ReplyTexts
from tests.pure.instagram.fakes import FakeReplyLog, FakeSender, FixedClock

NOW = datetime(2027, 1, 10, 12, tzinfo=UTC)
OWN = "17840000000000001"
TEXTS = ReplyTexts(keyword_replies=(KeywordReply(("기능",), "기능 안내"), KeywordReply(("구조",), "구조 안내"),
                                    KeywordReply(("컷픽", "자료"), "자료 안내")), default_dm_reply="기본 안내")


def comment(cid: str, text: str, sender: str = "u1") -> IncomingEvent:
    return IncomingEvent(kind=ReplyKind.COMMENT, source_id=cid, sender_id=sender, text=text)


def dm(mid: str, text: str, sender: str = "u1", is_echo: bool = False) -> IncomingEvent:
    return IncomingEvent(kind=ReplyKind.DM, source_id=mid, sender_id=sender, text=text, is_echo=is_echo)


@pytest.fixture
def log():
    return FakeReplyLog()


def send(log, sender):
    return SendRepliesService(lambda: nullcontext(log), sender)


def receive(log, events, at=NOW):
    return ReceiveWebhookService(log, FixedClock(at), TEXTS, OWN).execute(events)


@pytest.mark.parametrize("text", ["컷픽", "자료 주세요", "컷 픽 궁금", "CutPick 자 료!"])
def test_keyword_ignores_spaces_and_case(text):
    texts = ReplyTexts(keyword_replies=(KeywordReply(("컷픽", "자료", "cutpick"), "a"),), default_dm_reply="b")
    assert texts.reply_for(text) == "a"


def test_keyword_no_match():
    assert TEXTS.reply_for("좋은 영상이네요") is None


@pytest.mark.parametrize(("text", "reply"), [("기 능", "기능 안내"), ("구조 궁금해요", "구조 안내"), ("자료", "자료 안내")])
def test_each_keyword_gets_its_own_reply(text, reply):
    assert TEXTS.reply_for(text) == reply


@pytest.mark.parametrize("text", ["자료 구조 기능 주세요", "기능 자료", "컷픽 기능"])
def test_several_keywords_pick_first_in_file_order(text):
    """글 안의 위치가 아니라 replies.json 순서상 먼저 나오는 키워드의 문구를 쓴다."""
    assert TEXTS.reply_for(text) == "기능 안내"


def test_texts_reject_over_1000_bytes():
    with pytest.raises(ValueError):  # 3바이트 * 334 = 1002
        ReplyTexts(keyword_replies=(KeywordReply(("자료",), "가" * 334),), default_dm_reply="b")
    with pytest.raises(ValueError):
        ReplyTexts(keyword_replies=(KeywordReply(("자료",), "a"),), default_dm_reply="가" * 334)


@pytest.mark.parametrize("pairs", [(), ((" ",), "a"), (("자료",), " ")])
def test_texts_reject_empty_keywords_or_reply(pairs):
    with pytest.raises(ValueError):
        ReplyTexts(keyword_replies=(KeywordReply(*pairs),) if pairs else (), default_dm_reply="b")


def test_comment_gets_reply_of_its_keyword(log):
    out = receive(log, [comment("c1", "구조"), comment("c2", "기능!")])
    assert [(o.source_id, o.text) for o in out] == [("c1", "구조 안내"), ("c2", "기능 안내")]


def test_dm_gets_reply_of_its_keyword(log):
    assert [o.text for o in receive(log, [dm("m1", "구조 알려 주세요")])] == ["구조 안내"]


def test_comment_with_keyword_sends_private_reply(log):
    out = receive(log, [comment("c1", "자료 받고 싶어요")])
    assert [(o.kind, o.source_id, o.text) for o in out] == [(ReplyKind.COMMENT, "c1", "자료 안내")]
    assert log.rows["c1"].result == ReplyResult.PENDING


def test_comment_without_keyword_is_skipped(log):
    assert receive(log, [comment("c1", "멋져요")]) == []
    assert log.rows["c1"].result == ReplyResult.SKIPPED


def test_same_comment_twice_replies_once(log):
    assert len(receive(log, [comment("c1", "컷픽")])) == 1
    assert receive(log, [comment("c1", "컷픽")]) == []


def test_own_comment_and_echo_are_ignored(log):
    assert receive(log, [comment("c1", "컷픽", sender=OWN), dm("m1", "자료", is_echo=True),
                         dm("m2", "자료", sender=OWN)]) == []
    assert log.rows == {}


def test_dm_without_keyword_gets_default_text(log):
    out = receive(log, [dm("m1", "안녕하세요")])
    assert [(o.kind, o.sender_id, o.text) for o in out] == [(ReplyKind.DM, "u1", "기본 안내")]


def test_dm_with_keyword_gets_keyword_text(log):
    assert [o.text for o in receive(log, [dm("m1", "자료 부탁해요")])] == ["자료 안내"]


def test_dm_replies_once_per_24_hours_per_sender(log):
    assert len(receive(log, [dm("m1", "안녕"), dm("m2", "자료")])) == 1
    assert log.rows["m2"].result == ReplyResult.SKIPPED
    assert receive(log, [dm("m3", "또")], at=NOW + timedelta(hours=23)) == []
    assert len(receive(log, [dm("m4", "또")], at=NOW + timedelta(hours=24, seconds=1))) == 1
    assert len(receive(log, [dm("m5", "다른 사람", sender="u2")], at=NOW + timedelta(hours=1))) == 1


def test_failed_dm_does_not_block_next_dm(log):
    out = receive(log, [dm("m1", "안녕")])
    send(log, FakeSender(fail=True)).execute(out)
    assert len(receive(log, [dm("m2", "안녕")], at=NOW + timedelta(minutes=1))) == 1


def test_send_marks_sent_with_right_recipient(log):
    sender = FakeSender()
    send(log, sender).execute(receive(log, [comment("c1", "컷픽"), dm("m1", "hi", sender="u9")]))
    assert sender.sent == [("comment", "c1", "자료 안내"), ("dm", "u9", "기본 안내")]
    assert log.rows["c1"].result == ReplyResult.SENT and log.rows["m1"].result == ReplyResult.SENT


def test_send_failure_is_recorded_and_logged(log, caplog):
    send(log, FakeSender(fail=True)).execute(receive(log, [comment("c1", "컷픽")]))
    assert log.rows["c1"].result == ReplyResult.FAILED
    assert "c1" in caplog.text


def test_dm_locks_sender_before_24_hour_check(log):
    receive(log, [dm("m1", "안녕", sender="u7"), comment("c1", "컷픽", sender="u8")])
    assert log.locked == ["u7"]  # 같은 사람의 동시 DM이 순서대로 판정되게. 댓글은 id 유일 키로 충분하다


def test_unexpected_error_fails_only_that_reply_and_continues(log, caplog):
    sender = FakeSender(crash_on="c1")
    send(log, sender).execute(receive(log, [comment("c1", "컷픽"), comment("c2", "컷픽")]))
    assert log.rows["c1"].result == ReplyResult.FAILED and log.rows["c2"].result == ReplyResult.SENT
    assert [to for _, to, _ in sender.sent] == ["c2"]
    assert "c1" in caplog.text


def test_record_error_does_not_stop_next_reply(log, caplog):
    def scope():
        if not scope.called:
            scope.called = True
            raise RuntimeError("DB 끊김")
        return nullcontext(log)
    scope.called = False
    sender = FakeSender()
    SendRepliesService(scope, sender).execute(receive(log, [comment("c1", "컷픽"), comment("c2", "컷픽")]))
    assert log.rows["c2"].result == ReplyResult.SENT and len(sender.sent) == 2


def test_entity_only_leaves_pending_once(log):
    receive(log, [comment("c1", "컷픽")])
    reply = log.rows["c1"]
    reply.mark_sent()
    with pytest.raises(ValueError):
        reply.mark_failed()


LONG_ID = "18012345678901234"


def test_failure_logs_do_not_contain_full_source_id(log, caplog):
    send(log, FakeSender(fail=True)).execute(receive(log, [comment(LONG_ID, "컷픽")]))
    assert LONG_ID not in caplog.text and "180123…" in caplog.text


def test_crash_logs_do_not_contain_full_source_id(log, caplog):
    send(log, FakeSender(crash_on=LONG_ID)).execute(receive(log, [comment(LONG_ID, "컷픽")]))
    assert LONG_ID not in caplog.text and "180123…" in caplog.text
