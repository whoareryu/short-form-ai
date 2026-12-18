"""작업 종류별 처리기 목록. 처리기는 (job, ctx) -> result(dict)이다.

결과 형식은 docs/spec/job-results.schema.json의 같은 이름 $defs를 따른다.
처리기가 없는 종류는 받지 않는다.
"""

from collections.abc import Callable

from runner.handlers.analyze import handle_analyze
from runner.handlers.compose import handle_compose
from runner.handlers.diary_compose import handle_diary_compose
from runner.handlers.diary_render import handle_diary_render
from runner.handlers.plan import handle_plan
from runner.handlers.preprocess import handle_preprocess
from runner.handlers.promo_render import handle_promo_render
from runner.handlers.render import handle_render
from runner.jobs import Context, Job

Handler = Callable[[Job, Context], dict]

HANDLERS: dict[str, Handler] = {
    "preprocess": handle_preprocess,
    "analyze": handle_analyze,
    "plan": handle_plan,
    "render": handle_render,
    "compose": handle_compose,
    "promo_render": handle_promo_render,
    "diary_compose": handle_diary_compose,
    "diary_render": handle_diary_render,
}
