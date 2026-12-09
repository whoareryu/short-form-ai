# 결과 화면에서 훅 제목 고치기

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨 (2026-12-10)

## 1. 왜
훅 제목은 숏폼 맨 위에 영상 내내 떠 있는 첫 문구라 틀리면 가장 눈에 띈다. 받아쓰기 오류가 훅 제목에 그대로 들어가는 일이 있다(예: "떼쓰면"이 "때렸으면"으로). 사용자는 완성된 숏폼을 보면서 훅 제목을 고치고, 그 숏폼 하나만 다시 만든다(2026-12-10 사용자 결정, `docs/plans/decisions-2026-12-10.md` 3번).

- 목표: 결과 화면에서 숏폼마다 훅 제목을 보고, 고치고, 그 숏폼만 다시 렌더한다.
- 하지 않는 것: 자막·구간·스타일 고치기, 숏폼 여러 개 한 번에 고치기, 훅 제목 지우기.

## 2. 고른 방법
| 방법 | 장단점 |
| --- | --- |
| 가. 결과 화면에서 고치고 그 숏폼만 재렌더 (고름) | 영상을 보고 고친다. 대기 단계가 늘지 않는다. 재렌더 흐름이 새로 필요하다 |
| 나. 렌더 전에 훅 제목 검토 단계 | 재렌더가 없어 단순하지만 영상을 보기 전에 고치고 기다리는 단계가 하나 늘어난다 |

## 3. 흐름
`done` → (훅 제목 고침) → `rendering` → `done`. 새 상태는 없다. 재렌더가 실패하면 지금처럼 `failed`(단계 render)가 되고, 재시도는 마지막 render 작업의 payload(고친 숏폼 하나)를 다시 돌린다.

- render 작업 payload는 지금과 같은 형식이고 `shorts[]`에 고친 숏폼 하나만 넣는다. 작업자는 바뀌지 않는다(같은 이름 `shorts/<short_id>.mp4`로 덮어쓴다).
- 다시 만드는 동안 프로젝트는 `rendering`이라 화면은 지금 있는 진행 화면을 보여 준다.

## 4. 백엔드 (`backend/apps/editing`)
- `Project.edit_hook_title(short_id: str, hook_title: str, now) -> bool`
  - `done`에서만. 아니면 `InvalidStateTransition`(409). 없는 short_id면 `UnknownShort`(422, `UnknownSegment`와 같게).
  - 같은 값이면 아무것도 하지 않고 False(작업을 만들지 않음). 다르면 그 숏폼의 `edl["hook_title"]`을 바꾸고 이전 출력(`output_name`)을 지운 뒤 `rendering`으로, True. 출력을 지워야 재렌더 결과가 비어 와도 옛 영상이 새 제목인 척 `done`이 되지 않는다(Codex 교차 검토, 2026-12-10).
- `Project.record_render(outputs, now)`: 받은 출력이 모두 있는 숏폼이고, 반영한 뒤 모든 숏폼에 출력이 있으면 `done`. 첫 렌더는 모든 숏폼이 출력이 없으므로 지금처럼 전부 와야 한다.
- 유스케이스 `EditHookTitle(cmd) -> ProjectDto`: `get(for_update=True)` → `edit_hook_title` → True면 render 작업 생성(payload는 `protagonist_person_ids`, `blur_enabled`, `shorts: [고친 숏폼]`, 처음 render와 같은 키).
- API: `POST /api/v1/projects/{project_id}/shorts/{short_id}/hook-title` body `{hook_title: str}` → 200 `ProjectResponse`. 앞뒤 공백을 떼고 1~40자, NUL 거부, 모르는 키 422.
- `ShortDto`·숏폼 목록 응답에 `hook_title: str | null`(EDL 값)을 더한다.
- 재렌더 횟수 제한은 두지 않는다(혼자 쓰는 지금은 필요 없음, 운영 전에 다시 본다).

## 5. 화면 (`ResultScreen.tsx`)
숏폼 카드마다 훅 제목을 보여 주고 [고치기] → 입력칸(40자) → [다시 만들기]. 보내면 프로젝트를 다시 불러 진행 화면으로 바뀐다. 422·409는 칸 아래에 문구로.

```
┌──────────────────────────────┐
│ [숏폼 1 영상]                │
│ 훅 제목: 민원인이 때렸으면  [고치기] │
│   → 입력칸 + [다시 만들기] [취소]   │
└──────────────────────────────┘
```

## 6. 테스트
- 엔티티: done 외 409, 없는 short_id, 같은 값 False, 바뀐 EDL, 부분 출력으로 done, 첫 렌더는 전부 필요.
- 유스케이스·API(통합): 작업 하나 생성(payload의 shorts가 그 숏폼 하나), 같은 값 재전송은 작업 없음, 41자·빈 값 422, 목록에 hook_title.
- 화면: 타입 검사, 실제 브라우저로 고치기 → 진행 화면 확인.
