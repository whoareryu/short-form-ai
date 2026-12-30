import json
from datetime import date

import httpx
import pytest

from devlog import codexgate, post, reelqueue, sources
from devlog.publish import PublishError

_REAL_REVIEW = post._review  # 자동 픽스처가 바꾸기 전 진짜 함수
TODAY = date(2026, 12, 12)
DAY = "2026-12-12"  # 19:00에 그날 일지를 올린다


class Reviews:
    """가짜 교차검증: 정해 둔 판정을 돌려주고 부른 항목을 적는다."""

    def __init__(self, verdict=None):
        self.verdict = verdict or codexgate.Verdict(True, [])
        self.calls = []

    def __call__(self, folder, video, kind, base):
        self.calls.append((folder.name, video, kind))
        return self.verdict


@pytest.fixture(autouse=True)
def reviews(monkeypatch):
    """기본은 통과(실제 codex를 부르지 않는다). 막는 경우는 각 테스트가 run(review=...)으로 준다."""
    r = Reviews()
    monkeypatch.setattr(post, "_review", r)
    return r


@pytest.fixture(autouse=True)
def watermark_checked(monkeypatch):
    """테스트 대기열의 가짜 원본은 워터마크가 없다고 확인한 것으로 둔다(확인 기록이 없는 원본은 post가 거부한다)."""
    for name in ("s", "t", "old", "new", "camping", "barcelona", "flowers", "ba-x"):
        monkeypatch.setitem(sources.WATERMARK, name, False)


RENDER = {"render": {"segments": "segments.json"}}  # 새 구성 편 표시(다시 만들 수 있는 구간)


def _devlog(base, name=DAY, published=False):
    d = base / name
    d.mkdir(parents=True)
    (d / "devlog.mp4").write_bytes(b"d")
    (d / "caption.txt").write_text("c", encoding="utf-8")
    if published:
        (d / "published.json").write_text("{}")
    return d


def _queue(base, source="s", short_id="1"):
    reel = base / f"{source}{short_id}.mp4"
    reel.write_bytes(b"r")
    return reelqueue.add(base, source, short_id, reel, "cap", RENDER)


def _posts(base, records):
    (base / post.POSTS).write_text(json.dumps(records), encoding="utf-8")


def _read(base):
    return json.loads((base / post.POSTS).read_text(encoding="utf-8"))


class Sender:
    """실제 publish처럼 성공하면 폴더에 published.json을 쓰는 가짜."""

    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, folder, video):
        self.calls.append((folder.name, video))
        if self.error:
            raise self.error
        (folder / "published.json").write_text(json.dumps({"date": folder.name, "how": "api", "media_id": "M1"}))
        return "M1"










def test_post_nothing_to_post(tmp_path):
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [] and not (tmp_path / post.POSTS).exists()


