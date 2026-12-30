# 설계: 평가 하네스(planA 11장 합격 기준)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

`docs/plans/planA.md` 11장 합격 기준을 기계가 재는 도구다. 지표와 기준값은 11장 표 그대로이고(`harness/tools/evalkit/metrics.py`의 `THRESHOLDS` 한곳), 에이전트가 새로 만들지 않는다. 정답 라벨은 AI가 1차 초안을 달고 사람이 검수 화면에서 고쳐 저장한 것만 쓴다. 에이전트가 만든 것은 지표 계산 코드, 라벨 파일 형식, 초안·후보 도구, 검수 화면, 결과 표 출력이다. 번호판(결정으로 제외)과 위치 분할은 범위 밖이다.

## 1. 흐름과 사람이 할 일

| 순서 | 누가 | 할 일 |
| --- | --- | --- |
| 1 | 사람 | 평가 영상을 고른다(11장 표: 얼굴 블러 30초 클립 10개, 2~6명 영상 10개, STT 깨끗한·시끄러운 클립 5개씩, 분위기 20개, 숏폼 분할 10개, 성능용 10분 1080p). 클립 이름은 파일 이름에 쓸 수 있는 짧은 id(`c01` 등) |
| 2 | 사람(GPU PC) | 클립마다 `cd worker && .venv/bin/python -m runner.local <영상> --out <산출물>/<클립>`. 성능을 잴 클립은 옆 터미널에서 `nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > <산출물>/<클립>/vram.log`(측정 방법은 `docs/review-verification/worker-gpu-pc.md`와 같다). LLM 비용이 드는 단계라 사람이 돌린다 |
| 3 | 도구 | `worker/.venv/bin/python -m harness.tools.evalkit.candidates <산출물> <라벨>`: 산출물로 라벨 후보(AI 초안)를 만든다. 2단계 없이 영상만 있으면 6장의 `draft`를 쓴다 |
| 4 | 사람 | 검수 화면(6장)에서 라벨을 고치고 고친 절만 "검수 완료"로 저장한다(`"confirmed": true`, `"reviewed": true`) |
| 5 | 사람 | 라벨 폴더를 R2에 올린다(git에 넣지 않는다. 11장 "평가 데이터는 R2"). 도구는 로컬 폴더만 읽고 올리지 않는다 |
| 6 | 도구 | `worker/.venv/bin/python -m harness.tools.evalkit.evaluate <라벨> <산출물>`: 지표 표(마크다운)를 낸다. 끝 코드: 판정한 기준이 하나라도 실패면 1, 판정한 기준이 하나도 없으면(모두 자료 없음, 표 아래 "판정된 기준 없음") 2, 아니면 0. 빈 평가를 통과로 보지 않으려는 것이다 |

명령은 저장소 루트에서 돌린다. 산출물 폴더 `<산출물>/<클립>/`은 `runner.local`의 `--out` 그대로다: `report.json`(숏폼 `style`·`subtitle_count`, 단계별 `stage_seconds`), `artifacts/analysis/faces.json`, `artifacts/analysis/stt.json`, `artifacts/edl/<short_id>.json`. 선택으로 `vram.log`.

## 2. 라벨 파일 형식

**경고: 후보를 고치지 않고 `confirmed`만 `true`로 바꾸면 파이프라인이 자기 답과 비교되어 만점이 나온다. STT `sentences`는 사람이 듣고 직접 고친 문장과 시각이어야 하고, `silences`(무음 구간)와 `faces.frames`의 놓친 얼굴·사람 id는 사람이 영상을 보며 표시해야 한다. 고치지 않은 절은 확정하지 않는다.** 후보 파일 맨 위 `source` 칸에도 같은 경고가 짧게 들어 있다.

`<라벨>/<클립>.json` 하나에 절(faces, stt, mood, split)을 둔다. 클립마다 필요한 절만 확정하면 된다. `confirmed`가 `true`가 아닌 절은 평가에서 빠지고 표 아래 "제외"에 남는다. 확정한 절에 사람이 채울 값이 비었으면 평가가 오류로 멈춘다.

