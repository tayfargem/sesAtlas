from importlib.resources import files
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from speaker_recognition.ui import (
    ARCHITECTURE_UI_HTML,
    BASE_CSS,
    BENCHMARK_DETAILS_UI_HTML,
    CONFIG_UI_HTML,
    DASHBOARD_UI_HTML,
    LIBRARY_PAGE_CSS,
    SHARED_JS,
    THEME_CSS,
    THEME_JS,
    TOOLS_CSS,
    WORKSPACE_CSS,
    WORKSPACE_UI_HTML,
)

# Web-optimized rendition of the canonical assets/logo/sesAtlas.jpeg. The wheel
# build intentionally uses no force-include, so the packaged copy must live
# inside the package; keep it in sync with the canonical source.
PROJECT_LOGO = Path(str(files("speaker_recognition").joinpath("_assets", "sesAtlas.jpeg")))

router = APIRouter(include_in_schema=False)

# Every legacy page is now a 307 redirect into the single workspace page so the
# UI exposes exactly one pipeline path per task. The library redirect keeps the
# ``source`` parameter and normalizes ``tab`` to the workspace tab ids.
_LIBRARY_TABS = ("register", "catalog", "coherence")


@router.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/ui/workspace")


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def ui_legacy():
    return RedirectResponse("/ui/workspace")


@router.get("/ui/tools", response_class=HTMLResponse, include_in_schema=False)
def tools_legacy():
    return RedirectResponse("/ui/workspace?tab=analysis")


@router.get("/ui/library", response_class=HTMLResponse, include_in_schema=False)
def library_legacy(request: Request):
    params = dict(request.query_params)
    tab = params.get("tab", "register")
    if tab not in _LIBRARY_TABS:
        tab = "register"
    params["tab"] = tab
    return RedirectResponse("/ui/workspace?" + urlencode(params))


@router.get("/ui/speakers", response_class=HTMLResponse, include_in_schema=False)
def speakers_legacy():
    return RedirectResponse("/ui/workspace?tab=catalog")


@router.get("/ui/data", response_class=HTMLResponse, include_in_schema=False)
def data_legacy():
    return RedirectResponse("/ui/workspace?tab=sources")


@router.get("/ui/workspace", response_class=HTMLResponse, include_in_schema=False)
def workspace_ui():
    return WORKSPACE_UI_HTML


@router.get("/ui/workspace.css", include_in_schema=False)
def workspace_css():
    return Response(WORKSPACE_CSS, media_type="text/css")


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


@router.get("/ui/benchmark-details", response_class=HTMLResponse, include_in_schema=False)
def benchmark_details_ui():
    return BENCHMARK_DETAILS_UI_HTML
