"""자막 조각 나누기와 안내 화면 문구."""

import pytest

from plan.end_card import end_card_text
from plan.subtitles import chunk_sentence
from stt.whisper import Word

WORDS = [Word(1.0, 1.4, "그래서"), Word(1.5, 1.9, "제가"), Word(2.0, 2.6, "회사에"),
         Word(2.7, 3.2, "사표를"), Word(3.3, 3.8, "던지고"), Word(3.9, 4.5, "나왔습니다")]
TEXT = " ".join(w.text for w in WORDS)


def assert_fits(cues, max_chars=16, max_lines=2):
    for c in cues:
        lines = c.text.split("\n")
        assert len(lines) <= max_lines
        assert all(0 < len(line) <= max_chars for line in lines)
        assert len(c.text.replace("\n", "")) <= max_chars * max_lines  # 줄바꿈은 글자로 세지 않는다
        assert c.start < c.end


def test_chunk_uses_word_times():
    cues = chunk_sentence(TEXT, 1.0, 4.5, WORDS)
    assert [(c.start, c.end) for c in cues] == [(1.0, 4.5)]
    assert_fits(cues)

    small = chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_chars=6)
    assert [(c.start, c.end, c.text) for c in small] == [
        (1.0, 2.6, "그래서 제가\n회사에"), (2.7, 3.8, "사표를\n던지고"), (3.9, 4.5, "나왔습니다")]
    assert_fits(small, max_chars=6)


def test_chunk_edited_sentence_splits_by_chars():
    text = "가나다라마 바사아자 차카타파하 가나다"
    assert len(text) == 20
    cues = chunk_sentence(text, 10.0, 14.0, None, max_chars=5, max_lines=1)
    assert len(cues) == 4
    assert cues[0].start == 10.0 and cues[-1].end == 14.0
    assert sum(c.end - c.start for c in cues) == pytest.approx(4.0)
    assert all(a.end == b.start for a, b in zip(cues, cues[1:]))
    # 글자 수 비율: "가나다라마"(5자)가 띄어쓰기를 뺀 17자 중 5자
    assert cues[0].end == pytest.approx(10.0 + 4.0 * 5 / 17)
    assert_fits(cues, max_chars=5, max_lines=1)


@pytest.mark.parametrize("text", ["", "   ", "\n"])
def test_chunk_empty_text_returns_nothing(text):
    assert chunk_sentence(text, 0.0, 2.0, None) == []
    assert chunk_sentence(text, 0.0, 2.0, WORDS) == []


@pytest.mark.parametrize("text", ["가나다라마 " * 20, "가" * 120, "가나다 라마바사아자차카타파하가나다라마바사아자 " * 5])
def test_chunk_very_long_sentence_never_over_two_lines(text):
    assert len(text.strip()) >= 100
    cues = chunk_sentence(text, 0.0, 25.0, None)
    assert_fits(cues)
    assert "".join(c.text for c in cues).replace("\n", "").replace(" ", "") == text.replace(" ", "")
    assert cues[0].start == 0.0 and cues[-1].end == pytest.approx(25.0)


def test_chunk_long_word_splits_its_time():
    words = [Word(0.0, 3.0, "가" * 40), Word(3.0, 4.0, "끝")]
    cues = chunk_sentence("가" * 40 + " 끝", 0.0, 4.0, words)
    assert_fits(cues)
    assert cues[0].start == 0.0 and cues[-1].end == 4.0
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:]))


def test_chunk_marks_emphasis_words_inside_cue():
    cues = chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_chars=6, emphasis=["사표를", "없는말"])
    assert [c.emphasis_words for c in cues] == [[], ["사표를"], []]


def test_end_card_text_variants():
    assert end_card_text("요리왕", None) == "요리왕에서 전체 영상 보기"
    assert end_card_text("요리왕", "https://youtu.be/x") == "요리왕에서 전체 영상 보기"
    assert end_card_text(None, "https://www.youtube.com/watch?v=abc") == "youtube.com/watch?v=abc"
    assert end_card_text(None, "http://example.com/a") == "example.com/a"
    assert end_card_text(None, None) == "전체 영상이 궁금하다면"
    assert end_card_text("", "") == "전체 영상이 궁금하다면"
    assert len(end_card_text(None, "https://example.com/" + "a" * 180)) <= 100


def one_line(start, end, words):
    return chunk_sentence(" ".join(w.text for w in words), start, end, words, max_chars=4, max_lines=1)


def test_chunk_zero_length_word_keeps_its_text():
    middle = one_line(0.5, 3.0, [Word(1.0, 1.0, "그래서요"), Word(1.5, 2.0, "네")])
    assert [(c.start, c.end, c.text) for c in middle] == [(1.0, 1.5, "그래서요"), (1.5, 2.0, "네")]
    last = one_line(0.5, 3.0, [Word(1.0, 1.5, "그래서요"), Word(2.0, 2.0, "네")])
    assert [(c.start, c.end, c.text) for c in last] == [(1.0, 1.5, "그래서요"), (2.0, 3.0, "네")]


def test_chunk_clamps_word_times_to_sentence():
    cues = one_line(1.0, 3.0, [Word(0.5, 1.5, "그래서요"), Word(2.0, 3.8, "네")])
    assert [(c.start, c.end) for c in cues] == [(1.0, 1.5), (2.0, 3.0)]