초안 도구(`candidates`, `draft`)는 절마다, 그리고 `faces.frames`의 프레임과 `stt.sentences`의 문장마다 `"reviewed": false`를 붙인다. 평가는 절과 그 안 항목이 모두 `"reviewed": true`인 절만 정답으로 쓰고, 아니면 "검수 안 됨(AI 초안)"으로 빼며 표준 오류에 경고를 낸다(표시가 없으면 검수 안 된 것). AI 초안이 그대로 정답이 되어 평가가 부풀지 않게 하려는 것이다. `reviewed`는 검수 화면 저장이 붙인다. 검수한 `mood`·`split`인데 `report.json`(runner.local 산출물)이 없으면 빼지 않고 그 지표의 실패로 센다(분위기는 불일치, 분할은 그 클립의 컷 하나를 실패로, 표본 칸에 "산출물 없음 <클립>"). 사람 점수(이해 점수)는 산출물 없이도 쓴다. 산출물 폴더 자체가 없는 클립은 전처럼 클립 전체를 "산출물 폴더 없음"으로 뺀다. `draft`는 원본 파일 이름 `video`를, `split.shorts`에 숏폼 구간 참고값(`short_id`, `title`, `start`, `end`)을 더한다.

```json
{
  "width": 1920, "height": 1080, "duration": 30.0,
  "faces": {"confirmed": false, "protagonists": ["A"], "protagonist_person_ids": ["p1"],
            "frames": [{"t": 0.0, "faces": [{"id": "A", "box": [0.1, 0.1, 0.1, 0.2]}]}]},
  "stt": {"confirmed": false, "audio": "clean",
          "sentences": [{"start": 0.0, "end": 2.4, "text": "안녕하세요"}], "silences": [[10.0, 14.5]]},
  "mood": {"confirmed": false, "value": "serious"},
  "split": {"confirmed": false, "scores": {"short-1": 4}}
}
```

| 키 | 사람이 고칠 것 |
| --- | --- |
| `width`·`height`·`duration` | 원본 화소와 길이(초). 40px 판정과 성능 대상("10분 1080p") 판정에 쓴다. 후보는 `report.json`의 원본을 ffprobe로 읽고, 파일이 없으면 `null` |
| `faces.frames` | 1fps(원본 기준 초). 얼굴마다 사람 id와 상자 `[x, y, w, h]`(화면 비율 0~1). 후보는 파이프라인 트랙 상자이고 id는 `person_id`(없으면 `?트랙id`)다. **검출기가 놓친 얼굴은 후보에 없다. 사람이 더하지 않으면 블러 비율이 실제보다 좋게 나온다.** id는 같은 사람이면 영상 안에서 같은 값으로 바꾼다 |
| `faces.protagonists` | 주인공의 사람 id |
| `faces.protagonist_person_ids` | 사용자가 화면에서 주인공으로 고를 파이프라인 인물(`p1` 등). 흐림 상자를 render와 같게 계산하는 데 쓴다 |
| `stt.audio` | `clean` 또는 `noisy` |
| `stt.sentences` | 정답 문장과 시각. 후보는 `analysis/stt.json` 문장 그대로라 글자와 시각을 들으며 고친다 |
| `stt.silences` | 말이 없는 구간. 후보는 받아쓴 문장 사이 1초 이상 빈 곳 |
| `mood.value` | `serious` 또는 `fun`. 후보는 비워 둔다(모델 답을 미리 넣지 않는다) |
| `split.scores` | 숏폼마다 "혼자 봐도 이해된다" 1~5점. 후보는 비워 둔다 |

## 3. 지표 계산

