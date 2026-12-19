"""인스타 웹훅 API(docs/design/instagram-autoreply.md). 그래프 API는 가짜로 바꾸고 DB는 실제로 돈다."""

import hashlib
import hmac
import json
import secrets
import threading
import time
from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from apps.instagram.adapter.outbound.repositories.sqlalchemy_reply_log import SqlAlchemyReplyLog
from apps.instagram.app.dtos.webhook_dtos import IncomingEvent
from apps.instagram.app.use_cases.autoreply_use_cases import ReceiveWebhookService, SendRepliesService
from apps.instagram.domain.value_objects.reply_kind import ReplyKind
from apps.instagram.dependencies.instagram_dependencies import (
    InstagramConfig,
    get_instagram_config,
    get_message_sender,
    get_send_replies,
    load_reply_texts,
)
from apps.instagram.adapter.outbound.clock.system_clock import SystemClock
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session, get_session_factory
from main import app
from tests.pure.instagram.fakes import FakeSender

URL = "/api/instagram/webhook"
OWN = "17840000000000001"
CONFIG = InstagramConfig(verify_token="verify-me", app_secret="app-secret", ig_user_id=OWN, token="page-token")


def sign(raw: bytes, secret: str = CONFIG.app_secret) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def post(client: TestClient, payload: dict, signature: str | None = "auto"):
    raw = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers["X-Hub-Signature-256"] = sign(raw) if signature == "auto" else signature
    return client.post(URL, content=raw, headers=headers)


def comment_payload(cid: str, text: str, sender: str = "u1") -> dict:
    return {"object": "instagram", "entry": [{"id": OWN, "time": 1, "changes": [
        {"field": "comments", "value": {"id": cid, "text": text, "from": {"id": sender, "username": "x"},
                                        "media": {"id": "m", "media_product_type": "REELS"}}}]}]}


def dm_payload(mid: str, text: str, sender: str = "u1", is_echo: bool = False) -> dict:
    message = {"mid": mid, "text": text, **({"is_echo": True} if is_echo else {})}
    return {"object": "instagram", "entry": [{"id": OWN, "time": 1, "messaging": [
        {"sender": {"id": sender}, "recipient": {"id": OWN}, "timestamp": 1, "message": message}]}]}