def test_post_runs_once_per_day(tmp_path):
    _devlog(tmp_path)
    _posts(tmp_path, [{"date": "2026-12-12", "kind": "devlog", "media_id": "X", "source": None}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_failure_keeps_queue_item(tmp_path, capsys):
    item = _queue(tmp_path)
    send = Sender(PublishError("깨짐"))
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 1
    assert item.exists() and not (tmp_path / post.POSTS).exists()
    assert "게시 실패: 깨짐" in capsys.readouterr().err


def test_post_http_failure_returns_error(tmp_path):
    _queue(tmp_path)
    assert post.run(TODAY, tmp_path, Sender(httpx.ConnectError("끊김")), kind="beforeafter") == 1


def test_post_skips_old_devlog(tmp_path):
    _devlog(tmp_path, name="2026-12-10")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_already_published_send_is_not_failure(tmp_path):
    _devlog(tmp_path)
    assert post.run(TODAY, tmp_path, lambda f, v: None) == 0
    assert not (tmp_path / post.POSTS).exists()






def _leftover(base, at):
    item = _queue(base, "old", "9")
    (item / "published.json").write_text(json.dumps({"date": item.name, "how": "api", "media_id": "OLD", "at": at}))
    return item


def test_post_recovers_published_queue_item(tmp_path):
    item = _leftover(tmp_path, "2026-12-11T03:00:00+00:00")
    other = _queue(tmp_path, "new", "1")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    moved = tmp_path / reelqueue.POSTED / "2026-12-11"
    rec = json.loads((moved / "published.json").read_text())
    assert not item.exists() and rec["date"] == "2026-12-11" and rec["source"] == "old" and rec["short_id"] == "9"
    posts = _read(tmp_path)
    assert posts[0] == {"date": "2026-12-11", "kind": "beforeafter", "media_id": "OLD", "source": "old"}
    assert send.calls == [(other.name, "reel.mp4")]
    assert posts[-1]["date"] == "2026-12-12"


def test_post_recovered_today_counts_as_posted(tmp_path):
    _leftover(tmp_path, "2026-12-12T03:00:00+00:00")
    _queue(tmp_path, "new", "1")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [] and (tmp_path / reelqueue.POSTED / "2026-12-12").exists()


def test_post_records_before_move(tmp_path, monkeypatch):
    import pytest
    _queue(tmp_path)

    def boom(folder, day):
        raise OSError("디스크")

    monkeypatch.setattr(post, "_move_to_posted", boom)
    with pytest.raises(OSError):
        post.run(TODAY, tmp_path, Sender(), kind="beforeafter")
    assert _read(tmp_path)[0]["date"] == "2026-12-12"


def test_post_refuses_existing_destination(tmp_path, capsys):
    item = _queue(tmp_path)
    (tmp_path / reelqueue.POSTED / "2026-12-12").mkdir(parents=True)
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 1
    assert send.calls == [] and item.exists() and "이미 있다" in capsys.readouterr().err
    assert list((tmp_path / reelqueue.POSTED / "2026-12-12").iterdir()) == []


class RealishSender(Sender):
    """실제 publish처럼 published.json이 이미 있으면 None을 돌려준다."""

    def __call__(self, folder, video):
        if (folder / "published.json").exists():
            self.calls.append((folder.name, video))
            return None
        return super().__call__(folder, video)


def test_post_skips_manual_published_queue_item(tmp_path, capsys):
    manual = _queue(tmp_path, "camping", "1")
    (manual / "published.json").write_text(json.dumps({"how": "manual"}))
    other = _queue(tmp_path, "barcelona", "2")
    send = RealishSender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [(other.name, "reel.mp4")] and manual.exists()
    assert f"대기열 항목 {manual.name}: 사람 확인 필요" in capsys.readouterr().err
    assert _read(tmp_path)[-1]["source"] == "barcelona"






def test_post_manual_published_today_counts(tmp_path):
    today = date(2026, 12, 10)
    d = tmp_path / "2026-12-09"
    d.mkdir()
    (d / "devlog.mp4").write_bytes(b"d")
    (d / "caption.txt").write_text("c", encoding="utf-8")
    (tmp_path / "2026-12-10").mkdir()
    (tmp_path / "2026-12-10" / "published.json").write_text(json.dumps({"how": "manual"}))
    send = Sender()
    assert post.run(today, tmp_path, send) == 0
    assert send.calls == []


def test_post_api_published_at_counts_in_kst(tmp_path):
    out = _devlog(tmp_path, name="2026-12-10")
    (out / "published.json").write_text(json.dumps({"how": "api", "media_id": "X", "at": "2026-12-11T15:30:00+00:00"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_beforeafter_folder_counts(tmp_path):
    done = tmp_path / reelqueue.POSTED / "2026-12-12"
    done.mkdir(parents=True)
    (done / "published.json").write_text(json.dumps({"how": "manual"}))
    _queue(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == []


def test_post_second_failure_moves_item_to_failed(tmp_path):
    item = _queue(tmp_path)
    other = _queue(tmp_path, "t", "2")
    send = Sender(PublishError("깨짐"))
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 1
    _posts(tmp_path, [])
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 1
    assert not item.exists() and (tmp_path / "queue" / reelqueue.FAILED / item.name / "reel.mp4").exists()
    assert reelqueue.items(tmp_path) == [other]
    ok = Sender()
    assert post.run(TODAY, tmp_path, ok, kind="beforeafter") == 0
    assert ok.calls == [(other.name, "reel.mp4")]




def test_post_skips_item_left_publishing(tmp_path, capsys):
    stuck = _queue(tmp_path, "camping", "1")
    (stuck / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-11T10:00:00+00:00"}))
    other = _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [(other.name, "reel.mp4")] and stuck.exists()
    assert f"대기열 항목 {stuck.name}: 사람 확인 필요" in capsys.readouterr().err


def test_post_skips_devlog_left_publishing(tmp_path):
    out = _devlog(tmp_path)
    (out / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-11T10:00:00+00:00"}))
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def _posted_folder(base, day, source, short_id, **extra):
    d = base / reelqueue.POSTED / day
    d.mkdir(parents=True)
    rec = {"date": day, "how": "api", "media_id": f"M-{day}", "source": source, "short_id": short_id, **extra}
    (d / "published.json").write_text(json.dumps(rec), encoding="utf-8")


def test_post_skips_second_short_of_posted_source(tmp_path, capsys):
    """원본당 1편: 같은 원본 두 번째 편은 건너뛰고 다른 원본을 올린다."""
    _posted_folder(tmp_path, "2026-12-11", "flowers", "short-1")
    second = _queue(tmp_path, "flowers", "short-2")
    other = _queue(tmp_path, "camping", "short-1")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [(other.name, "reel.mp4")] and second.exists()
    assert "flowers-short-2" in capsys.readouterr().out


def test_post_nothing_when_only_posted_sources_left(tmp_path):
    """posts.json에만 남은 게시도 세고, 내린 게시(removed_at)도 이미 올린 원본으로 센다."""
    _posts(tmp_path, [{"date": "2026-12-10", "kind": "beforeafter", "media_id": "X", "source": "flowers",
                       "removed_at": "2026-12-11T00:00:00+00:00"}])
    _posted_folder(tmp_path, "2026-12-11", "camping", "short-1", removed_at="2026-12-11T00:00:00+00:00")
    _queue(tmp_path, "flowers", "short-2")
    _queue(tmp_path, "camping", "short-2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == []


def _ambiguous(folder, video, send):
    send.calls.append((folder.name, video))
    (folder / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-12T10:00:00+00:00"}))
    raise httpx.ReadTimeout("늦음")




def test_post_publishing_marker_today_counts(tmp_path):
    stuck = _queue(tmp_path, "camping", "1")
    (stuck / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-12T01:00:00+00:00"}))
    _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == []


def test_post_counts_manual_queue_marker_today(tmp_path):
    manual = _queue(tmp_path, "camping", "1")
    (manual / "published.json").write_text(json.dumps({"how": "manual", "date": "2026-12-12"}))
    _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == []


def test_post_bad_manual_at_uses_folder_date(tmp_path):
    out = _devlog(tmp_path)
    (out / "published.json").write_text(json.dumps({"how": "manual", "at": "어제 저녁"}))
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_manual_date_wins_over_folder_name(tmp_path):
    old = tmp_path / "2026-12-10"
    old.mkdir()
    (old / "published.json").write_text(json.dumps({"how": "manual", "date": "2026-12-12"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_devlog_posts_todays_devlog(tmp_path):
    """19:00(기본 devlog)은 그날 날짜 폴더의 일지를 올린다. 전후 비교 대기열은 건드리지 않는다."""
    out = _devlog(tmp_path)
    item = _queue(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(DAY, "devlog.mp4")] and (out / "published.json").exists() and item.exists()
    assert _read(tmp_path) == [{"date": DAY, "kind": "devlog", "media_id": "M1", "source": None}]


def test_post_beforeafter_posts_queue_item(tmp_path):
    _devlog(tmp_path)
    item = _queue(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [(item.name, "reel.mp4")]
    moved = tmp_path / reelqueue.POSTED / DAY
    assert not item.exists() and (moved / "reel.mp4").exists()
    rec = json.loads((moved / "published.json").read_text())
    assert rec["date"] == DAY and rec["source"] == "s" and rec["short_id"] == "1"
    assert _read(tmp_path) == [{"date": DAY, "kind": "beforeafter", "media_id": "M1", "source": "s"}]


def test_post_kinds_count_separately(tmp_path):
    """정오에 전후 비교를 올렸어도 19:00 일지는 올리고, 그 반대도 같다."""
    _devlog(tmp_path)
    _queue(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert post.run(TODAY, tmp_path, send) == 0
    assert [v for _, v in send.calls] == ["reel.mp4", "devlog.mp4"]
    assert post.run(TODAY, tmp_path, send) == 0 and post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert len(send.calls) == 2


def test_post_beforeafter_avoids_last_source(tmp_path):
    camping = _queue(tmp_path, "camping", "1")
    barcelona = _queue(tmp_path, "barcelona", "2")
    _posts(tmp_path, [{"date": "2026-12-10", "kind": "beforeafter", "media_id": "X", "source": "camping"},
                      {"date": "2026-12-11", "kind": "devlog", "media_id": "Y", "source": None}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [(barcelona.name, "reel.mp4")] and camping.exists()


def _ambiguous(folder, video, send):
    send.calls.append((folder.name, video))
    (folder / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-12T10:00:00+00:00"}))
    raise httpx.ReadTimeout("늦음")


def test_post_ambiguous_failure_asks_human(tmp_path, capsys):
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, lambda f, v: _ambiguous(f, v, send)) == 1
    assert len(send.calls) == 1 and not (tmp_path / post.POSTS).exists()
    assert "게시 결과를 알 수 없다, 사람 확인 필요" in capsys.readouterr().err


def test_main_devlog_makes_before_posting(monkeypatch):
    calls = []
    monkeypatch.setattr(post.daily, "run", lambda day, base: calls.append(("make", day)) or 0)
    monkeypatch.setattr(post, "run", lambda day, base, kind: calls.append(("post", day, kind)) or 0)
    assert post.main(["--date", DAY]) == 0
    assert calls == [("make", TODAY), ("post", TODAY, "devlog")]
    calls.clear()
    assert post.main(["--date", DAY, "--kind", "beforeafter"]) == 0
    assert calls == [("post", TODAY, "beforeafter")]  # 전후 비교는 일지를 만들지 않는다


TAGS = {"hook": "question", "format": "comparison_test", "cta": "search"}


def test_post_copies_plan_link_from_queue_meta(tmp_path):
    reel = tmp_path / "v.mp4"
    reel.write_bytes(b"r")
    reelqueue.add(tmp_path, "promo-matcha", "1", reel, "cap", {"plan_id": "c-20261217-matcha-01", "tags": TAGS})
    assert post.run(TODAY, tmp_path, Sender(), kind="beforeafter") == 0
    assert _read(tmp_path) == [{"date": DAY, "kind": "beforeafter", "media_id": "M1", "source": "promo-matcha",
                                "plan_id": "c-20261217-matcha-01", "tags": TAGS}]


def test_post_recover_copies_plan_link(tmp_path):
    reel = tmp_path / "v.mp4"
    reel.write_bytes(b"r")
    item = reelqueue.add(tmp_path, "var-a", "1", reel, "cap", {"plan_id": "c-a", "tags": TAGS})
    (item / "published.json").write_text(json.dumps({"media_id": "OLD", "at": "2026-12-11T03:00:00+00:00"}))
    assert post.run(TODAY, tmp_path, Sender(), kind="beforeafter") == 0
    assert _read(tmp_path)[0] == {"date": "2026-12-11", "kind": "beforeafter", "media_id": "OLD", "source": "var-a",
                                  "plan_id": "c-a", "tags": TAGS}


def _var(base, source="var-r1", short_id="20261217-0100", gate=True, passed=True, caption="cap\n#CutPick #개발일지\n"):
    """var- 항목과 gate.json(검사 기록). gate의 sha256은 넣는 파일과 같다."""
    import hashlib
    reel = base / f"{source}.mp4"
    reel.write_bytes(source.encode())
    g = {"pass": passed, "video_sha256": hashlib.sha256(source.encode()).hexdigest(),
         "caption_sha256": hashlib.sha256(caption.encode()).hexdigest()}
    extra = {"gate.json": json.dumps(g)} if gate else None
    return reelqueue.add(base, source, short_id, reel, caption, {"plan_id": "c-a", "tags": TAGS}, extra=extra)


def test_post_var_item_with_matching_gate_posts(tmp_path):
    _var(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter", notify=lambda t, b: None) == 0
    assert send.calls and _read(tmp_path)[0]["source"] == "var-r1"
    assert _read(tmp_path)[0]["plan_id"] == "c-a" and _read(tmp_path)[0]["tags"] == TAGS


def _blocked(tmp_path, item):
    notes = []
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter", notify=lambda t, b: notes.append(t)) == 1
    assert send.calls == [] and not item.exists() and (tmp_path / "queue" / "failed" / item.name).is_dir()
    assert not (tmp_path / post.POSTS).exists() and len(notes) == 1


def test_post_var_blocks_changed_video(tmp_path):
    item = _var(tmp_path)
    (item / "reel.mp4").write_bytes(b"other")
    _blocked(tmp_path, item)


def test_post_var_blocks_changed_caption(tmp_path):
    item = _var(tmp_path)
    (item / "caption.txt").write_text("cap\n#CutPick #개발일지\n ", encoding="utf-8")
    _blocked(tmp_path, item)


def test_post_var_blocks_missing_or_failed_gate(tmp_path):
    _blocked(tmp_path, _var(tmp_path, gate=False))
    _blocked(tmp_path, _var(tmp_path, source="var-r2", passed=False))


def test_post_pause_var_skips_var_but_posts_others(tmp_path):
    _var(tmp_path)
    reel = tmp_path / "b.mp4"
    reel.write_bytes(b"b")
    reelqueue.add(tmp_path, "ba-x", "1", reel, "cap", RENDER)
    (tmp_path / "queue" / reelqueue.PAUSE_VAR).touch()
    send = Sender()
    assert post.run(TODAY, tmp_path, send, kind="beforeafter") == 0
    assert send.calls == [("ba-x-1", "reel.mp4")]


def test_every_post_is_reviewed_right_before_sending(tmp_path, reviews):
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert reviews.calls == [(DAY, "devlog.mp4", "devlog")] and send.calls == [(DAY, "devlog.mp4")]


def test_failed_review_blocks_devlog_and_notifies(tmp_path):
    folder = _devlog(tmp_path)
    send, notes = Sender(), []
    bad = Reviews(codexgate.Verdict(False, ["훅이 명사로 끝난다"]))
    assert post.run(TODAY, tmp_path, send, review=bad, notify=lambda t, b: notes.append((t, b))) == 1
    assert send.calls == [] and folder.is_dir()  # 개발 일지 폴더는 그대로
    assert "교차검증" in notes[0][0] and "훅이 명사로 끝난다" in notes[0][1]
    assert not (tmp_path / post.POSTS).exists()


def test_gemini_fail_after_codex_pass_blocks_as_needs_human(tmp_path):
    folder = _devlog(tmp_path)
    send, notes = Sender(), []
    human = Reviews(codexgate.Verdict(False, ["[Gemini] [디자인] 템플릿 티"], "사람 확인 필요: codex는 통과, 두 번째 검토(Gemini) 불합격",
                                      needs_human=True))
    assert post.run(TODAY, tmp_path, send, review=human, notify=lambda t, b: notes.append((t, b))) == 1
    assert send.calls == [] and folder.is_dir()
    assert "사람 확인 필요" in notes[0][0] and "사람 확인 필요" in notes[0][1]
    assert "템플릿 티" in notes[0][1]  # Gemini 지적도 알림에 넣는다


def test_gemini_fail_holds_queue_item_for_human_and_ok_revives_it(tmp_path, monkeypatch):
    folder = _queue(tmp_path, source="promo-x")
    send, notes = Sender(), []
    human = Reviews(codexgate.Verdict(False, ["[Gemini] [문장] 번역투"], "사람 확인 필요: codex는 통과, 두 번째 검토(Gemini) 불합격",
                                      needs_human=True))
    assert post.run(TODAY, tmp_path, send, kind="beforeafter", review=human,
                    notify=lambda t, b: notes.append((t, b))) == 1
    assert send.calls == [] and folder.is_dir() and (folder / reelqueue.HUMAN_HOLD).is_file()  # failed로 옮기지 않는다
    assert not (tmp_path / reelqueue.QUEUE / reelqueue.FAILED / folder.name).exists()
    assert reelqueue.held(tmp_path) == [folder] and reelqueue.items(tmp_path) == []  # 자동으로 다시 고르지 않는다
    assert "번역투" in notes[0][1] and reelqueue.HUMAN_OK in notes[0][1]
    # 사람이 괜찮다고 보면 보류를 지우고 human-ok.json을 둔다: Gemini 대신 '사람이 확인함'으로 건너뛴다
    (folder / reelqueue.HUMAN_HOLD).unlink()
    (folder / reelqueue.HUMAN_OK).write_text("{}", encoding="utf-8")
    assert reelqueue.items(tmp_path) == [folder]
    seen = {}
    monkeypatch.setattr(codexgate, "review", lambda *a, **k: seen.update(k) or codexgate.Verdict(True, []))
    monkeypatch.setattr(post.geminigate, "judge_from_env", lambda: pytest.fail("사람이 확인한 항목은 Gemini에 묻지 않는다"))
    assert _REAL_REVIEW(folder, "reel.mp4", "beforeafter", tmp_path).passed
    with pytest.raises(codexgate.SecondSkip, match="사람이 확인함"):
        seen["second"](None, {}, {}, "promo")


def test_codex_error_blocks_queue_item_and_moves_it_to_failed(tmp_path):
    folder = _queue(tmp_path, source="promo-x")
    send, notes = Sender(), []
    broken = Reviews(codexgate.Verdict(False, [], "CodexError: codex를 찾지 못했다"))
    assert post.run(TODAY, tmp_path, send, kind="beforeafter", review=broken,
                    notify=lambda t, b: notes.append((t, b))) == 1
    assert send.calls == [] and not folder.exists()
    assert (tmp_path / reelqueue.QUEUE / reelqueue.FAILED / folder.name).is_dir()
    assert "codex를 찾지 못했다" in notes[0][1]


def test_unexpected_review_exception_blocks_and_notifies(tmp_path):
    folder = _queue(tmp_path, source="promo-x")
    send, notes = Sender(), []

    def boom(*a):
        raise RuntimeError("meta가 깨졌다")

    assert post.run(TODAY, tmp_path, send, kind="beforeafter", review=boom,
                    notify=lambda t, b: notes.append((t, b))) == 1
    assert send.calls == [] and not folder.exists()  # 올리지 않고 failed로
    assert (tmp_path / reelqueue.QUEUE / reelqueue.FAILED / folder.name).is_dir()
    assert "RuntimeError" in notes[0][1]


def test_var_gate_recheck_runs_before_codex(tmp_path, monkeypatch):
    folder = _queue(tmp_path, source="var-row")
    monkeypatch.setattr(post.variantqueue, "gate_problem", lambda f: "gate.json이 없다")
    review = Reviews()
    assert post.run(TODAY, tmp_path, Sender(), kind="beforeafter", review=review, notify=lambda *a: None) == 1
    assert review.calls == []  # 기존 재확인에서 막히면 codex까지 가지 않는다
    assert (tmp_path / reelqueue.QUEUE / reelqueue.FAILED / folder.name).is_dir()


@pytest.mark.parametrize("source, meta, why", [
    ("unchecked", RENDER, "워터마크가 없다고 확인하지 않은"),  # sources.WATERMARK에 없다
    ("ba-flowers-macro", RENDER, "워터마크가 없다고 확인하지 않은"),  # 워터마크가 보인다
    ("camping", {"audio": {"music": False}}, "예전 구성"),  # 배경음악은 없지만 render 스펙이 없는 예전 편
    ("camping", {"render": {"cuts": "edl.json"}}, "예전 구성"),  # 2026-12-18 전 맞대기·편집 설명 편(구간 없음)
])
def test_post_rejects_beforeafter_without_watermark_check_or_render(tmp_path, reviews, source, meta, why, capsys):
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"r")
    item = reelqueue.add(tmp_path, source, "1", reel, "cap", meta)
    send, notes = Sender(), []
    assert post.run(TODAY, tmp_path, send, kind="beforeafter", notify=lambda t, b: notes.append(b)) == 1
    assert send.calls == [] and reviews.calls == [] and not item.exists()
    assert (tmp_path / "queue" / "failed" / item.name).is_dir()
    assert why in capsys.readouterr().err and why in notes[0]
