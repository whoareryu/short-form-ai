# 검증 기록: 포스터·스틸컷으로 영화 홍보 쇼츠 3편

허브: [루트 CLAUDE.md](../../CLAUDE.md)

2026-12-15, 운영 PC(WSL, 개발 폴더). 설계는 `docs/design/movie-promo.md`(승인됨). 기준값은 바꾸지 않았다.

## 1. 재료
- 가상 영화 "노을이 머무는 곳"(시골 사진관 드라마)을 FLUX.1-schnell(`devlog/imagegen/gen.py`, seed 20261215)로 만들었다. 포스터 1장과 스틸 5장이고 글자 없는 키아트다. 스틸 하나에 "CLOSED" 간판이 있다.
- 사람은 모두 AI가 만든 인물이다. 실존 인물·브랜드는 없다.
- 6장 모두 `studio/rights.json`에 `ai_generated`로 기록했다(`gen-flux-movie-noeul-0`~`5`). 사진은 git 밖 `studio/data/movies/noeul/`에 있다.
- `movie.json`: 제목, 로그라인, 태그라인, 대사 1개, 시청 안내 "1월 9일 극장 개봉", `ad: false`.

## 2. 실행
```
env -i HOME=$HOME PATH=… worker/.venv/bin/python -m studio.movie studio/data/movies/noeul --out <scratch>/run1   # run2도 같게
worker/.venv/bin/python -m harness.checks.movie_check <scratch>/run1/noeul
```
- `claude -p`는 내 로그인(sonnet)으로 불렀고, 편마다 한 번씩 호출했다. 세션 변수가 넘어가지 않게 `env -i`로 돌렸다.
- run2 로그에는 다시 묻기가 0번이었다. run1은 로그를 저장하지 않아 다시 묻기 횟수를 모른다.

## 3. 결과
| 실행 | `movie_variants` (3) | `movie_hooks_distinct` | `movie_facts` (1.0) | `total_seconds` 15~30 (1.0) | `rights_manifest` (1.0) | 길이(초) |
|---|---|---|---|---|---|---|
| run1 | 3 | 참 | 1.0 | 1.0 | 1.0 | 23.0 / 24.5 / 23.0 |
| run2 | 3 | 참 | 1.0 | 1.0 | 1.0 | 24.5 / 24.5 / 24.0 |

6편 모두 지표를 통과했다(완료 기준: 2번 실행, 6편).

훅 문구:
- run1
  - `iconic_scene`: "오늘은 문 닫는 날이에요"
  - `curiosity_gap`: "폐업 직전 사진관, 마지막 손님의 정체"
  - `question`: "이 사진관, 왜 문을 닫을까?"
- run2
  - `iconic_scene`: "“오늘은 문 닫는 날이에요”"
  - `curiosity_gap`: "사진관 마지막 날, 문을 두드린 사람"
  - `question`: "이 사진관, 왜 오늘 문을 닫을까?"

## 4. 눈으로 본 것 (run1, 3초 간격 장면)
- 문구가 인물 얼굴을 가린 장면은 없다.
- 끝 카드는 흐린 포스터 위에 제목과 "1월 9일 극장 개봉"을 띄운다. 포스터는 3편 모두 마지막 장면에 한 번 나온다.
- 결말이나 반전을 드러낸 문구는 없다. 문구는 대부분 입력 문장(로그라인 조각, 태그라인, 대사)을 그대로 쓴다.
- **아쉬운 점:**
  - 6편 모두 같은 스틸("CLOSED" 간판, 사진 6)로 시작한다. 3편의 차이가 훅 문구에서만 난다.
  - run1 `iconic_scene`은 훅 문구와 첫 장면 자막이 같은 문장이다.
  - 둘 다 지금 지표로는 잡지 않는다. 첫 장면 사진을 편마다 다르게 하는 규칙은 사용자 판단 뒤에 더한다.

## 5. 첫 장면 사진을 편마다 다르게 (같은 날, 사용자 요청)
- 바꾼 것: 앞 편들이 첫 장면에 쓴 사진을 다음 편 요청에 알리고, 겹치면 영화 규칙 위반으로 한 번 다시 묻는다. 스틸 최소 장수는 3장으로 올렸다. 검사에 `movie_first_distinct`를 더했다.
- run3(같은 입력, 한 번): 다시 묻기 0번. 6개 지표 모두 통과했다(`movie_first_distinct` 참).
  - `iconic_scene`: 사진 6으로 시작, 24.0초
  - `curiosity_gap`: 사진 5로 시작, 25.0초
  - `question`: 사진 3으로 시작, 24.0초
- 눈으로 본 것: 세 편의 첫 화면이 서로 다르다. `question` 편은 첫 화면 위쪽 훅 띠가 노인 얼굴 윗부분(눈 근처)에 걸린다. 훅 띠는 사진 홍보 렌더에서 자리가 고정돼 있어 `caption_at`처럼 피하지 못한다. 지금 지표로는 잡지 않는다.
- 앞서 만든 run1·run2는 6편 모두 같은 사진으로 시작해, 새 지표로 재면 `movie_first_distinct`가 실패한다.

## 6. 테스트
- `studio/tests/test_movie.py` 12개(첫 장면 겹침 알림·다시 묻기 포함): 입력 검사, 영화 규칙 위반 4종과 포스터 위치, 다시 묻기, 3편 만들기·meta·캡션, 광고·권리 문제에서 아무것도 만들지 않음
- `harness/tests/test_movie_check.py` 3개: 통과, 위반 시 5개 지표 실패, 사진이 바뀌면 `rights_manifest` 실패(실제 FFmpeg 영상)
- `scripts/check.sh`: 결과는 PR에 적는다