def test_chunk_emphasis_phrase_across_cues_highlights_each_word():
    cues = chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_chars=6, emphasis=["회사에 사표를"])
    assert [c.emphasis_words for c in cues] == [["회사에"], ["사표를"], []]


def test_chunk_emphasis_matches_word_start_only():
    cues = chunk_sentence(TEXT, 1.0, 4.5, WORDS, emphasis=["사표", "표를"])
    assert cues[0].emphasis_words == ["사표"]


CODEX_CASES = [
    ("가 나", 0, 10, [Word(0, 0, "가"), Word(0, 0, "나")], 1),  # 길이 0 단어 여러 개
    ("가 나", 0, 12, [Word(10, 12, "가"), Word(2, 4, "나")], 1),  # 순서가 뒤바뀐 시각
    ("안녕 세상", 0, 4, [Word(0, 1, "안녕")], 16),  # 단어에 글자가 빠짐
    ("안녕 세상", 0, 4, [Word(0, 1, "안녕"), Word(1, 2, "세상")], 3),
    ("가 나", 5, 6, [Word(0, 9, "가"), Word(0, 9, "나")], 1),  # 문장 밖 시각
]


def assert_word_times(cues):
    for c in cues:
        assert len(c.word_times) == len(c.text.split())
        assert all(c.start <= a <= b <= c.end for a, b in c.word_times)
        assert all(x[0] <= y[0] for x, y in zip(c.word_times, c.word_times[1:]))


def test_chunk_word_times_follow_words():
    small = chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_chars=6)
    assert [c.word_times for c in small] == [[(1.0, 1.4), (1.5, 1.9), (2.0, 2.6)], [(2.7, 3.2), (3.3, 3.8)],
                                             [(3.9, 4.5)]]
    assert_word_times(small)


def test_chunk_edited_sentence_word_times_by_chars():
    (cue,) = chunk_sentence("가나 다라마바", 0.0, 6.0, None)
    assert cue.word_times == [(0.0, 2.0), (2.0, 6.0)]  # 글자 수 2:4


@pytest.mark.parametrize("text,start,end,words,max_chars", CODEX_CASES)
def test_chunk_cues_cover_text_in_order_without_overlap(text, start, end, words, max_chars):
    cues = chunk_sentence(text, start, end, words, max_chars=max_chars, max_lines=1)
    assert_word_times(cues)
    assert "".join("".join(c.text.split()) for c in cues) == "".join(text.split())
    assert all(c.start < c.end for c in cues)
    assert all(start <= c.start and c.end <= end for c in cues)
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:]))


def test_chunk_missing_word_text_falls_back_to_chars():
    cues = chunk_sentence("안녕 세상", 0, 4, [Word(0, 1, "안녕")])
    assert [(c.start, c.end, c.text) for c in cues] == [(0, 4, "안녕 세상")]
    two = chunk_sentence("안녕 세상", 0, 4, [Word(0, 1, "안녕")], max_chars=2, max_lines=1)
    assert [(c.start, c.end, c.text) for c in two] == [(0, 2, "안녕"), (2, 4, "세상")]


LONE_TEXT = "가나다라마바사 아자차카타파하 가나다라마바사 아자차카타파하 합니다."


@pytest.mark.parametrize("words", [
    None,  # 고친 문장: 글자 비율
    [Word(float(i), i + 0.9, w) for i, w in enumerate(LONE_TEXT.split())],  # 단어 시각
])
def test_chunk_last_cue_is_not_a_lone_short_word(words):
    cues = chunk_sentence(LONE_TEXT, 0, 5, words)
    assert len(cues) == 2
    assert cues[-1].text == "아자차카타파하 합니다."
    assert cues[0].text == "가나다라마바사 아자차카타파하\n가나다라마바사"
    assert_fits(cues)
    assert "".join("".join(c.text.split()) for c in cues) == "".join(LONE_TEXT.split())
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:]))


def test_chunk_short_last_cue_stays_when_previous_has_one_word():
    cues = chunk_sentence("가나다라마바사 합니다.", 0, 2, None, max_chars=8, max_lines=1)
    assert [c.text for c in cues] == ["가나다라마바사", "합니다."]


def test_fits_limits_lines_beyond_char_count():
    # 화면 폭 판정(fits)을 주면 글자 수 한도 안이어도 fits가 거짓인 줄은 만들지 않는다
    narrow = lambda s: len(s.replace(" ", "")) <= 5  # noqa: E731  가짜 폭: 띄어쓰기 뺀 5글자
    cues = chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_lines=1, fits=narrow)
    assert [c.text for c in cues] == ["그래서 제가", "회사에", "사표를", "던지고", "나왔습니다"]
    assert all(narrow(c.text) for c in cues)
    # 한 줄에 안 들어가는 낱말은 들어가는 만큼씩 자른다
    (a, b) = chunk_sentence("가나다라마바사", 0.0, 7.0, None, max_lines=1, fits=narrow)
    assert (a.text, b.text) == ("가나다라마", "바사")
    # fits 없이는 예전처럼 글자 수만 본다
    assert [c.text for c in chunk_sentence(TEXT, 1.0, 4.5, WORDS, max_lines=1)] == [
        "그래서 제가 회사에 사표를", "던지고 나왔습니다"]
