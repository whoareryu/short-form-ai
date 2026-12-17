"""얼굴 트랙·인물 묶기·faces.json·흐림 시간선·프레임 흐림 테스트. 가짜 검출기·임베더로 cv2 없이 돈다."""

import sys

import numpy as np
import pytest

from faces import models
from faces.models import Det, load_models
from faces.persons import (ATTACH_SAME, MAX_TRACK_THUMBS, MAX_TRACKS, NEAR_KEEP, assign_persons, faces_doc, group,
                           near_persons, person_tracks)
from faces.timeline import (EXPAND, FEATHER, Timeline, smooth, blur_frame, blur_tracks, box_at, cut_frames, is_protagonist,
                            source_time)
from faces.tracks import GOOD_SCORE, is_clear, scan

W, H = 200, 100


def frames(n):
    return [np.zeros((H, W, 3), np.uint8) for _ in range(n)]


def by_frame(dets_per_frame):
    """프레임 순서대로 정해 둔 검출 결과를 돌려주는 가짜 검출기."""
    it = iter(dets_per_frame)
    return lambda frame: next(it)


def const_embed(vec):
    return lambda frame, det: np.asarray(vec, np.float32)


# --- 트랙 잇기 ---

def test_moving_box_is_one_track():
    dets = [[Det(50 + i * 2, 20, 40, 40, 0.9)] for i in range(5)]
    tracks = scan(frames(5), by_frame(dets), const_embed([1, 0]))
    assert len(tracks) == 1
    assert [b[0] for b in tracks[0].boxes] == pytest.approx([0, 0.2, 0.4, 0.6, 0.8])
    assert tracks[0].boxes[0][1:] == pytest.approx((0.25, 0.2, 0.2, 0.4))  # 화면 비율


def test_low_score_is_ignored():
    tracks = scan(frames(2), by_frame([[Det(50, 20, 40, 40, 0.5)], [Det(50, 20, 40, 40, 0.59)]]),
                  const_embed([1, 0]))
    assert tracks == []


def test_two_missed_samples_still_link_three_do_not():
    d = Det(50, 20, 40, 40, 0.9)
    assert len(scan(frames(4), by_frame([[d], [], [], [d]]), const_embed([1, 0]))) == 1
    assert len(scan(frames(5), by_frame([[d], [], [], [], [d]]), const_embed([1, 0]))) == 2


def test_far_apart_faces_are_two_tracks_and_greedy_matching_keeps_them():
    a, b = Det(10, 10, 40, 40, 0.9), Det(140, 10, 40, 40, 0.9)
    tracks = scan(frames(3), by_frame([[a, b], [b, a], [a, b]]), const_embed([1, 0]))
    assert len(tracks) == 2
    assert {round(t.boxes[0][1], 2) for t in tracks} == {0.05, 0.7}
    assert all(len({round(bx[1], 2) for bx in t.boxes}) == 1 for t in tracks)


def test_embedding_uses_top5_clear_faces_only():
    calls = []

    def embed(frame, det):
        calls.append(det)
        return np.array([det.score, 1.0], np.float32)

    dets = [[Det(10, 10, 30, 30, 0.99)]]  # 짧은 변 40px 미만은 임베딩하지 않는다
    dets += [[Det(10, 10, 40, 40, s)] for s in (0.91, 0.8, 0.92, 0.93, 0.95, 0.89, 0.94, 0.96)]
    tracks = scan(frames(len(dets)), by_frame(dets), embed)
    assert all(min(d.w, d.h) >= 40 for d in calls)
    vec = tracks[0].embedding()
    expected = np.array([np.mean([0.92, 0.93, 0.94, 0.95, 0.96]), 1.0])  # 점수 0.9 미만은 빼고 높은 5개
    assert vec == pytest.approx(expected / np.linalg.norm(expected), abs=1e-5)


def test_clear_face_needs_size_score_and_margin():
    assert is_clear(Det(50, 20, 40, 40, GOOD_SCORE), W, H)
    assert not is_clear(Det(50, 20, 39, 40, 0.95), W, H)  # 작다
    assert not is_clear(Det(50, 20, 40, 40, GOOD_SCORE - 0.01), W, H)  # 점수가 낮다
    assert not is_clear(Det(50, 0, 40, 40, 0.95), W, H)  # 위 가장자리에 걸렸다
    assert not is_clear(Det(50, -10, 40, 50, 0.95), W, H)  # 화면 밖으로 잘렸다
    assert not is_clear(Det(0, 20, 40, 40, 0.95), W, H)  # 왼쪽
    assert not is_clear(Det(W - 41, 20, 40, 40, 0.95), W, H)  # 오른쪽(여백 2% = 4px 안)
    assert not is_clear(Det(50, H - 41, 40, 40, 0.95), W, H)  # 아래(여백 2px 안)
    # 상자는 안에 있어도 눈·코·입 점이 화면 밖이면(아주 가까운 셀카에서 이마·눈이 잘림) 또렷하지 않다
    eyes_out = (60, 1, 80, 1, 70, 40, 62, 50, 78, 50)
    assert not is_clear(Det(50, 20, 40, 40, 0.95, points=eyes_out), W, H)
    assert is_clear(Det(50, 20, 40, 40, 0.95, points=(60, 30, 80, 30, 70, 40, 62, 50, 78, 50)), W, H)


