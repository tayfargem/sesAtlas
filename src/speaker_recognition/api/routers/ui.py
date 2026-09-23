from importlib.resources import files
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, Response

from speaker_recognition.ui import (
    ARCHITECTURE_UI_HTML,
    BASE_CSS,
    BENCHMARK_DETAILS_UI_HTML,
    CONFIG_UI_HTML,
    DASHBOARD_UI_HTML,
    DATA_UI_HTML,
    LIBRARY_PAGE_CSS,
    LIBRARY_UI_HTML,
    SHARED_JS,
    THEME_CSS,
    THEME_JS,
    TOOLS_CSS,
    TOOLS_UI_HTML,
)
from speaker_recognition.ui.audio_player import inject_player

# Web-optimized rendition of the canonical assets/logo/sesAtlas.jpeg. The wheel
# build intentionally uses no force-include, so the packaged copy must live
# inside the package; keep it in sync with the canonical source.
PROJECT_LOGO = Path(str(files("speaker_recognition").joinpath("_assets", "sesAtlas.jpeg")))

router = APIRouter(include_in_schema=False)


@router.get("/", include_in_schema=False)
def root():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/ui/tools")


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def ui_legacy():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/ui/tools")


@router.get("/ui/tools", response_class=HTMLResponse, include_in_schema=False)
def tools_ui():
    return inject_player(TOOLS_UI_HTML)


@router.get("/ui/library", response_class=HTMLResponse, include_in_schema=False)
def library_ui():
    return inject_player(LIBRARY_UI_HTML)


@router.get("/ui/speakers", response_class=HTMLResponse, include_in_schema=False)
def speakers_legacy():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/ui/library?tab=catalog")


@router.get("/ui/theme.css", include_in_schema=False)
def theme_css():
    return Response(THEME_CSS, media_type="text/css")


@router.get("/ui/base.css", include_in_schema=False)
def base_css():
    return Response(BASE_CSS, media_type="text/css")


@router.get("/ui/library.css", include_in_schema=False)
def library_css():
    return Response(LIBRARY_PAGE_CSS, media_type="text/css")


@router.get("/ui/tools.css", include_in_schema=False)
def tools_css():
    return Response(TOOLS_CSS, media_type="text/css")


@router.get("/ui/theme.js", include_in_schema=False)
def theme_js():
    return Response(THEME_JS, media_type="application/javascript")


@router.get("/ui/shared.js", include_in_schema=False)
def shared_js():
    return Response(SHARED_JS, media_type="application/javascript")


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
