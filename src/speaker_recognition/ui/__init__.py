"""Web UI presentation assets rendered by ``speaker_recognition.api``.

Each module here is a self-contained HTML page or shared browser-side asset
(CSS/JS). They are plain data modules: importing this package must not build
the API application or load any heavyweight backend.
"""

from speaker_recognition.ui.architecture import ARCHITECTURE_UI_HTML
from speaker_recognition.ui.audio_player import inject_player, player_snippet
from speaker_recognition.ui.benchmark import BENCHMARK_DETAILS_UI_HTML
from speaker_recognition.ui.config import CONFIG_UI_HTML
from speaker_recognition.ui.dashboard import DASHBOARD_UI_HTML
from speaker_recognition.ui.data import DATA_UI_HTML
from speaker_recognition.ui.speakers import SPEAKERS_UI_HTML
from speaker_recognition.ui.theme import THEME_CSS, THEME_JS
from speaker_recognition.ui.user import USER_UI_HTML

__all__ = [
    "ARCHITECTURE_UI_HTML",
    "BENCHMARK_DETAILS_UI_HTML",
    "CONFIG_UI_HTML",
    "DASHBOARD_UI_HTML",
    "DATA_UI_HTML",
    "SPEAKERS_UI_HTML",
    "THEME_CSS",
    "THEME_JS",
    "USER_UI_HTML",
    "inject_player",
    "player_snippet",
]
