from importlib.resources import files
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, Response

from ..architecture_ui import ARCHITECTURE_UI_HTML
from ..audio_player import inject_player
from ..benchmark_details_ui import BENCHMARK_DETAILS_UI_HTML
from ..config_ui import CONFIG_UI_HTML
from ..dashboard_ui import DASHBOARD_UI_HTML
from ..data_ui import DATA_UI_HTML
from ..speakers_ui import SPEAKERS_UI_HTML
from ..theme import THEME_CSS, THEME_JS
from ..user_ui import USER_UI_HTML

# Web-optimized rendition of the canonical assets/logo/sesAtlas.jpeg. The wheel
# build intentionally uses no force-include, so the packaged copy must live
# inside the package; keep it in sync with the canonical source.
PROJECT_LOGO = Path(str(files("speaker_recognition").joinpath("_assets", "sesAtlas.jpeg")))

router = APIRouter(include_in_schema=False)


@router.get("/", include_in_schema=False)
def root():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/ui")


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def user_ui():
    return inject_player(USER_UI_HTML)


@router.get("/ui/theme.css", include_in_schema=False)
def theme_css():
    return Response(THEME_CSS, media_type="text/css")


@router.get("/ui/theme.js", include_in_schema=False)
def theme_js():
    return Response(THEME_JS, media_type="application/javascript")


@router.get("/ui/logo", include_in_schema=False)
def project_logo():
    return FileResponse(PROJECT_LOGO, media_type="image/jpeg")


@router.get("/ui/settings", response_class=HTMLResponse, include_in_schema=False)
def configuration_ui():
    return CONFIG_UI_HTML


@router.get("/ui/architecture", response_class=HTMLResponse, include_in_schema=False)
def architecture_ui():
    return ARCHITECTURE_UI_HTML


@router.get("/ui/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard_ui():
    return DASHBOARD_UI_HTML


@router.get("/ui/data", response_class=HTMLResponse, include_in_schema=False)
def data_ui():
    return inject_player(DATA_UI_HTML)


@router.get("/ui/benchmark-details", response_class=HTMLResponse, include_in_schema=False)
def benchmark_details_ui():
    return BENCHMARK_DETAILS_UI_HTML


@router.get("/ui/speakers", response_class=HTMLResponse, include_in_schema=False)
def speakers_ui():
    return SPEAKERS_UI_HTML
