# studio

허브: [루트 CLAUDE.md](../CLAUDE.md)

커머스 숏폼 제작 자동화(트렌드 수집 → 분류·기획 → 변형 생산). 계획과 지표 이름·기준값의 원본은 `docs/plans/commerce-ax-roadmap.md`.

## 명령(저장소 루트에서)
- 트렌드 수집: `worker/.venv/bin/python -m studio.trends [--youtube] [--naver] [--dry-run] [--category 코드=이름 ...]`(둘 다 빼면 둘 다). 결과 `studio/data/youtube_trends.jsonl`·`naver_shopping.jsonl`, YouTube 호출 기록 `studio/data/quota.jsonl`(모두 git 무시)
- 수집 판정: `worker/.venv/bin/python -m harness.checks.trend_check [--data studio/data] [--json OUT]`(`trend_items`, `quota_units_per_day`, `shopping_series`)
- 권리 판정: `worker/.venv/bin/python -m harness.checks.rights_check [자산 파일·폴더 ...] [--json OUT]`(`rights_manifest`). 변형 편·배치 폴더를 주면 편별 `meta.json`의 `rights` 칸(sha256, 생성 모델 `model`, 프롬프트 참조 `prompt_ref`, 사람·실존 브랜드 칸)을 본다
- i2v 측정(1E): `devlog/imagegen/.venv/bin/python -m studio.gen.i2v <사진> --preset 480p|720p --seconds N [--out DIR]`. GPU 잠금(`/tmp/cutpick-gpu.lock`, 30분 한도)을 잡고 돈다. 결과 mp4·측정값 JSON은 `studio/data/i2v/`(git 무시). 운영 타이머 시각(12:00·19:00·23:55)을 피해 돌린다
- 영화 홍보 쇼츠: `worker/.venv/bin/python -m studio.movie <작품 폴더> [--out DIR]`(설계 `docs/design/movie-promo.md`). 폴더는 `poster.*`, `stills/` 3~7장, `movie.json`. 결과 기본 `studio/data/movie-out/<작품>/`(git 무시). 판정 `worker/.venv/bin/python -m harness.checks.movie_check <결과 폴더>`
- 샷 분해(2A): `worker/.venv/bin/python -m studio.shots <레퍼런스 영상> --ref-id <rights.json id> [--out DIR] [--no-labels]`. 권리 기록(`reference_video`, sha256 일치)이 없으면 멈춘다. 결과 기본 `studio/data/shots/<id>.json`(git 무시). 레퍼런스 발췌본은 `studio/data/refs/`
- 교체 행렬(2A): `worker/.venv/bin/python -m studio.matrix <후보.json> --n N [--seed 0] [--out 행렬.json]`
- 변형 밤 배치(2B): `worker/.venv/bin/python -m studio.variants prepare`(가상 상품 기준 사진 FLUX + BiRefNet 자르기, `studio/data/variants/products/`) → 기준 사진을 `rights.json`에 적은 뒤 `... studio.variants run --n 30 [--plan <기획 id>|next] [--start-at 01:00] [--until 07:00]`. `--plan`이면 기획(`studio/library/plans/<id>.json`)의 angle·훅 대사를 구성표 입력에 넣고 편 `meta.json`에 `plan_id`·`tags`를 적는다(3A). `--plan next`는 편마다 상품과 카테고리(`library/variants.json` 상품 `category` = 기획 `concept.product.category`, 네이버쇼핑 1분류 이름)가 같은 기획(그 가운데 기획 상품 이름에 상품 `plan_word`가 든 것이 있으면 그것만) 가운데 지금까지 배치(`batch.json` 편별 `plan_id`)에 가장 적게 쓰인 것(같으면 id 순 첫째)을 고른다. 맞는 기획이 없는 상품은 뽑지 않고 로그와 `batch.json`의 `skipped_products`에 남긴다. 기획 파일이 없거나 맞는 상품이 하나도 없으면 시작하지 않는다. 음성 모델이 없으면 시작하지 않는다(음성 없으면 20초를 넘는다). 한가한 시간(01:00~07:00)에만, `systemd-run --user --scope -p MemoryMax=17G -p MemorySwapMax=0` 안에서 돌린다. 결과 `studio/data/variants/<시각>/<행 id>/`(영상·meta·캡션·2C 목록 `variant.json`)와 `batch.json`(편별 시간·잠금 대기·`variant_throughput`). 게시하지 않는다
- 변형 운영 단위(3A): `studio/deploy/cutpick-studio-variants.service`·`.timer`(매일 01:00 Asia/Seoul). `run --n 2 --plan next --until 07:00` 뒤 `devlog.variantqueue --no-scope`. `run`은 이미 devlog 대기열(`devlog/out/queue/`, `failed` 제외)이나 게시 기록(`posts.json`, `beforeafter/*/published.json`)에 있거나 게시 전 검사 기록(`gate.jsonl`)에 실패로 남은 `var-<행 id>` 조합을 뽑지 않고(`--devlog-out`, 파일만 읽는다), 남은 조합이 없으면 "새 조합 없음"으로 0을 낸다. 메모리 한도는 단위의 `MemoryMax=17G`·`MemorySwapMax=0`(system 서비스라 `systemd-run --user`를 쓰지 않는다). 설치·첫 묶음 확인은 `docs/design/commerce-3a-posting.md` 8장 4항
- 표시 판정(2B): `worker/.venv/bin/python -m harness.checks.disclosure_check <배치 폴더|편 폴더 ...>`(`disclosure_present`)
- 판정: `worker/.venv/bin/python -m harness.checks.shot_check studio/library/shots <샷 폴더> <행렬.json>`(`shot_split_f1`, `matrix_unique`, `matrix_even`, `rights_manifest`)
- 테스트: `worker/.venv/bin/python -m pytest -q studio/tests`(`scripts/check.sh`가 돌린다)