| 항목 | 지표 | 계산 | 기준(11장) |
| --- | --- | --- | --- |
| 얼굴 블러 | 블러 비율 | 라벨 프레임의 비주인공 얼굴 중 상자 짧은 변이 40px 이상인 것 중 블러된 것(모든 클립 합) | ≥ 95% |
| 얼굴 블러 | 주인공 오블러 | 주인공이 보이는 프레임 중 주인공 얼굴이 블러된 프레임 | ≤ 5% |
| 얼굴 블러 | 연속 노출 | 같은 비주인공(40px 이상)이 블러 없이 이어진 라벨 프레임 수의 최댓값. 1.5초 넘게 비면 끊는다 | ≤ 3 |
| 인물 군집 | 순도 | 라벨 얼굴을 트랙에 맞춘 뒤, 인물(`person_id`)마다 가장 많은 사람 id 수의 합 / 맞은 얼굴 수(모든 영상 합). `person_id`가 없는 트랙은 뺀다 | ≥ 90% |
| 인물 군집 | 주인공 한 군집 | 주인공 id마다 맞은 얼굴의 `person_id`가 하나뿐인 영상 / 주인공이 있는 영상 | ≥ 80%(10개 중 8개) |
| 인물 군집 | 인물 수 비율 | 영상마다 `faces.json`의 서로 다른 `person_id` 수 / 라벨의 서로 다른 사람 id 수 | 영상마다 ≤ 1.5 |
| STT | CER | NFC, 공백·문장부호 제거 뒤 글자 편집 거리 합 / 정답 글자 수 합. 깨끗한·시끄러운 클립을 따로 합친다. 받아쓰기는 `analysis/stt.json`(가짜 문장 거르기 뒤) | 깨끗 ≤ 10%, 시끄러움 ≤ 20% |
| STT | 지어낸 문장 | 받아쓴 문장 길이의 절반 넘게 사람이 표시한 무음 구간인 문장 수 | 0 |
| STT | 싱크 | 정답 문장마다 가장 많이 겹치는 받아쓴 문장과의 시작·끝 어긋남 중 큰 값(밀리초 반올림이라 딱 200ms는 통과). 모든 문장이 기준 안이어야 하고 짝이 없으면 실패 | ±200ms |
| 분위기 | 일치율 | `report.json` 숏폼 style(plan의 `STYLE_BY_MOOD`: `full_subtitle` = serious, `highlight` = fun)과 라벨. 자막 있는 숏폼이 없으면(무음 경로) 판정 없음 = 불일치 | ≥ 80% |
| 숏폼 분할 | 문장 경계 | 자막 있는 숏폼의 EDL 컷마다 시작이 어떤 문장 시작, 끝이 어떤 문장 끝과 1ms 안인지(문장은 `analysis/stt.json`, 규칙 검사라 라벨 불필요. `split` 절을 확정한 클립만) | 100% |
| 숏폼 분할 | 이해 점수 | 사람 점수 3점 이상인 숏폼 비율 | ≥ 70% |
| 성능 | 처리 시간 | `report.json` `stage_seconds` 네 단계 합. "10분 1080p" 클립(라벨 `duration` 540~660초, `width`·`height` 짧은 변 1080) 중 가장 긴 것. 그런 클립이 없으면 자료 없음(30초 클립으로 통과하지 않게). 단계별 시간 표는 모든 클립을 보이고 대상 여부를 적는다 | ≤ 900초(15분) |
| 성능 | 최대 VRAM | "10분 1080p" 클립의 `vram.log` 최댓값(MiB). 기준선(대기 중 다른 프로세스 몫)이 들어 있다 | 기록만 |

블러 여부는 render와 같은 흐림 상자로 본다: `worker/faces/timeline.py`의 `blur_tracks`(주인공 트랙 제외)와 `box_at`(표본 사이 보간, 앞뒤 0.3초 유지, 10% 키움)을 그대로 부른다. 그래서 원본 전체(컷 밖 포함)의 흐림 계획을 잰다.

## 4. 사람이 확정할 매칭 규칙

11장 표에 없지만 계산하려고 정한 규칙이다. `metrics.py` 위쪽 상수에 모아 두었고 평가 세트를 만들 때 사람이 확정한다.

