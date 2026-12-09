"""개발 일지 숏츠: 하루의 커밋과 결과 화면으로 세로 숏폼 한 편을 만든다(docs/design/devlog-shorts.md).

worker의 render·llm 모듈을 그대로 쓴다. worker 모듈은 worker/ 안에서 최상위 이름(render, llm, plan)으로 import하므로
그 폴더를 경로에 넣는다.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "worker"
if str(WORKER) not in sys.path:
    sys.path.insert(0, str(WORKER))