## 파일
- `trends.py`: YouTube Data API v3(인기 차트 KR, 최근 30일 짧은 영상 검색, 상세, 채널 구독자)와 NAVER API HUB 쇼핑인사이트 분야별 주 단위 12개월 추세. id로 중복 없이 합친다
- `rights.py`, `rights.json`: 자산별 출처·라이선스·동의 기록 규칙과 표시 문구 상수(AI 표시, 광고·대가 표시). 자산별 판정 `asset_report`(변형 폴더 포함)는 `harness/checks/rights_check.py`와 `movie.py`가 같이 쓴다
- `.env.example`: 키 이름. `studio/.env`로 복사해 채운다
- `gen/i2v.py`: Wan2.2 TI2V-5B 이미지→영상 한 클립 측정(`i2v_seconds_per_clip`, `i2v_peak_vram_gib`). 텍스트 인코더를 먼저 돌려 내린 뒤 영상 모델을 올린다(시스템 메모리 23GB). torch·diffusers는 생성할 때만 불러와 테스트는 `worker/.venv`에서 돈다
- `shots.py`: 컷(silent 표본 10fps 하드 컷 + 검은 화면 페이드 + 색 히스토그램 디졸브), 샷 표, `claude -p` 슬롯·카메라·비트 라벨(`shot-label@v1`), 정답 다수결 `vote`. 화면 내용은 남기지 않는다
- `matrix.py`: 슬롯 후보(캐릭터 ≤ 3, 제품 ≤ 5, 배경 ≤ 6)로 중복 없고 값별 횟수 차이 ≤ 1인 조합 N개
- `variants.py`, `gen/scene.py`, `library/variants.json`: 2B 밤 배치. 행마다 FLUX 배경 3장(`devlog/imagegen/gen.py`)에 잘라 낸 가상 상품(2C BiRefNet)을 바닥 접지 그림자(`scene.ground_shadow`)와 함께 붙이고 흰 배경 기준 사진을 더해 `still_motion` 홍보 렌더(배경음악 없이 릴스 목소리와 효과음, −14 LUFS, 2026-12-17). GPU 잠금은 편마다 잡고 놓는다(FLUX·음성 CUDA·NVENC 렌더가 모두 GPU를 쓴다). 장면 구성표는 `claude -p`(내 로그인) `compose_storyboard`. 표시는 영상 내내 배지와 캡션 첫 줄: 대가 없는 가상 상품(상품 `ad` 기본 거짓)은 `AI 생성 · 가상 상품`, 실제 광고주 영상(`ad` 참)만 `광고`를 더한다(2026-12-16, 사용자. 광고 문구는 공정위 원문 확인 전 임시). 캐릭터 슬롯은 2D 전까지 비운다
- `wording.py`: 우리 계정 릴스 문장 규칙(`COPY_RULES`, 좋은 예·나쁜 예)과 기계 검사(길이, 번역투·과장 문구, 서술어 끝, 쉼표 수), 규칙을 붙여 구성표를 받는 `compose_reel`, 효과음 자리 `cut_times`. devlog도 부른다
- `gen/matte.py`: 제품 배경 제거 BiRefNet(ONNX, CPU, sha256 확인)과 자르기 `cutout`. 모델은 `scripts/fetch_matte.sh`로 `studio/data/models/`에 받는다(`scripts/deploy.sh`가 없을 때만 `timeout 1200`으로 부른다). 2B 장면과 2C 검사·보정(`harness/checks/variant_check.py`, `harness/tools/variant_calib.py`)이 같이 쓴다
- `library/shots/<id>.gold.json`: 레퍼런스 정답 컷(페르소나 3명 다수결, 기록 `docs/review-verification/commerce-ax.md` 2A)
- 분류 체계·태깅(1B), 기획 스키마·생성(1C, `schema.py`·`plan.py`·`library/`)은 따로 들어온다
- `plan.py`: 키워드 분야 코드가 `SHOPPING_CATEGORIES`(네이버쇼핑 1분류 이름, 50000000·50000002 밖은 제3자 표로 맞춰 본 값)에 있으면 기획 `product.category`를 코드가 그 이름으로 정한다(변형 상품 `category`와 글자까지 같게). 수집 기본 분야 `trends.NAVER_CATEGORIES`와는 따로 둔다. 프롬프트 `plan@v2`는 상품 사진 한 장과 배경으로 보여 줄 수 있는 기획만 만들게 하고, 그렇게 못 보여 주는 훅·포맷(`NOT_ONE_PHOTO`: 개봉, 여러 상품·하울, 나란히 비교, 전후)은 고르지 않는다(`--any-format`으로 끈다). `--weekly <devlog/out/reports|weekly-*.json>`이면 가장 최근 주간 보고의 `suggest`(3B)를 읽어 hook·format 제안과 맞는 조합을 순환에 한 번 더 넣고 cta 제안은 brief `suggest`로 준다. 없거나 깨지면 프롬프트가 인자 없을 때와 같다(설계 `docs/design/devlog-insights-report.md` 8.7). 변형 `match_plans`(`photo_plan`)는 이런 기획, `plan@v2` 전에 만든 기획, 각도·대사에 상품 `plan_avoid`(기준 사진과 어긋나는 말, 예: 불 켜지 않은 향초에 "불빛")가 든 기획을 붙이지 않는다