def test_edge_or_low_score_faces_give_weak_embedding_only_and_no_thumbnail():
    dets = [[Det(50, 0, 50, 50, 0.95)], [Det(50, 1, 50, 50, 0.8)]]
    [track] = scan(frames(2), by_frame(dets), const_embed([1, 0]))
    assert track.embedding() is None
    assert track.weak_embedding() == pytest.approx([1, 0])
    assert track.thumb is None


def test_thumbnail_comes_from_clear_face_even_if_edge_face_is_bigger():
    clear = np.zeros((H, W, 3), np.uint8)
    clear[30:70, 80:120] = 255
    fr = [np.zeros((H, W, 3), np.uint8), clear]
    dets = [[Det(70, 0, 60, 60, 0.95)], [Det(80, 30, 40, 40, 0.95)]]  # 첫 얼굴이 크지만 위에 걸렸다
    [track] = scan(fr, by_frame(dets), const_embed([1, 0]))
    assert np.asarray(track.thumb)[128, 128].tolist() == [255, 255, 255]


def test_track_splits_when_clear_faces_are_different_people():
    # 장면이 바뀌어 같은 자리에 다른 사람이 나오면 트랙을 끊는다(SFace 같은 사람 기준 미만)
    dets = [[Det(50, 20, 40, 40, 0.95)]] * 4
    vecs = iter([[1, 0], [1, 0], [0, 1], [0, 1]])
    tracks = scan(frames(4), by_frame(dets), lambda frame, det: np.asarray(next(vecs), np.float32))
    assert [len(t.boxes) for t in tracks] == [2, 2]
    # 비슷하면(코사인 0.9) 그대로 잇는다
    vecs = iter([[1, 0], [0.9, 0.436], [1, 0], [0.9, 0.436]])
    assert len(scan(frames(4), by_frame(dets), lambda frame, det: np.asarray(next(vecs), np.float32))) == 1


def test_small_faces_only_track_has_no_embedding():
    tracks = scan(frames(2), by_frame([[Det(10, 10, 20, 20, 0.9)]] * 2), const_embed([1, 0]))
    assert tracks[0].embedding() is None


def test_thumbnail_is_256_square_from_largest_face():
    big = np.zeros((H, W, 3), np.uint8)
    big[20:80, 70:130] = 255
    fr = [np.zeros((H, W, 3), np.uint8), big]
    tracks = scan(fr, by_frame([[Det(80, 30, 40, 40, 0.9)], [Det(70, 20, 60, 60, 0.9)]]), const_embed([1, 0]))
    thumb = tracks[0].thumb
    assert thumb.size == (256, 256)
    assert np.asarray(thumb)[128, 128].tolist() == [255, 255, 255]  # 가장 큰(두 번째) 얼굴 프레임


# --- 인물 묶기 ---

def test_group_average_linkage_threshold():
    v = [np.array([1, 0]), np.array([0.9, 0.436]), np.array([0, 1]), np.array([-1, 0])]
    v = [x / np.linalg.norm(x) for x in v]
    groups = sorted(sorted(g) for g in group(v, 0.4))
    assert groups == [[0, 1], [2], [3]]


def _track(n_samples, vec, x=0.1):
    t = scan(frames(n_samples), by_frame([[Det(x * W, 10, 40, 40, 0.9)]] * n_samples), const_embed(vec))
    assert len(t) == 1
    return t[0]


def test_assign_persons_orders_by_time_and_drops_short_or_unknown():
    long_a = _track(10, [1, 0])  # 2초
    short_a = _track(3, [1, 0])  # 같은 사람, 합쳐서 2.6초
    b = _track(8, [0, 1])  # 1.6초
    c = _track(4, [-1, 0])  # 0.8초 → 목록 밖
    tiny = scan(frames(10), by_frame([[Det(10, 10, 20, 20, 0.9)]] * 10), const_embed([1, 0]))[0]  # 임베딩 없음
    persons, track_person = assign_persons([b, long_a, c, short_a, tiny])
    assert [p for p, _ in persons] == ["p1", "p2"]
    assert track_person == ["p2", "p1", None, "p1", None]
    assert persons[0][1].size == (256, 256)


def _edge_track(n_samples, vec):
    """위 가장자리에 걸린 얼굴만 있는 트랙(약한 임베딩만 있다)."""
    t = scan(frames(n_samples), by_frame([[Det(100, 0, 40, 40, 0.95)]] * n_samples), const_embed(vec))
    assert len(t) == 1 and t[0].embedding() is None
    return t[0]


