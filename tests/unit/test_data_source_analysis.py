"""Source-analysis distributions, cut-off evaluation and their API/UI wiring."""

import json

import numpy as np
import pytest
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.api.routers.ui import ANALYSIS_FOLDERS_PER_PAGE, _folder_pagination
from sa_app.data_source_analysis import (
    RecordingMeasures,
    collect_recording_measures,
    evaluate_registration_thresholds,
    list_subfolders,
    normalize_subpath,
    summarize_recording_distributions,
)


def write_tone(path, duration: float, sample_rate: int = 16000) -> None:
    time = np.arange(int(sample_rate * duration), dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220.0 * time)).astype(np.float32)
    sf.write(path, tone, sample_rate)


def make_source_root(tmp_path, durations_by_speaker):
    """A folder source with per-speaker subfolders of the given durations."""
    root = tmp_path / "recordings"
    for speaker, durations in durations_by_speaker.items():
        directory = root / speaker
        directory.mkdir(parents=True)
        for index, duration in enumerate(durations):
            write_tone(directory / f"call_{index}.wav", duration)
    return root


def test_collect_measures_reports_duration_size_and_unreadable(tmp_path):
    root = make_source_root(tmp_path, {"alice": [5.0, 45.0], "bob": [90.0]})
    (root / "alice" / "broken.wav").write_bytes(b"not audio")

    measures = collect_recording_measures(root)

    assert measures.file_count == 4
    assert measures.unreadable_files == 1
    assert sorted(measures.durations) == pytest.approx([5.0, 45.0, 90.0])
    # A 16 kHz mono 16-bit PCM wav is 2 bytes per frame plus a fixed header.
    assert measures.sizes == pytest.approx(
        [44 + 2 * 16000 * duration for duration in (5.0, 45.0, 90.0)], rel=0.01
    )


def test_collect_measures_applies_speaker_pattern(tmp_path):
    root = make_source_root(tmp_path, {"alice": [10.0], "backup": [20.0]})
    import re

    # Patterns always carry a capture group (compile_speaker_pattern enforces it).
    pattern = re.compile(r"(alice)")

    measures = collect_recording_measures(root, pattern)

    assert measures.file_count == 1
    assert measures.durations == pytest.approx([10.0])


def test_collect_measures_rejects_missing_folder(tmp_path):
    with pytest.raises(ValueError, match="Folder does not exist"):
        collect_recording_measures(tmp_path / "missing")


def test_summary_buckets_and_percentiles(tmp_path):
    durations = [10.0, 20.0, 45.0, 90.0, 200.0, 700.0]
    root = make_source_root(tmp_path, {"alice": durations})
    measures = collect_recording_measures(root)

    summary = summarize_recording_distributions(measures)

    assert summary["fileCount"] == 6
    assert summary["readableFiles"] == 6
    assert summary["totalDurationSeconds"] == pytest.approx(sum(durations), abs=0.1)
    duration = summary["duration"]
    assert duration["minSeconds"] == pytest.approx(10.0, abs=0.1)
    assert duration["maxSeconds"] == pytest.approx(700.0, abs=0.1)
    assert duration["percentiles"]["p50"] == pytest.approx(67.5, abs=0.5)
    buckets = {
        (bucket["fromSeconds"], bucket["toSeconds"]): bucket["count"]
        for bucket in duration["histogram"]
    }
    assert buckets[(0.0, 15.0)] == 1
    assert buckets[(15.0, 30.0)] == 1
    assert buckets[(30.0, 60.0)] == 1
    assert buckets[(60.0, 120.0)] == 1
    assert buckets[(120.0, 300.0)] == 1
    assert buckets[(600.0, None)] == 1
    assert sum(buckets.values()) == 6
    size_buckets = summary["size"]["histogram"]
    assert sum(bucket["count"] for bucket in size_buckets) == 6