- `COVER` 0.5: 라벨 얼굴 상자 넓이의 절반 이상을 흐림 상자가 덮으면 블러된 것.
- `MATCH_IOU` 0.5: 라벨 얼굴과 트랙 표본(라벨 시각에서 표본 간격 절반 안)의 IoU가 이 값 이상이면 같은 얼굴.
- `SILENCE_SHARE` 0.5: 지어낸 문장 판정.
- `BOUNDARY_EPS` 1ms: 컷 경계와 문장 경계를 같다고 보는 차이.
- `MIN_FACE_PX`: "40px"을 상자 짧은 변으로 본다.
- `PERF_SECONDS` 540~660초, `PERF_SHORT_SIDE` 1080: "10분 1080p 영상"을 원본 길이 9~11분, 짧은 변 1080화소로 본다.
- 합치는 방법: 블러·순도·CER은 클립을 모두 합친 비율(micro), 인물 수 비율은 영상마다, 싱크는 모든 문장이 기준 안.

## 5. 하지 않는 것

- 라벨을 모델로 만들어 정답이라 부르지 않는다. 후보는 `"confirmed": false`, `"reviewed": false`로 나오고, 확정은 사람이 검수 화면에서만 한다.
- R2 업로드, 파이프라인 실행(GPU·LLM 비용), `loop/evals` 수정. `loop/`의 실험 루프는 사람이 `program/`과 `evals/`를 정한 뒤에 이 도구를 평가 명령으로 쓸 수 있다.
- 테스트는 `harness/tests/test_evalkit.py`(답을 아는 합성 입력), `harness/tests/test_evalkit_review.py`(초안·검수 화면·검수 안 된 라벨 제외).

## 6. AI 초안과 검수 화면

영상 한 편을 10분 안에 검수하는 것이 목표다. 명령은 저장소 루트에서 돌린다.

1. 초안: `worker/.venv/bin/python -m harness.tools.evalkit.draft <영상 폴더> <산출물> <라벨>`. 영상(`<클립>.mp4` 등)마다 작업자 분석(얼굴 트랙·인물, 받아쓰기)을 GPU 잠금 안에서 로컬로 돌려 `<산출물>/<클립>/artifacts/analysis/`에 두고(같은 원본은 작업자 분석 캐시를 다시 쓴다), 라벨 초안을 쓴다. 산출물 폴더의 `draft.json`(이전 초안)이나 `report.json`(runner.local)에 적힌 원본의 sha256이 지금 영상과 같을 때만 분석을 다시 돌리지 않는다. `draft.json`이 다르면 다시 분석하고, `report.json`의 원본이 다르거나 없으면 숏폼 산출물이 다른 영상의 것이라 오류로 멈춘다. 이름(확장자 뺀 것)이 같은 영상이 둘이면 오류로 멈춘다. 검출 상자는 화면(0~1) 안으로 잘라 넣는다. LLM 단계는 돌리지 않으므로 숏폼 분할·분위기를 평가하려면 1장 2단계의 runner.local 산출물이 있어야 한다. 있는 라벨은 건너뛴다(`--force`는 검수한 라벨도 덮는다). 얼굴·받아쓰기 모델은 `worker/assets/models/`를 쓰고, GPU 받아쓰기는 작업자 서비스 파일(`worker/deploy/cutpick-worker.service`)처럼 `LD_LIBRARY_PATH`에 venv의 `nvidia/cublas/lib`·`nvidia/cudnn/lib`가 있어야 한다(없으면 `libcublas.so.12`를 못 찾는다).
2. 검수: `worker/.venv/bin/python -m harness.tools.evalkit.review <라벨> <영상 폴더> [--port 8765]` 뒤 `http://127.0.0.1:8765/`. 의존성 없는 HTML 한 장(`review.html`)이고 127.0.0.1에서만 연다. Host는 그 포트의 `127.0.0.1`·`localhost`만, `Origin`이 있으면 같은 출처만, 저장은 `Content-Type: application/json`만 받는다(다른 사이트의 요청 위조와 DNS 리바인딩을 막는다). 영상 위에 그 시각(1초 라벨 프레임)의 얼굴 상자가, 아래 시간선에 문장·무음·숏폼 구간이 겹쳐 보인다. 영상 위를 끌면 놓친 얼굴 상자를 더하고, 상자를 눌러 id를 바꾸거나(전체 일괄 가능) 지운다. 문장·무음은 시각·글자를 고치고 "시작=지금", "끝=지금", 지우기, 추가를 한다. 분위기와 숏폼 점수는 고른다. 단축키 스페이스(재생), `,` `.`(1초 이동), Delete(상자 지우기).
3. 저장: 다 본 절만 "검수 완료"를 켜고 저장한다. 검수 표시는 서버가 정한다: 켠 절과 그 항목은 `"confirmed": true`, `"reviewed": true`가 되고, 켜지 않은 절은 보낸 값과 상관없이 절과 항목의 표시가 모두 `false`가 된다(고친 내용만 남는다). 확정할 절에 사람이 채울 값(소리 종류, 분위기, `width`·`height`)이 비었거나, 상자가 화면(0~1) 밖이거나, 문장 시각이 거꾸로거나 글자가 비면 저장을 거절한다. 분위기·분할을 검수 완료로 저장하면 runner.local 산출물이 있어야 평가에서 통과할 수 있다.
4. 평가: 1장 6단계 `evaluate <라벨> <산출물>`.