def test_weak_track_joins_close_person_or_stays_unknown():
    a = _track(10, [1, 0])  # 2초
    close = _edge_track(20, [0.8, 0.6])  # 코사인 0.8 ≥ ATTACH_SAME → p1, 나온 시간도 더한다
    below = ATTACH_SAME - 0.05
    far = _edge_track(30, [below, np.sqrt(1 - below ** 2)])  # 기준보다 조금 멀면 붙이지 않는다(흐린다)
    other = _edge_track(40, [0, 1])  # 가장자리 얼굴만으로는 새 인물이 되지 않는다(8초여도)
    assert ATTACH_SAME < 0.8
    persons, track_person = assign_persons([a, close, far, other])
    assert [p for p, _ in persons] == ["p1"]
    assert track_person == ["p1", "p1", None, None]


def test_weak_track_joins_most_similar_person():
    a, b = _track(10, [1, 0]), _track(8, [0, 1], x=0.5)
    weak = _edge_track(3, [0.1, 0.995])
    persons, track_person = assign_persons([a, b, weak])
    assert track_person == ["p2", "p1", "p1"]  # b(1.6초)가 붙은 트랙(0.6초)까지 2.2초라 먼저다


def _eyes_cut_track(n_samples, vec, cut=None):
    """눈 두 점이 화면 위로 나간 잘린 얼굴(셀카에서 이마·눈이 화면 밖). cut개 표본만 눈이 나갔다(기본 전부)."""
    out = (110, -5, 130, -5, 120, 15, 112, 30, 128, 30)
    inside = (110, 10, 130, 10, 120, 20, 112, 30, 128, 30)
    cut = n_samples if cut is None else cut
    dets = [[Det(100, 0, 40, 40, 0.95, points=out if k < cut else inside)] for k in range(n_samples)]
    [t] = scan(frames(n_samples), by_frame(dets), const_embed(vec))
    return t


def test_track_counts_samples_with_eyes_above_frame():
    assert _eyes_cut_track(4, [1, 0], cut=3).eyes_cut == 3
    assert _edge_track(2, [1, 0]).eyes_cut == 0  # 점이 없는 검출은 세지 않는다


def test_near_person_for_unknown_weak_tracks():
    a, b = _track(20, [1, 0, 0]), _track(10, [0, 1, 0], x=0.5)  # p1(4초), p2(2초)
    hi, lo = NEAR_KEEP + 0.05, NEAR_KEEP - 0.05
    assert hi < ATTACH_SAME  # 아래 트랙들은 인물에 붙지는 않는다
    near_a = _edge_track(3, [hi, 0, np.sqrt(1 - hi ** 2)])  # p1과 기준 이상
    below = _edge_track(3, [lo, 0, np.sqrt(1 - lo ** 2)])  # 가장 가까운 p1도 기준 미만
    near_b = _edge_track(3, [0.1, hi, np.sqrt(1 - hi ** 2 - 0.01)])  # 가장 가까운 인물(p2)을 고른다
    eyes = _eyes_cut_track(4, [-1, 0, 0], cut=2)  # 눈이 나간 표본이 절반 이상이면 가장 오래 나온 인물(p1)로 본다
    eyes_few = _eyes_cut_track(4, [-1, 0, 0], cut=1)
    tracks = [a, b, near_a, below, near_b, eyes, eyes_few]
    persons, track_person = assign_persons(tracks)
    assert track_person == ["p1", "p2", None, None, None, None, None]
    near = near_persons(tracks, track_person)
    assert near[:2] == [None, None]  # 인물에 든 트랙은 없다
    assert near[2] == ("p1", pytest.approx(hi, abs=1e-5))
    assert near[3] is None
    assert near[4] == ("p2", pytest.approx(hi, abs=1e-5))
    assert near[5] == ("p1", pytest.approx(-1.0, abs=1e-5))
    assert near[6] is None


def test_near_person_none_without_persons_or_for_clear_unlisted_tracks():
    short = _track(3, [1, 0])  # 또렷하지만 0.6초라 인물 목록 밖
    weak = _edge_track(3, [0, 1])
    persons, track_person = assign_persons([short, weak])
    assert persons == []
    assert near_persons([short, weak], track_person) == [None, None]


def test_assign_persons_keeps_at_most_20():
    tracks = []
    for i in range(25):  # 서로 다른 25명(직교 임베딩), 뒤로 갈수록 오래 나온다
        tracks.append(_track(5 + i, np.eye(25)[i]))
    persons, track_person = assign_persons(tracks)
    assert len(persons) == 20
    assert track_person[24] == "p1" and track_person[:5] == [None] * 5