def uid(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def client(db_session, sender):
    app.dependency_overrides.update({
        get_session: lambda: db_session,
        get_instagram_config: lambda: CONFIG,
        get_send_replies: lambda: SendRepliesService(lambda: nullcontext(SqlAlchemyReplyLog(db_session)), sender),
    })
    yield TestClient(app)
    app.dependency_overrides.clear()


def verify(client: TestClient, token: str, mode: str = "subscribe"):
    return client.get(URL, params={"hub.mode": mode, "hub.verify_token": token, "hub.challenge": "1158201444"})


def test_verify_returns_challenge_as_text(client):
    res = verify(client, "verify-me")
    assert res.status_code == 200 and res.text == "1158201444"
    assert res.headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize(("token", "mode"), [("wrong", "subscribe"), ("verify-me", "unsubscribe"), ("", "subscribe")])
def test_verify_rejects_wrong_token_or_mode(client, token, mode):
    assert verify(client, token, mode).status_code == 403


@pytest.mark.parametrize("signature", [None, "sha256=" + "0" * 64, "nonsense", sign(b"other")])
def test_post_rejects_missing_or_wrong_signature(client, sender, signature):
    res = post(client, comment_payload(uid("c"), "컷픽"), signature=signature)
    assert res.status_code == 403
    assert sender.sent == []


def test_post_rejects_signature_with_other_secret(client, sender):
    raw = json.dumps(comment_payload(uid("c"), "컷픽")).encode()
    res = client.post(URL, content=raw, headers={"X-Hub-Signature-256": sign(raw, "other-secret")})
    assert res.status_code == 403


def test_disabled_returns_404(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "ig_autoreply_enabled", False)
    app.dependency_overrides[get_session] = lambda: db_session
    try:
        client = TestClient(app)
        assert verify(client, "verify-me").status_code == 404
        assert post(client, comment_payload(uid("c"), "컷픽")).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_config_needs_switch_and_every_secret(monkeypatch):
    s = get_settings()
    values = {"ig_autoreply_enabled": True, "ig_webhook_verify_token": SecretStr("v"),
              "ig_app_secret": SecretStr("a"), "ig_user_id": OWN, "ig_messaging_token": SecretStr("t")}
    for name, value in values.items():
        monkeypatch.setattr(s, name, value)
    assert get_instagram_config() == InstagramConfig("v", "a", OWN, "t")
    monkeypatch.setattr(s, "ig_messaging_token", SecretStr(""))
    assert get_instagram_config() is None
    monkeypatch.setattr(s, "ig_messaging_token", SecretStr("t"))
    monkeypatch.setattr(s, "ig_autoreply_enabled", False)
    assert get_instagram_config() is None


def test_comment_with_keyword_sends_private_reply_once(client, sender, db_session):
    cid = uid("c")
    assert post(client, comment_payload(cid, "자 료 주세요")).status_code == 200
    assert post(client, comment_payload(cid, "자 료 주세요")).status_code == 200  # 메타가 다시 보낸 같은 댓글
    assert [(kind, to) for kind, to, _ in sender.sent] == [("comment", cid)]
    assert "cutpick.co.kr" in sender.sent[0][2]
    row = db_session.scalars(select(InstagramAutoReplyOrm).where(InstagramAutoReplyOrm.source_id == cid)).one()
    assert (row.kind, row.sender_id, row.result) == ("comment", "u1", "sent")


def test_comment_without_keyword_is_recorded_as_skipped(client, sender, db_session):
    cid = uid("c")
    assert post(client, comment_payload(cid, "좋은 영상이네요")).status_code == 200
    assert sender.sent == []
    row = db_session.scalars(select(InstagramAutoReplyOrm).where(InstagramAutoReplyOrm.source_id == cid)).one()
    assert row.result == "skipped"


def test_own_comment_and_echo_are_ignored(client, sender):
    assert post(client, comment_payload(uid("c"), "컷픽", sender=OWN)).status_code == 200
    assert post(client, dm_payload(uid("m"), "자료", is_echo=True)).status_code == 200
    assert post(client, dm_payload(uid("m"), "자료", sender=OWN)).status_code == 200
    assert sender.sent == []


def test_dm_once_per_24_hours_and_keyword_text(client, sender):
    person, other = uid("u"), uid("u")
    assert post(client, dm_payload(uid("m"), "자료 부탁해요", sender=person)).status_code == 200
    assert post(client, dm_payload(uid("m"), "안녕하세요", sender=person)).status_code == 200
    assert post(client, dm_payload(uid("m"), "안녕하세요", sender=other)).status_code == 200
    assert [(kind, to) for kind, to, _ in sender.sent] == [("dm", person), ("dm", other)]
    keyword_text, default_text = sender.sent[0][2], sender.sent[1][2]
    assert keyword_text != default_text and "자료" in keyword_text


def test_unknown_fields_and_events_are_ignored(client, sender):
    payload = {"object": "instagram", "new": 1, "entry": [{"id": OWN, "changes": [
        {"field": "mentions", "value": {"media_id": "x"}}], "messaging": [
        {"sender": {"id": "u1"}, "read": {"mid": "x"}}]}]}
    assert post(client, payload).status_code == 200
    assert sender.sent == []


def test_saved_with_real_session_then_sent_in_background():
    """실제 get_session(commit)과 백그라운드 자체 세션으로 저장 → 다시 조회."""
    fake, cid = FakeSender(), uid("c")
    app.dependency_overrides.update({get_instagram_config: lambda: CONFIG, get_message_sender: lambda: fake})
    try:
        assert post(TestClient(app), comment_payload(cid, "컷픽")).status_code == 200
        with get_session_factory()() as session:
            row = session.scalars(select(InstagramAutoReplyOrm).where(InstagramAutoReplyOrm.source_id == cid)).one()
            assert row.result == "sent"
        assert [to for _, to, _ in fake.sent] == [cid]
    finally:
        app.dependency_overrides.clear()
        with get_session_factory().begin() as session:
            session.execute(delete(InstagramAutoReplyOrm).where(InstagramAutoReplyOrm.source_id == cid))


@pytest.mark.parametrize(("comment_text", "opening"), [
    ("기능", "CutPick 기능을"), ("사용법", "CutPick 사용법을"), ("구조", "CutPick 구조를"),
    ("컷픽", "CutPick 안내 자료"), ("자료", "CutPick 안내 자료"),
    ("기능 자료 주세요", "CutPick 기능을"),  # 카드뉴스 캡션의 '정리한 자료'가 섞여도 그 세트의 문구
])
def test_reply_file_keyword_gets_promised_text(comment_text, opening):
    texts = load_reply_texts()  # ReplyTexts가 문구마다 UTF-8 1000바이트 이하를 검사한다
    assert texts.reply_for(comment_text).startswith(opening)


def test_reply_file_no_keyword_gets_nothing():
    assert load_reply_texts().reply_for("안녕") is None


@pytest.mark.parametrize("payload", [
    {"entry": [{"changes": [{"field": "comments", "value": {"id": "c", "text": None, "from": {"id": "u1"}}}]}]},
    {"entry": [{"messaging": [{"sender": {"id": "u1"}, "message": {"mid": "m", "text": ["x"]}}]}]},
    {"entry": "이상한 값"},
    [1, 2],
])
def test_malformed_items_are_skipped_with_200(client, sender, payload, caplog):
    """서명이 맞는 본문은 메타가 보낸 것이다. 400·500이면 메타가 계속 다시 보내므로 건너뛰고 200."""
    assert post(client, payload).status_code == 200
    assert sender.sent == []
    assert caplog.records


def test_malformed_item_does_not_drop_good_ones(client, sender):
    good = uid("c")
    payload = {"entry": [{"changes": [
        {"field": "comments", "value": {"id": uid("c"), "text": None, "from": {"id": "u1"}}},
        {"field": "comments", "value": {"id": good, "text": "컷픽", "from": {"id": "u1"}}}]}]}
    assert post(client, payload).status_code == 200
    assert [to for _, to, _ in sender.sent] == [good]


def test_concurrent_dms_from_same_sender_reply_once():
    """실제 DB 두 세션. 앞 트랜잭션이 끝날 때까지 뒤 트랜잭션이 같은 보낸 사람 판정을 기다린다."""
    person, mids = uid("u"), [uid("m"), uid("m")]
    texts = load_reply_texts()

    def service(session):
        return ReceiveWebhookService(SqlAlchemyReplyLog(session), SystemClock(), texts, OWN)

    def event(mid):
        return IncomingEvent(kind=ReplyKind.DM, source_id=mid, sender_id=person, text="안녕")

    second: list = []
    try:
        with get_session_factory().begin() as first_session:
            assert len(service(first_session).execute([event(mids[0])])) == 1

            def run_second():
                with get_session_factory().begin() as s:
                    second.extend(service(s).execute([event(mids[1])]))

            worker = threading.Thread(target=run_second)
            worker.start()
            time.sleep(0.5)
            assert worker.is_alive()  # 잠금을 기다린다
        worker.join(timeout=10)
        assert not worker.is_alive() and second == []
    finally:
        with get_session_factory().begin() as session:
            session.execute(delete(InstagramAutoReplyOrm).where(InstagramAutoReplyOrm.source_id.in_(mids)))