## 규칙
- `harness`와 `devlog`를 import하지 않는다(함수 안 늦은 import 포함, `harness/tests/test_import_direction.py`). 검사와 같은 판정이 필요하면 그 코드를 studio로 옮기고 harness가 가져다 쓴다. devlog와 같은 것(배지 그림, 끝 문구)은 studio 안에 두고(`variants.py`), GPU 잠금은 devlog와 함께 worker의 `runner.gpu_lock.gpu_lock_wait`를 쓴다(`gen/i2v.py`가 `gpu_lock`·`GpuBusy`로 다시 내보낸다). FLUX 스크립트 `devlog/imagegen/`은 경로로만 부른다.
- devlog처럼 `worker/.venv`를 쓰고 worker 모듈을 import해 재사용한다(`studio/__init__.py`가 경로를 넣는다). worker 파일은 여기서 고치지 않는다.
- 외부 데이터는 공식 API로만 받는다. 스크래핑, 남의 영상 내려받기는 하지 않는다. 쇼핑인사이트 비율은 관심 추세이고 판매량이 아니다.
- 키는 `studio/.env`(git 무시)에서만 읽고 출력·오류·기록 파일에 넣지 않는다.
- YouTube 할당: 호출마다 `quota.jsonl`에 남기고, 태평양 시각 하루 8,000단위에 닿기 전에 멈춘다. search.list는 공식 문서가 별도 버킷(하루 100회, 회당 1)으로 적지만 예전 기준(100단위)으로 보수적으로 센다.
- 원자료는 git 밖 `studio/data/`. YouTube 행은 개발자 정책(III.E.4)대로 받은 지 30일이 지나면 합칠 때 버린다. 오래 둘 것은 태그·집계만.
- 네이버 분야 코드는 문서로 확인한 것만 `trends.NAVER_CATEGORIES`에 둔다(지금 50000000 패션의류, 50000002 화장품/미용). 다른 코드는 네이버쇼핑 분야 주소의 `cat_id`로 확인한 뒤 더한다.
- 쓰는 자산은 모두 `rights.json`에 먼저 적는다. 사람이 나오면 AI 생성이 아닌 한 서면 동의(위치·범위·기한)가 있어야 한다. 광고·대가 문구(`rights.NEEDS_REVIEW`)는 공정위 지침 원문을 사람이 확인하기 전까지 임시다.
- 테스트는 가짜 HTTP(`httpx.MockTransport`)로 돌고 실제 API를 부르지 않는다.