def test_faces_doc_format():
    tr = _track(2, [1, 0])
    doc = faces_doc([tr, tr], ["p1", None], [None, ("p1", 0.41234)])
    boxes = [[0.0, 0.1, 0.1, 0.2, 0.4], [0.2, 0.1, 0.1, 0.2, 0.4]]
    assert doc == {"version": 1, "sample_fps": 5, "tracks": [
        {"track_id": "t1", "person_id": "p1", "boxes": boxes},
        {"track_id": "t2", "person_id": None, "near_person_id": "p1", "near_similarity": 0.4123, "boxes": boxes}]}
    assert faces_doc([tr], ["p1"])["tracks"][0] == {"track_id": "t1", "person_id": "p1", "boxes": boxes}


# --- 인물마다 트랙 목록(계약 4장 tracks) ---

def ftrack(tid, person, n=1, near=None):
    t = {"track_id": tid, "person_id": person, "boxes": [[k / 5, 0.1, 0.1, 0.1, 0.1] for k in range(n)]}
    if near:
        t["near_person_id"] = near
    return t


def test_person_tracks_lists_all_person_tracks_without_null_ones():
    doc = {"tracks": [ftrack("t1", "p1", 5), ftrack("t2", None, 9, near="p1"), ftrack("t3", "p1", 3),
                      ftrack("t4", None, 9), ftrack("t5", "p2", 2), ftrack("t6", "p1", 8)]}
    # t3은 약한 임베딩으로 붙은 트랙(또렷한 얼굴 없음)
    assert person_tracks(doc, {"t1": 80, "t6": 120, "t5": 50}) == {
        "p1": [{"track_id": "t6", "thumbnail_name": "tracks/t6.jpg"},  # 썸네일 얼굴이 큰 트랙부터
               {"track_id": "t1", "thumbnail_name": "tracks/t1.jpg"},
               {"track_id": "t3", "thumbnail_name": None}],  # 또렷한 얼굴 없음: 키는 남는다
        "p2": [{"track_id": "t5", "thumbnail_name": "tracks/t5.jpg"}],
    }


def test_person_tracks_null_tracks_follow_by_length():
    doc = {"tracks": [ftrack("t1", "p1", 2), ftrack("t2", "p1", 3), ftrack("t3", "p1", 7)]}
    assert [t["track_id"] for t in person_tracks(doc, {"t1": 50})["p1"]] == ["t1", "t3", "t2"]


def test_person_tracks_thumbnail_cap_keeps_one_per_person_then_longest():
    # p1은 긴 트랙 60개, p2·p3는 짧은 트랙 하나씩(가장 큰 얼굴)
    tracks = [ftrack(f"a{k}", "p1", 10 + k) for k in range(60)]
    tracks += [ftrack("b0", "p2", 1), ftrack("b1", "p2", 2), ftrack("c0", "p3", 1)]
    sides = {t["track_id"]: 100 for t in tracks} | {"b0": 300, "c0": 50, "a0": 200}
    out = person_tracks({"tracks": tracks}, sides)
    thumbs = {t["track_id"] for ts in out.values() for t in ts if t["thumbnail_name"]}
    assert len(thumbs) == MAX_TRACK_THUMBS
    assert {"a0", "b0", "c0"} <= thumbs  # 인물마다 가장 큰 얼굴 트랙 하나
    assert "b1" not in thumbs  # 짧은 트랙은 남은 자리를 못 받는다
    assert thumbs - {"a0", "b0", "c0"} == {f"a{k}" for k in range(60 - (MAX_TRACK_THUMBS - 3), 60)}  # 긴 것부터
    assert sum(len(ts) for ts in out.values()) == 63  # 썸네일만 null이 되고 트랙은 다 남는다
    assert all(any(t["thumbnail_name"] for t in ts) for ts in out.values())


def test_person_tracks_total_cap_drops_short_null_tracks():
    tracks = [ftrack("big", "p1", 1)] + [ftrack(f"x{k}", "p1", 1 + k % 7) for k in range(MAX_TRACKS + 10)]
    out = person_tracks({"tracks": tracks}, {"big": 100})
    ids = [t["track_id"] for t in out["p1"]]
    assert len(ids) == MAX_TRACKS and ids[0] == "big" and len(set(ids)) == MAX_TRACKS
    dropped = {f"x{k}" for k in range(MAX_TRACKS + 10)} - set(ids)
    assert len(dropped) == 11 and all(int(i[1:]) % 7 == 0 for i in dropped)  # 가장 짧은 트랙부터 뺀다


def test_person_tracks_empty_without_persons():
    assert person_tracks({"tracks": [ftrack("t1", None, 3)]}, {"t1": 90}) == {}


# --- 흐릴 상자 시간선 ---

DOC = {"version": 1, "sample_fps": 5, "tracks": [
    {"track_id": "t1", "person_id": "p1", "boxes": [[1.0, 0.4, 0.4, 0.2, 0.2]]},
    {"track_id": "t2", "person_id": "p2", "boxes": [[1.0, 0.0, 0.0, 0.2, 0.2], [2.0, 0.2, 0.0, 0.2, 0.2]]},
    {"track_id": "t3", "person_id": None, "boxes": [[5.0, 0.5, 0.5, 0.1, 0.1]]},
]}


