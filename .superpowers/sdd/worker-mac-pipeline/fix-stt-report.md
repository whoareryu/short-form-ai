# fix-stt 보고

## 변경
- worker/stt/whisper.py: `drop_non_speech(raw)` 추가(순수 함수, mlx 결과의 dict 목록을 거름. no_speech_prob>0.6 and avg_logprob<-1.0, 또는 compression_ratio>2.4 버림). `mlx_transcriber`가 SttSegment 만들기 전에 적용. `drop_hallucinations`는 빈 텍스트·end<=start 문장도 버림. SttSegment·stt.json 형식 불변.
- worker/tests/test_analyze_handler.py: 테스트 2개 추가.

## TDD
- RED: `ImportError: cannot import name 'drop_non_speech'` (collection error).
- GREEN: worker 전체 124 passed, 1 skipped. scripts/check.sh 통과.

## 실제 오디오 확인 (mlx_whisper 원시값, nice -n 10, 1프로세스)
- 구간(60~105s, 575~600s) 따로, 그리고 전체 10분 1회 실행. 결과는 stt.json과 달라짐(비결정적, 창 정렬 차이). "foreign"·"슬픔"은 재현되지 않음.
- 핵심: mlx가 주는 값은 30초 창 단위로 여러 문장이 같은 값을 공유한다. 이 영상에서 no_speech_prob는 전 문장 0.00, avg_logprob는 nan(!) 또는 -0.5~-0.8, 이상 구간 575~596s는 avg_logprob -4.06/-4.43인데 nsp 0.00이라 표준 규칙(둘 다 만족)으로는 안 걸림. 같은 문장 반복("uranium을 만들어본 적이 있어요." x4)은 compression_ratio 2.22로 임계 2.4 아래.
- 결론: 신뢰값 규칙은 이 영상의 가짜를 하나도 못 거름(전체 198문장 중 198 유지). 빈 문장·길이 0 문장(예: 79.0s '', 81.5s '', 90.7 길이 0)은 새 규칙으로 버려짐. 영문 단독 토큰("Therapist", "slices", "thus")은 안 걸림. 손으로 쓴 단어 목록은 지시대로 넣지 않음.
- 제안(사람 판단): avg_logprob 단독 < -1.0 규칙(whisper 디코딩 실패 기준)은 575~596s 같은 구간을 잡지만 nan 처리와 실제 말 손실 위험이 있어 적용하지 않음. 또는 한국어 설정에서 영문 단독 문장 거르기.
