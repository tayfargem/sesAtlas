"""Web UI presentation assets rendered by ``speaker_recognition.api``.

Each module here is a self-contained HTML page or shared browser-side asset
(CSS/JS). They are plain data modules: importing this package must not build
the API application or load any heavyweight backend.
"""

from speaker_recognition.ui.architecture import ARCHITECTURE_UI_HTML
from speaker_recognition.ui.audio_player import inject_player, player_snippet
from speaker_recognition.ui.base import BASE_CSS, TOOLS_CSS
from speaker_recognition.ui.benchmark import BENCHMARK_DETAILS_UI_HTML
from speaker_recognition.ui.config import CONFIG_UI_HTML
from speaker_recognition.ui.dashboard import DASHBOARD_UI_HTML
from speaker_recognition.ui.data import DATA_CSS, DATA_JS, DATA_MAIN_HTML
from speaker_recognition.ui.enrollment import ENROLLMENT_WIDGET_HTML, ENROLLMENT_WIDGET_JS
from speaker_recognition.ui.library import LIBRARY_PAGE_CSS
from speaker_recognition.ui.shared import SHARED_JS
from speaker_recognition.ui.theme import THEME_CSS, THEME_JS
from speaker_recognition.ui.tools import TOOLS_JS, TOOLS_MAIN_HTML
from speaker_recognition.ui.workspace import WORKSPACE_CSS, WORKSPACE_UI_HTML

__all__ = [
    "ARCHITECTURE_UI_HTML",
    "BASE_CSS",
    "BENCHMARK_DETAILS_UI_HTML",
    "CONFIG_UI_HTML",
    "DASHBOARD_UI_HTML",
    "DATA_CSS",
    "DATA_JS",
    "DATA_MAIN_HTML",
    "ENROLLMENT_WIDGET_HTML",
    "ENROLLMENT_WIDGET_JS",
    "LIBRARY_PAGE_CSS",
    "SHARED_JS",
    "THEME_CSS",
    "THEME_JS",
    "TOOLS_CSS",
    "TOOLS_JS",
    "TOOLS_MAIN_HTML",
    "WORKSPACE_CSS",
    "WORKSPACE_UI_HTML",
    "inject_player",
    "player_snippet",
]
