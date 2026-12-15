"""커머스 숏폼 제작 자동화(docs/plans/commerce-ax-roadmap.md).

devlog처럼 worker/.venv로 돌고 worker 모듈을 최상위 이름(render, llm, plan, runner)으로 import해 재사용한다.
그래서 worker 폴더를 경로에 넣는다.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "worker"
if str(WORKER) not in sys.path:
    sys.path.insert(0, str(WORKER))