def test_blur_tracks_keep_unknown_track_near_a_protagonist_sharp():
    doc = {"tracks": [{"track_id": "t1", "person_id": None, "near_person_id": "p1", "boxes": [[1.0, 0, 0, 0.1, 0.1]]},
                      {"track_id": "t2", "person_id": None, "near_person_id": "p2", "boxes": [[1.0, 0, 0, 0.1, 0.1]]}]}
    assert len(blur_tracks(doc, ["p1"])) == 1  # p1 가까운 잘린 얼굴은 안 흐리고 p2 가까운 것은 흐린다
    assert len(blur_tracks(doc, ["p1", "p2"])) == 0
    assert len(blur_tracks(doc, [])) == 2


def test_is_protagonist_by_person_track_or_near():
    assert is_protagonist({"track_id": "t1", "person_id": "p1"}, {"p1"}, set())
    assert is_protagonist({"track_id": "t1", "person_id": "p1"}, set(), {"t1"})
    assert is_protagonist({"track_id": "t2", "person_id": None, "near_person_id": "p1"}, {"p1"}, set())
    assert not is_protagonist({"track_id": "t2", "person_id": None, "near_person_id": "p1"}, set(), {"t1"})
    assert not is_protagonist({"track_id": "t3", "person_id": None}, {"p1"}, {"t1"})


SPLIT = {"tracks": [  # p1의 트랙 t1·t2 중 t2를 떼어 냈다. t3은 p1 가까운 잘린 얼굴, t4는 p2
    {"track_id": "t1", "person_id": "p1", "boxes": [[1.0, 0.1, 0.1, 0.1, 0.1]]},
    {"track_id": "t2", "person_id": "p1", "boxes": [[1.0, 0.3, 0.1, 0.1, 0.1]]},
    {"track_id": "t3", "person_id": None, "near_person_id": "p1", "boxes": [[1.0, 0.5, 0.1, 0.1, 0.1]]},
    {"track_id": "t4", "person_id": "p2", "boxes": [[1.0, 0.7, 0.1, 0.1, 0.1]]},
]}


def blurred_x(doc, person_ids, track_ids=None):
    args = (doc, person_ids) if track_ids is None else (doc, person_ids, track_ids)
    return sorted(round(b[0][1], 2) for b in blur_tracks(*args))


def test_blur_tracks_split_person_keeps_only_chosen_tracks():
    # 남은 쪽(t1)만 주인공: 떼어 낸 t2는 person_id가 p1이어도 흐린다. 나눈 인물의 잘린 얼굴(t3)도 흐린다
    assert blurred_x(SPLIT, [], ["t1"]) == [0.3, 0.5, 0.7]
    # 떼어 낸 쪽(t2)만 주인공
    assert blurred_x(SPLIT, [], ["t2"]) == [0.1, 0.5, 0.7]
    # 나눈 인물 둘 다와 나누지 않은 p2를 함께 고름
    assert blurred_x(SPLIT, ["p2"], ["t1", "t2"]) == [0.5]


def test_blur_tracks_old_payload_without_track_ids():
    assert blurred_x(SPLIT, ["p1"]) == [0.7]  # 예전대로: p1 트랙과 p1 가까운 잘린 얼굴은 안 흐린다
    assert blurred_x(SPLIT, ["p1"], []) == [0.7]


def test_blur_tracks_skip_protagonists_keep_unknown():
    assert [t[0][1] for t in blur_tracks(DOC, ["p1"])] == [0.0, 0.5]
    assert len(blur_tracks(DOC, ["p1", "p2"])) == 1  # 이름 없는 트랙은 늘 흐린다
    assert len(blur_tracks(DOC, [])) == 3


def test_blur_tracks_always_include_plates():
    plate = [[0.0, 0.3, 0.6, 0.1, 0.05], [0.4, 0.32, 0.6, 0.1, 0.05]]
    doc = {**DOC, "plates": [{"track_id": "plate-1", "boxes": plate}, {"track_id": "plate-2", "boxes": []}]}
    assert len(blur_tracks(doc, ["p1", "p2"])) == len(blur_tracks(DOC, ["p1", "p2"])) + 1
    assert blur_tracks(doc, ["p1", "p2"])[-1] == plate  # 0.4초 간격이라 섞지 않는다(smooth의 NEXT 0.25초)


@pytest.mark.parametrize("ids, track_ids", [([], []), (["p1", "p2"], []), ([], ["t1", "t2", "t3"]),
                                            (["p1", "p2"], ["t3", "plate-1"])])