데이터 규칙: 고객 영상은 학습·평가 사용에 동의한 것만 영상 폴더에 넣는다. 도구는 로컬 폴더만 읽고 쓰며 밖으로 보내지 않는다. 영상·라벨·산출물은 저장소 밖 폴더에 두고 git에 넣지 않는다.

## 7. LLM 단계 고정 평가 세트(숏폼 나누기·말 판정)

계획은 `docs/plans/llm-eval-set.md`. 위 1~6장과 따로, 프롬프트·모델을 바꿀 때 같은 사례 묶음으로 작업자 LLM 단계만 다시 돌려 점수를 비교한다(영상·GPU 파이프라인 없이 사례 JSON만). 명령은 저장소 루트에서 돌리고 사례·결과 폴더는 저장소 밖에 둔다. 평가는 사례 사본만 읽고 게시물·릴스·카드뉴스·캡션·출처 표기를 바꾸지 않는다.

| 순서 | 누가 | 명령 |
| --- | --- | --- |
| 1 사례 | 사람이 고르고 도구가 뽑는다 | `worker/.venv/bin/python -m harness.tools.evalkit.llmcase extract <산출물>/<클립> <사례 폴더> --id a01 --source ours\|licensed --rights "출처·라이선스"`. runner.local 산출물의 `stt.json` 문장(글이 빈 문장 제외)과, plan 처리기와 같은 함수로 계산한 `faces.json` 얼굴 비율(`stranger_face`·`close_up`, 주인공을 주면 `on_screen`)을 담는다. 사례로 만든 분할 프롬프트가 plan 처리기의 프롬프트와 글자까지 같은지 테스트가 본다 |
| 2 초안 | 도구(구독 로그인, 기본 `opus`) | `... -m harness.tools.evalkit.llm_draft <사례 폴더> [--only a01]`. 평가받는 프롬프트가 아닌 초안 전용 프롬프트로 말 판정·좋은 구간·피할 구간·고유명사를 단다. `stranger_face` 0.3 이상 문장은 코드가 피할 구간으로 더한다. 절마다 `"confirmed": false`, `"reviewed": false`. 손님 동의 사례는 거절한다 |
| 3 검수 | 사람 | `... -m harness.tools.evalkit.llm_review <사례 폴더> [--port 8766]` 뒤 `http://127.0.0.1:8766/`. 자막 목록에서 문장을 눌러 시작, Shift+눌러 끝을 고르고 좋은 구간(g)·피할 구간(a, 이유 입력)을 더한다. 말 판정과 고유명사를 고치고 다 본 절만 "검수 완료"로 저장한다(서버가 `confirmed`·`reviewed`를 정하고 자막은 바꾸지 않는다). 보안 규칙은 6장 검수 화면과 같다 |
| 4 목록 | 사람 | `... -m harness.tools.evalkit.llmcase manifest <사례 폴더> --out harness/evalsets/llm/cases.json`(id, 출처, 권리 메모, sha256만, 글귀 없음) |
| 5 실행 | 사람·에이전트(비용) | `... -m harness.tools.evalkit.llm_eval run <사례 폴더> <결과 폴더> --auth api_key --record harness/evalsets/llm/records.jsonl`. 검수 완료 사례만 실제 단계(`split_shorts_noted`, `judge_speech`)로 부르고 호출마다 원응답을 `<결과>/raw/<단계>/<사례>.r<n>.json`에 둔다. 기준선은 `--repeat 3 --baseline`(사람 승인), 일부만은 `--only a01,a02`(기록하지 않음) |
| 6 재채점 | 도구(비용 없음) | `... -m harness.tools.evalkit.llm_eval score <사례 폴더> <결과 폴더>`. 저장한 원응답을 같은 작업자 함수에 다시 넣어 보정·검사 규칙을 바꾼 뒤의 점수를 낸다 |