def test_summary_empty_source(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()

    summary = summarize_recording_distributions(collect_recording_measures(root))

    assert summary["fileCount"] == 0
    assert summary["readableFiles"] == 0
    assert summary["duration"]["percentiles"]["p50"] == 0.0
    assert all(bucket["count"] == 0 for bucket in summary["duration"]["histogram"])


def test_threshold_evaluation_counts_skips_and_window_coverage():
    measures = RecordingMeasures(durations=[20.0, 40.0, 50.0, 130.0], sizes=[10, 100, 1000, 10000])

    evaluation = evaluate_registration_thresholds(
        measures,
        min_file_duration_seconds=45.0,
        min_file_size_bytes=100,
        max_duration_seconds=120.0,
        over_duration_policy="reject",
        analysis_window_origin="tail",
        analysis_window_seconds=50.0,
    )

    assert evaluation["skippedByMinDuration"] == {"count": 2, "ratio": 0.5}
    assert evaluation["skippedByMinSize"] == {"count": 1, "ratio": 0.25}
    # An active window takes precedence over the max-duration policy at
    # enrolment, so no rejection/truncation count is applicable here.
    assert evaluation["overMaxDuration"] is None
    assert evaluation["shorterThanWindow"] == {"count": 3, "ratio": 0.75}
    assert evaluation["croppedByWindow"] == {"count": 1, "ratio": 0.25}


def test_threshold_evaluation_without_window():
    measures = RecordingMeasures(durations=[20.0], sizes=[10])

    evaluation = evaluate_registration_thresholds(
        measures,
        min_file_duration_seconds=0.0,
        min_file_size_bytes=0,
        max_duration_seconds=300.0,
        over_duration_policy="reject",
        analysis_window_origin="full",
        analysis_window_seconds=None,
    )

    assert evaluation["shorterThanWindow"] is None
    assert evaluation["croppedByWindow"] is None
    assert evaluation["skippedByMinDuration"] == {"count": 0, "ratio": 0.0}
    # Without a window the max-duration policy is the one enrolment applies.
    assert evaluation["overMaxDuration"] == {"count": 0, "ratio": 0.0}


def test_threshold_evaluation_zero_second_window_is_inactive():
    """A zero-second window crops nothing (``AudioPreprocessor._active_window``)."""
    measures = RecordingMeasures(durations=[20.0, 60.0], sizes=[10, 100])

    evaluation = evaluate_registration_thresholds(
        measures,
        min_file_duration_seconds=0.0,
        min_file_size_bytes=0,
        max_duration_seconds=25.0,
        over_duration_policy="reject",
        analysis_window_origin="tail",
        analysis_window_seconds=0.0,
    )

    assert evaluation["shorterThanWindow"] is None
    assert evaluation["croppedByWindow"] is None
    # The max-duration policy applies because no window is active.
    assert evaluation["overMaxDuration"] == {"count": 1, "ratio": 0.5}


@pytest.fixture
def analysis_source(demo_config, tmp_path):
    """A registered folder source whose durations straddle the cut-offs."""
    root = make_source_root(tmp_path, {"alice": [20.0, 45.0, 130.0]})
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Analysis corpus", "path": str(root), "sourceType": "folder"},
        )
    assert added.status_code == 200
    return added.json()["source"]["id"]


def test_analysis_endpoint_returns_summary_and_thresholds(demo_config, analysis_source):
    with TestClient(create_app(demo_config)) as client:
        response = client.get(f"/v1/data-sources/{analysis_source}/analysis")

    assert response.status_code == 200
    payload = response.json()
    assert payload["sourceId"] == analysis_source
    assert payload["summary"]["fileCount"] == 3
    assert payload["summary"]["readableFiles"] == 3
    assert len(payload["summary"]["duration"]["histogram"]) == 7
    thresholds = payload["thresholds"]
    assert thresholds["minFileDurationSeconds"] == demo_config.audio.min_file_duration_seconds
    assert thresholds["skippedByMinDuration"]["count"] == 0