def test_blur_tracks_include_plates_whatever_protagonists_or_track_ids(ids, track_ids):
    # 번호판은 주인공·트랙 판정(is_protagonist)을 거치지 않는다. 트랙 id 목록에 번호판 id가 와도 흐린다
    plate = [[0.0, 0.3, 0.6, 0.1, 0.05], [0.4, 0.32, 0.6, 0.1, 0.05]]
    doc = {**DOC, "plates": [{"track_id": "plate-1", "boxes": plate}]}
    faces = blur_tracks(DOC, ids, track_ids)
    assert blur_tracks(doc, ids, track_ids) == faces + [plate]


def test_box_at_expands_interpolates_and_holds():
    boxes = DOC["tracks"][1]["boxes"]
    # 사방 10% 확대: w 0.2 → 0.24, x 0.0 → -0.02
    assert box_at(boxes, 1.0) == pytest.approx((-0.02, -0.02, 0.24, 0.24))
    assert box_at(boxes, 1.5) == pytest.approx((0.08, -0.02, 0.24, 0.24))  # 선형 보간
    assert box_at(boxes, 0.71) == pytest.approx((-0.02, -0.02, 0.24, 0.24))  # 앞으로 0.3초 유지
    assert box_at(boxes, 2.29) == pytest.approx((0.18, -0.02, 0.24, 0.24))  # 뒤로 0.3초 유지
    assert box_at(boxes, 0.69) is None
    assert box_at(boxes, 2.31) is None


def test_smooth_damps_zigzag_keeps_linear_motion_and_ends():
    zig = [[i * 0.2, 0.5 + (0.01 if i % 2 else -0.01), 0.3, 0.1, 0.1] for i in range(6)]
    out = smooth(zig)
    assert out[0] == zig[0] and out[-1] == zig[-1]  # 끝은 이웃이 한쪽뿐이라 그대로
    assert all(abs(b[1] - 0.5) <= 0.0051 for b in out[1:-1])  # 좌우 흔들림이 절반 이하로
    line = [[i * 0.2, 0.1 + 0.02 * i, 0.3, 0.1 + 0.01 * i, 0.1] for i in range(5)]
    assert sum(smooth(line), []) == pytest.approx(sum(line, []))  # 고르게 움직이면 늦지 않는다(가운데 기준)


def test_smooth_ellipse_always_covers_raw_box_corners():
    jump = [[0.0, 0.1, 0.1, 0.1, 0.1], [0.2, 0.4, 0.1, 0.1, 0.1], [0.4, 0.1, 0.1, 0.1, 0.1]]
    _, x, y, w, h = smooth(jump)[1]
    # 흐림은 상자를 EXPAND만큼 키워 그 귀퉁이를 지나는 타원(반지름 = 반폭·√2)으로 완전히 덮는다
    a, b = w * (1 + 2 * EXPAND) / 2 * 2 ** 0.5, h * (1 + 2 * EXPAND) / 2 * 2 ** 0.5
    cx, cy = x + w / 2, y + h / 2
    for px, py in ((0.4, 0.1), (0.5, 0.1), (0.4, 0.2), (0.5, 0.2)):  # 튀는 표본의 원래 상자 귀퉁이
        assert ((px - cx) / a) ** 2 + ((py - cy) / b) ** 2 <= 1 + 1e-9


def test_smooth_skips_samples_across_gaps():
    boxes = [[0.0, 0.1, 0.1, 0.1, 0.1], [0.2, 0.3, 0.1, 0.1, 0.1], [1.0, 0.5, 0.1, 0.1, 0.1]]
    assert smooth(boxes) == boxes  # 표본이 빠진 곳(0.2→1.0초)을 사이에 둔 이웃은 섞지 않는다


def test_blur_tracks_returns_smoothed_boxes():
    zig = [[i * 0.2, 0.5 + (0.01 if i % 2 else -0.01), 0.3, 0.1, 0.1] for i in range(4)]
    doc = {"tracks": [{"track_id": "t1", "person_id": None, "boxes": zig}]}
    assert blur_tracks(doc, []) == [smooth(zig)]


def test_source_time_maps_output_frame_through_cuts():
    cuts = [{"start": 10, "end": 12}, {"start": 20, "end": 23}]
    assert source_time(cuts, 0, 10) == 10
    assert source_time(cuts, 15, 10) == pytest.approx(11.5)
    assert source_time(cuts, 25, 10) == pytest.approx(20.5)
    assert source_time(cuts, 50, 10) == pytest.approx(23)  # 끝을 넘으면 마지막 컷 끝