지표(계획 5장): `split_rule_pass`(재시도 포함)·`split_first_pass`·보정 건수, `split_good_overlap`(좋은 구간과 겹친 숏폼 비율)·`split_avoid_hits`(피할 구간에 걸린 숏폼 수, 기록만), `hook_machine_pass`(1~40자, 숫자·고유명사가 구간 대사에 그대로, `llm/caption.py`의 과장·번역투 문구 없음, 구간에 질문이 없는데 물음표 아님), `speech_accuracy`, 비용(봉투 `total_cost_usd`)·시간·실행 실패 종류(timeout·budget·auth·output). 기준값은 `llm_eval.py`의 `THRESHOLDS` 한곳(계획 4.4)이고, 기준선 대비 기준은 기록 파일의 `baseline` 줄이 있어야 판정한다. 끝 코드는 실패 1, 판정 없음 2, 통과 0. 검수하지 않은 사례는 부르지도 채점하지도 않고 경고한다. 사례 고유명사가 프롬프트 글에 들어 있으면 실행을 거절한다.

인증: `--auth api_key`는 서비스와 같은 경로(`--bare`, `ANTHROPIC_API_KEY`), `--auth login`은 구독 로그인(주 1회 `harness/tools/llm_eval_weekly.sh`, 타이머 `harness/deploy/cutpick-llm-eval-weekly.*`, 설치는 사람). 말 판정의 기본 경로는 로컬(Ollama)이라 GPU 잠금 안에서 돈다.

프롬프트 해시 검사: `scripts/check.sh`가 `worker/.venv/bin/python -m harness.checks.llm_prompt_check`를 돌린다. 두 단계의 프롬프트·사용자 메시지 틀·기본 경로·기본 모델·로컬 LLM 요청 본문(temperature·num_ctx 등, 소스를 읽기만 한다)의 sha256(`harness/tools/evalkit/llmprompt.py`)마다 `harness/evalsets/llm/records.jsonl`에 `pass`나 `baseline` 기록이 있어야 통과한다. 그 줄의 세트 sha256이 `harness/evalsets/llm/cases.json`과 같고 목록과 기록 모두 그 단계의 검수 완료 사례가 40개 이상이어야 친다(손으로 쓴 줄로 통과하지 못하게). run 뒤 사례 세트가 바뀌면 `score --record`는 경고하고 기록하지 않는다. 기준선 전에는 사람이 직접 실행한 `llm_eval record-pending --by "이름" --reason "..."`의 `pending_baseline`도 받지만(에이전트는 실행하지 않는다), 그 단계에 기준선 기록이 생기면 받지 않는다.

테스트: `harness/tests/test_llm_eval.py`(가짜 실행기로 지표 값·끝 코드·재채점·로그인 명령·검수 제외), `harness/tests/test_llm_prompt_check.py`(한 글자 바꾸면 실패).