def test_analysis_endpoint_applies_hard_filter_floor(demo_config, analysis_source):
    """The evaluation must use the effective registration config, not the base one."""
    demo_config = updated(
        demo_config,
        enrollment={
            "hard_filtering": True,
            "hard_filter_min_seconds": 60.0,
            "hard_filter_tail_seconds": 30.0,
        },
    )
    with TestClient(create_app(demo_config)) as client:
        response = client.get(f"/v1/data-sources/{analysis_source}/analysis")

    assert response.status_code == 200
    thresholds = response.json()["thresholds"]
    assert thresholds["minFileDurationSeconds"] == 60.0
    assert thresholds["analysisWindowOrigin"] == "tail"
    assert thresholds["analysisWindowSeconds"] == 30.0
    assert thresholds["skippedByMinDuration"]["count"] == 2
    assert thresholds["shorterThanWindow"]["count"] == 1
    assert thresholds["croppedByWindow"]["count"] == 2
    # The active tail window takes precedence over the 25 s max-duration
    # policy, so the endpoint must not claim those files would be rejected.
    assert thresholds["overMaxDuration"] is None


def test_source_analysis_page_marks_max_duration_inactive_under_window(
    demo_config, analysis_source
):
    """With hard filtering on, the window crop wins over the max-duration policy."""
    demo_config = updated(demo_config, enrollment={"hard_filtering": True})
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/source-analysis?source={analysis_source}")

    assert page.status_code == 200
    assert "Kırpma penceresi etkinken uygulanmaz" in page.text


def test_analysis_endpoint_rejects_non_folder_sources(demo_config):
    with TestClient(create_app(demo_config)) as client:
        response = client.get("/v1/data-sources/active-database/analysis")

    assert response.status_code == 404


def test_source_analysis_page_renders_one_toggleable_histogram_and_cutoffs(
    demo_config, analysis_source
):
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/source-analysis?source={analysis_source}")

    assert page.status_code == 200
    html = page.text
    assert "data-histogram-chart" in html
    assert "histogram-data" in html
    payload = json.loads(html.split('class="histogram-data">', 1)[1].split("</script>", 1)[0])
    # One chart box carries both metrics and defaults to duration.
    assert payload["default"] == "duration"
    assert [series["key"] for series in payload["series"]] == ["duration", "size"]
    for series in payload["series"]:
        assert series["labels"]
        assert len(series["labels"]) == len(series["counts"])
    assert "Kayıt süreleri" in html
    assert "Kayıt boyutları" in html
    assert "Eşikler ve kesme noktaları" in html


def test_source_analysis_page_warns_when_most_recordings_miss_the_floor(demo_config, tmp_path):
    """The point of the page: a cut-off most recordings fail must be called out."""
    root = make_source_root(tmp_path, {"alice": [20.0, 25.0, 30.0, 35.0, 200.0]})
    demo_config = updated(
        demo_config,
        enrollment={
            "hard_filtering": True,
            "hard_filter_min_seconds": 120.0,
            "hard_filter_tail_seconds": 60.0,
        },
    )
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Short calls", "path": str(root), "sourceType": "folder"},
        )
        page = client.get(f"/ui/source-analysis?source={added.json()['source']['id']}")

    assert page.status_code == 200
    assert "minimum süre eşiğinin altında" in page.text
    assert "120 saniyelik" in page.text


def test_source_analysis_page_without_source_shows_empty_state(demo_config):
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/source-analysis")

    assert page.status_code == 200
    assert "Analiz için kaynak seçin" in page.text


def test_source_analysis_page_rejects_database_sources(demo_config):
    import sqlite3

    # The active-database built-in only appears once the catalog file exists.
    sqlite3.connect(demo_config.paths.database).close()
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/source-analysis?source=active-database")

    assert page.status_code == 200
    assert "Dağılım analizi yalnızca klasör kaynakları" in page.text