def test_cut_frames_follow_trim_frame_boundaries():
    # trim은 start ≤ 시각 < end인 프레임을 남긴다(시각은 밀리초로 반올림한 값). 10fps에서 0.05~0.25초는
    # 0.1·0.2초 두 장이다(길이 0.2초가 아니라 프레임 경계로 센다)
    assert cut_frames({"start": 0.05, "end": 0.25}, 10) == (1, 3)
    assert cut_frames({"start": 1.2, "end": 2.4}, 10) == (12, 24)  # 경계에 딱 맞는 시각(부동소수 오차)
    assert cut_frames({"start": 0.0, "end": 0.0004}, 10) == (0, 0)  # 밀리초 반올림으로 빈 컷
    cuts = [{"start": 0.05, "end": 0.25}, {"start": 1.03, "end": 1.11}]
    # 출력 2번째 프레임(0-기준)은 둘째 컷의 첫 프레임 1.1초(1.03이 아니고, 길이로 세면 1.08이 된다)
    assert source_time(cuts, 2, 10) == pytest.approx(1.1)


def test_timeline_keeps_only_tracks_inside_cuts():
    tl = Timeline(blur_tracks(DOC, ["p1"]), [{"start": 0.5, "end": 2.5}], 10)
    assert tl
    assert len(tl.boxes(5)) == 1  # 출력 5번째 프레임 = 원본 1.0초에 t2만
    assert not Timeline(blur_tracks(DOC, ["p1"]), [{"start": 10, "end": 12}], 10)  # 구간 밖이면 비었다
    assert not Timeline([], [{"start": 0, "end": 1}], 10)


# --- 프레임 흐림 ---

