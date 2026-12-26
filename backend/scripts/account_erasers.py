"""회원 삭제 때 부를 BC eraser 목록. 탈퇴 API(main.py)와 삭제·정리 스크립트가 같은 목록을 쓴다.

BC끼리 import하지 않으므로 BC를 모두 아는 최상위(앱 조립)에서 묶는다. 새 BC가 사용자 데이터를 가지면 여기에 더한다.
"""

from apps.admin.dependencies.erasure_dependencies import AdminAccountEraser
from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.dependencies.erasure_dependencies import EditingAccountEraser, get_prefix_storage
from core.matrix.grid_smith_erasure_manager import AccountDataEraser


def default_account_erasers(storage: PrefixStorage | None = None) -> list[AccountDataEraser]:
    """storage가 없으면 설정의 R2를 쓴다(설정이 비면 지울 영상이 있을 때만 실패한다)."""
    return [EditingAccountEraser(storage or get_prefix_storage()), AdminAccountEraser()]
