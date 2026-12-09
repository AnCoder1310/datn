"""Compatibility alias: moved to ``backend.app.modules.shared.practice_errors``."""

from backend.app.modules.shared.practice_errors import *  # noqa: F401,F403
from backend.app.modules.shared.practice_errors import (  # noqa: F401
    PracticeAPIError,
    PracticeRoute,
    practice_exception_handler,
    session_conflict,
)