def checker(h=120, w=160, cell=4):
    yy, xx = np.mgrid[0:h, 0:w]
    v = ((yy // cell + xx // cell) % 2 * 255).astype(np.uint8)
    return np.stack([v, v, v], axis=-1)


def test_blur_frame_blurs_whole_box_including_corners():
    frame = checker(200, 240)
    before = frame.copy()
    blur_frame(frame, [(60, 50, 100, 80)])
    for y, x in ((50, 60), (50, 94), (74, 60), (74, 94), (60, 75)):  # 상자 네 귀퉁이와 가운데 6x6
        patch, orig = frame[y:y + 6, x:x + 6].astype(float), before[y:y + 6, x:x + 6].astype(float)
        assert patch.var() < orig.var() * 0.1


def test_blur_frame_round_soft_edge():
    """흐림은 상자를 감싸는 타원이고 가장자리는 서서히 옅어진다(네모로 잘리지 않게)."""
    frame = checker(200, 240)
    before = frame.copy()
    blur_frame(frame, [(60, 50, 100, 80)])
    diff = np.abs(frame.astype(float) - before.astype(float)).mean(axis=-1)
    cx, cy, a, b = 80, 65, 20 * 2 ** 0.5, 15 * 2 ** 0.5  # 상자 네 귀퉁이를 지나는 타원
    yy, xx = np.mgrid[0:200, 0:240]
    d = np.hypot((xx - cx) / a, (yy - cy) / b)
    assert diff[d > 1 + FEATHER].max() == 0  # 바깥 타원 밖(상자 바깥 귀퉁이 쪽 포함)은 그대로
    centre = diff[d < 0.5].mean()
    band = diff[(d > 1 + FEATHER * 0.4) & (d < 1 + FEATHER * 0.6)].mean()
    assert 0.2 * centre < band < 0.8 * centre  # 가장자리 띠는 절반쯤만 섞인다


def test_blur_frame_clamps_boxes_outside_frame():
    frame = checker()
    blur_frame(frame, [(-20, -20, 30, 30), (500, 500, 600, 600)])
    assert frame.shape == (120, 160, 3)


# --- 모델 불러오기 ---

def test_load_models_none_without_model_files(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODEL_DIR", tmp_path)
    assert load_models() is None


def test_load_models_none_without_cv2(tmp_path, monkeypatch):
    for name in (models.YUNET, models.SFACE):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(models, "MODEL_DIR", tmp_path)
    monkeypatch.setitem(sys.modules, "cv2", None)  # import cv2가 ImportError
    assert load_models() is None


@pytest.mark.skipif(load_models() is None, reason="cv2나 모델 파일이 없다(설치 승인 뒤 돈다)")
def test_real_models_find_no_face_in_black_frame():
    detect, embed = load_models()
    assert detect(np.zeros((360, 640, 3), np.uint8)) == []


# --- GPU 검출(OrtYuNet)과 고르기 ---

HAS_DYN = (models.MODEL_DIR / models.YUNET_DYN).is_file() and load_models() is not None


def _cartoon_faces() -> np.ndarray:
    """얼굴 비슷한 그림 두 개(BGR 500×300, 32의 배수가 아니라 채우기를 거친다)."""
    import cv2

    img = np.full((300, 500, 3), 90, np.uint8)
    for cx, cy, r in ((150, 150, 70), (360, 130, 45)):
        cv2.ellipse(img, (cx, cy), (r, int(r * 1.3)), 0, 0, 360, (150, 180, 220), -1)
        for dx in (-r // 3, r // 3):
            cv2.circle(img, (cx + dx, cy - r // 4), r // 8, (40, 40, 40), -1)
        cv2.ellipse(img, (cx, cy + r // 2), (r // 3, r // 8), 0, 0, 180, (60, 60, 150), -1)
    return img


@pytest.mark.skipif(not HAS_DYN, reason="가변 입력 사본이 없다(scripts/fetch_models.sh)")
def test_ort_yunet_matches_cv2_rows():
    """전후처리(채우기·stride 디코딩·NMS)가 cv2 FaceDetectorYN과 같다. CPU로 돌려 GPU 수치 차이를 뺀다."""
    pytest.importorskip("onnxruntime")
    import cv2

    img, score = _cartoon_faces(), 0.1  # 그림이라 점수가 낮다(0.49, 0.25): 문턱을 낮춰 후보를 남긴다
    ref = cv2.FaceDetectorYN.create(str(models.MODEL_DIR / models.YUNET), "", (500, 300), score)
    want = ref.detect(img)[1]
    got = models.OrtYuNet(models.MODEL_DIR / models.YUNET_DYN, ["CPUExecutionProvider"], score)(img[:, :, ::-1])
    assert want is not None and len(want) == len(got) == 2
    order = lambda rows: rows[np.argsort(rows[:, 0])]  # noqa: E731
    np.testing.assert_allclose(order(got), order(want), atol=1e-3)


@pytest.mark.skipif(not HAS_DYN, reason="가변 입력 사본이 없다(scripts/fetch_models.sh)")
def test_ort_yunet_finds_nothing_in_black_frame():
    pytest.importorskip("onnxruntime")
    rows = models.OrtYuNet(models.MODEL_DIR / models.YUNET_DYN, ["CPUExecutionProvider"])(np.zeros((360, 640, 3), np.uint8))
    assert rows.shape == (0, 15)


def test_gpu_find_none_without_copy(tmp_path):
    assert models._gpu_find(tmp_path / models.YUNET_DYN) is None


def test_gpu_find_none_without_cuda_provider(tmp_path, monkeypatch):
    ort = pytest.importorskip("onnxruntime")
    (tmp_path / models.YUNET_DYN).write_bytes(b"x")
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    assert models._gpu_find(tmp_path / models.YUNET_DYN) is None


def test_gpu_find_none_when_session_falls_back_to_cpu(tmp_path, monkeypatch):
    """CUDA 라이브러리를 못 찾으면 onnxruntime은 조용히 CPU로 내려간다. 그때는 cv2(더 빠르다)를 쓴다."""
    ort = pytest.importorskip("onnxruntime")
    (tmp_path / models.YUNET_DYN).write_bytes(b"x")
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])

    class Fallen:
        def __init__(self, model, providers):
            self.session = type("S", (), {"get_providers": lambda self: ["CPUExecutionProvider"]})()

    monkeypatch.setattr(models, "OrtYuNet", Fallen)
    assert models._gpu_find(tmp_path / models.YUNET_DYN) is None


def test_gpu_find_none_with_old_float_input_copy(tmp_path, monkeypatch):
    """uint8 입력 이전 사본(입력 이름 input)이면 사본을 다시 만들기 전까지 cv2를 쓴다."""
    ort = pytest.importorskip("onnxruntime")
    (tmp_path / models.YUNET_DYN).write_bytes(b"x")
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])
    arg = type("A", (), {"name": "input"})()

    class Old:
        def __init__(self, model, providers):
            self.session = type("S", (), {"get_providers": lambda self: ["CUDAExecutionProvider"],
                                          "get_inputs": lambda self: [arg]})()

    monkeypatch.setattr(models, "OrtYuNet", Old)
    assert models._gpu_find(tmp_path / models.YUNET_DYN) is None


@pytest.mark.skipif(load_models() is None, reason="cv2나 모델 파일이 없다(설치 승인 뒤 돈다)")
def test_load_models_uses_cv2_without_gpu(monkeypatch, caplog):
    monkeypatch.setattr(models, "_gpu_find", lambda model: None)
    with caplog.at_level("INFO", logger="faces.models"):
        detect, _ = load_models()
    assert "얼굴 검출: cv2" in caplog.text
    assert detect(np.zeros((360, 640, 3), np.uint8)) == []


@pytest.mark.skipif(not HAS_DYN, reason="가변 입력 사본이 없다(scripts/fetch_models.sh)")
def test_ort_yunet_resets_padding_when_frame_size_changes():
    """채운 크기(512×320)가 같아도 프레임 크기가 바뀌면 이전 프레임 화소가 채운 칸에 남지 않는다."""
    pytest.importorskip("onnxruntime")
    rgb = _cartoon_faces()[:, :, ::-1]
    small = rgb[:290, :490]
    reused = models.OrtYuNet(models.MODEL_DIR / models.YUNET_DYN, ["CPUExecutionProvider"], 0.1)
    reused(rgb)
    fresh = models.OrtYuNet(models.MODEL_DIR / models.YUNET_DYN, ["CPUExecutionProvider"], 0.1)
    np.testing.assert_array_equal(reused(small), fresh(small))
