# loop

허브: [루트 CLAUDE.md](../CLAUDE.md)

측정으로 개선을 판정하는 실험 루프. 방식 출처: https://github.com/karpathy/autoresearch

상태: 모델 지표 실험(번호판 F1, 장면 경계 F1, STT CER 등, `docs/plans/planA.md`) 전용 틀이다. `program/`과 `evals/`가 비어 있어 아직 한 번도 돌리지 않았다. 폴더는 비워 둔 채 유지한다.

지금 실제로 도는 개선 루프는 이 폴더가 아니다.

- 게시 성과 보고: `devlog/insights_report.py`(설계 `docs/design/devlog-insights-report.md`)
- 성과 연결 판정: `harness/checks/loop_check.py`
- 기획 → 변형 생산: `studio/`

- `program/`: 사람이 쓰는 목표·규칙·예산·중단 조건. 에이전트는 읽기만 한다.
- `workspace/`: 에이전트가 수정하는 유일한 곳(`results/` 기록은 별도).
- `evals/`: 평가와 정답 기준. 읽기 전용.
- `results/`: 실험 기록. 추가만 하고 기존 기록은 고치지 않는다.

시작 조건

- `program/`(목표, 지표와 방향, 실행 명령, 예산·시간 제한, 중단 조건)과 `evals/`가 없으면 시작하지 말고 사람에게 묻는다. 에이전트가 지표나 평가를 지어내지 않는다.
- git으로 현재 상태를 커밋한다. git이 없으면 사람에게 `git init`을 요청한다.

순서

1. 기준선을 실행해 기록한다.
2. 가설을 하나만 세우고 `workspace/`를 수정한다.
3. 고정 예산으로 실행하고 `evals/`로 측정한다.
4. 개선이면 keep, 같거나 나쁘거나 crash면 `workspace/`만 되돌린다(새로 생긴 파일도 지운다). 시간 제한을 넘기면 중단하고 crash로 본다. 단, 성능이 같고 더 단순해졌다면 단순한 쪽을 keep한다.
5. 결과를 keep/discard/crash로 `results/`에 기록하고 2로 돌아간다. 중단 조건에 닿으면 멈춘다.