def test_source_analysis_page_library_store_without_folder_is_empty(demo_config):
    """An empty legacy store is not offered as a corpus; one with files is.

    Nothing writes to the enrollment store anymore, so it only matters while
    audio retained by an older version is still there: then it is selectable
    and analyzable like any other source, and an empty one stays off the page
    rather than rendering an empty corpus.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/source-analysis?source=library-store")
        assert page.status_code == 200
        assert "Bu kaynakta okunabilir ses dosyası bulunamadı" not in page.text

        legacy = demo_config.paths.enrollment / "abc123" / "fake_deterministic"
        legacy.mkdir(parents=True)
        write_tone(legacy / "001_legacy.wav", 1.0)
        page = client.get("/ui/source-analysis?source=library-store")
        assert page.status_code == 200
        assert "Bu kaynakta okunabilir ses dosyası bulunamadı" not in page.text
        assert "abc123" in page.text


def test_normalize_subpath_collapses_and_rejects_escape():
    assert normalize_subpath(None) == ""
    assert normalize_subpath("") == ""
    assert normalize_subpath("//alice//bob/") == "alice/bob"
    assert normalize_subpath("alice\\bob") == "alice/bob"
    assert normalize_subpath("./alice") == "alice"
    with pytest.raises(ValueError, match="within the data source"):
        normalize_subpath("../alice")


def test_collect_recording_measures_scopes_to_subfolder(tmp_path):
    root = tmp_path / "corpus"
    (root / "alice").mkdir(parents=True)
    (root / "bob" / "deep").mkdir(parents=True)
    write_tone(root / "alice" / "call.wav", 20.0)
    write_tone(root / "bob" / "deep" / "call.wav", 60.0)

    assert collect_recording_measures(root).file_count == 2

    bob = collect_recording_measures(root, subpath="bob")
    assert bob.file_count == 1
    assert bob.durations == pytest.approx([60.0])

    deep = collect_recording_measures(root, subpath="bob/deep")
    assert deep.durations == pytest.approx([60.0])


def test_collect_recording_measures_rejects_path_escape(tmp_path):
    root = tmp_path / "corpus"
    root.mkdir()
    with pytest.raises(ValueError, match="within the data source"):
        collect_recording_measures(root, subpath="../outside")


def test_list_subfolders_reports_immediate_children_and_counts(tmp_path):
    root = tmp_path / "corpus"
    (root / "alice").mkdir(parents=True)
    (root / "bob" / "deep").mkdir(parents=True)
    write_tone(root / "alice" / "a1.wav", 5.0)
    write_tone(root / "alice" / "a2.wav", 6.0)
    write_tone(root / "bob" / "deep" / "b1.wav", 7.0)

    folders = list_subfolders(root)
    assert [(folder.name, folder.file_count) for folder in folders] == [
        ("alice", 2),
        ("bob", 1),
    ]

    in_bob = list_subfolders(root, subpath="bob")
    assert [(folder.name, folder.file_count) for folder in in_bob] == [("deep", 1)]


def test_source_analysis_page_drills_into_subfolder(demo_config, tmp_path):
    root = tmp_path / "corpus"
    (root / "alice" / "deep").mkdir(parents=True)
    (root / "bob").mkdir(parents=True)
    write_tone(root / "alice" / "top.wav", 30.0)
    write_tone(root / "alice" / "deep" / "deep.wav", 90.0)
    write_tone(root / "bob" / "other.wav", 15.0)
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Corpus", "path": str(root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        overview = client.get(f"/ui/source-analysis?source={source_id}")
        assert "<dt>Dosya</dt><dd>3</dd>" in overview.text
        # Both first-level folders are listed as drill-down links.
        assert "path=bob" in overview.text
        assert "path=alice" in overview.text

        level_one = client.get(f"/ui/source-analysis?source={source_id}&path=alice")
        assert "<dt>Dosya</dt><dd>2</dd>" in level_one.text
        # The child folder is offered as a root-relative drill-down link.
        assert "📁 deep" in level_one.text
        assert "path=alice%2Fdeep" in level_one.text

        deep = client.get(f"/ui/source-analysis?source={source_id}&path=alice/deep")
        assert "<dt>Dosya</dt><dd>1</dd>" in deep.text
        # Breadcrumb trail links back up to the parent folder.
        assert "Corpus" in deep.text
        assert "path=alice" in deep.text


def test_source_analysis_subfolder_navigation_swaps_region_without_reload(demo_config, tmp_path):
    """An HTMX drill-down swaps only the region below the source picker."""
    root = tmp_path / "corpus"
    (root / "alice").mkdir(parents=True)
    write_tone(root / "alice" / "inside.wav", 30.0)
    write_tone(root / "outside.wav", 15.0)
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Corpus", "path": str(root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        # The full page marks the swap region and its links stay plain links.
        overview = client.get(f"/ui/source-analysis?source={source_id}")
        assert 'id="analysis-region"' in overview.text
        assert 'hx-get="/ui/source-analysis?' in overview.text

        partial = client.get(
            f"/ui/source-analysis?source={source_id}&path=alice",
            headers={"HX-Request": "true"},
        )
        assert partial.status_code == 200
        assert 'id="analysis-region"' in partial.text
        assert "<html" not in partial.text
        assert "<dt>Dosya</dt><dd>1</dd>" in partial.text
        # The source picker above the region is not part of the swap.
        assert 'name="source"' not in partial.text


def test_source_analysis_page_rejects_parent_traversal(demo_config, analysis_source):
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/source-analysis?source={analysis_source}&path=../outside")

    assert page.status_code == 200
    assert "Subfolder path must stay within the data source" in page.text


def test_source_analysis_page_puts_distribution_above_folder_browser(demo_config, analysis_source):
    """The recording stats belong above the folder browser, not below it."""
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/source-analysis?source={analysis_source}")

    html = page.text
    assert html.index("Kayıt süreleri ve boyutları") < html.index("Alt klasörlere göz at")


def test_source_analysis_page_paginates_subfolder_list(demo_config, tmp_path):
    root = tmp_path / "corpus"
    root.mkdir()
    write_tone(root / "call.wav", 20.0)
    for index in range(40):
        (root / f"speaker_{index:02d}").mkdir(parents=True)
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Corpus", "path": str(root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        first = client.get(f"/ui/source-analysis?source={source_id}")
        assert "📁 speaker_00" in first.text
        assert "📁 speaker_35" in first.text
        assert "speaker_36" not in first.text
        assert "40 alt klasör" in first.text
        assert "page=2" in first.text

        second = client.get(f"/ui/source-analysis?source={source_id}&page=2")
        assert "📁 speaker_36" in second.text
        assert "📁 speaker_39" in second.text
        assert "speaker_00" not in second.text

        # Out-of-range and malformed page requests clamp to a real page.
        clamped = client.get(f"/ui/source-analysis?source={source_id}&page=99")
        assert "📁 speaker_39" in clamped.text
        malformed = client.get(f"/ui/source-analysis?source={source_id}&page=abc")
        assert "📁 speaker_00" in malformed.text


def test_source_analysis_page_hides_pager_for_short_folder_list(demo_config, analysis_source):
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/source-analysis?source={analysis_source}")

    assert "Alt klasör sayfalama" not in page.text


def test_folder_pagination_windows_and_clamps_pages():
    """A wide page count keeps the ends reachable and collapses the middle."""
    per_page = ANALYSIS_FOLDERS_PER_PAGE
    pager = _folder_pagination("src-1", "alice", 5, 40 * per_page)

    assert pager["page"] == 5
    assert pager["totalPages"] == 40
    assert [(entry["kind"], entry.get("label")) for entry in pager["entries"]] == [
        ("page", "1"),
        ("ellipsis", None),
        ("page", "3"),
        ("page", "4"),
        ("page", "5"),
        ("page", "6"),
        ("page", "7"),
        ("ellipsis", None),
        ("page", "40"),
    ]
    assert "page=4" in pager["prevHref"]
    assert "path=alice" in pager["prevHref"]
    assert "page=6" in pager["nextHref"]

    clamped = _folder_pagination("src-1", "alice", 99, 40 * per_page)
    assert clamped["page"] == 40
    assert clamped["nextHref"] == ""
    assert "page=39" in clamped["prevHref"]
