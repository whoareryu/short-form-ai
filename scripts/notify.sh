#!/usr/bin/env bash
# 운영 실패 알림. CUTPICK_ALERT_URL이 있으면 그 주소로 POST하고, 없거나 보내지 못하면 저장소 루트 alerts.log에 한 줄 남긴다.
# 사용: scripts/notify.sh "<제목>" "<내용>"   (늘 0으로 끝난다. 알림이 실패해도 부른 쪽을 실패로 만들지 않는다)
# 값: CUTPICK_ALERT_URL(ntfy 주제 주소, 디스코드·슬랙 웹훅), CUTPICK_ALERT_FORMAT=plain|discord|slack(기본 plain)
# systemd 알림 단위(scripts/deploy/cutpick-notify@.service)는 ~/srv/short-form/alerts.env에서 값을 읽는다.
title="${1:-CutPick 알림}"
body="${2:-}"
log="$(cd "$(dirname "$0")/.." && pwd)/alerts.log"
url="${CUTPICK_ALERT_URL:-}"
format="${CUTPICK_ALERT_FORMAT:-plain}"
text="$title"$'\n'"$body"

record() {  # 시각, 사유, 제목, 내용을 한 줄로(줄바꿈은 " | ")
  printf '%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$1" "$title" "${body//$'\n'/ | }" >> "$log" || true
}

if [ -z "$url" ]; then
  record "주소 없음"
  exit 0
fi

case "$format" in
  discord) key=content; type=application/json ;;  # 디스코드는 2000자 제한이라 아래에서 자른다
  slack) key=text; type=application/json ;;
  *) key=""; type="text/plain; charset=utf-8" ;;
esac
if [ -n "$key" ]; then
  payload=$(printf '%s' "$text" | /usr/bin/python3 -c 'import json, sys; print(json.dumps({sys.argv[1]: sys.stdin.read()[:1900]}, ensure_ascii=False))' "$key") || payload=""
else
  payload="$text"
fi

if [ -z "$payload" ] || ! printf '%s' "$payload" | curl -fsS -m 15 -X POST -H "Content-Type: $type" --data-binary @- "$url" > /dev/null 2>&1; then
  record "전송 실패($format)"
fi
exit 0
