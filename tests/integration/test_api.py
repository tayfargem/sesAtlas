from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from speaker_recognition import __version__
from speaker_recognition.api.app import create_app
from speaker_recognition.stt import STTResult, TranscriptionService, TranscriptSegment


class StubSTTEngine:
    def transcribe(self, audio, *, return_timestamps=True):
        assert return_timestamps is True
        assert audio.is_file()
        return STTResult(
            text="Deneme metni.",
            segments=[TranscriptSegment(0.0, 0.5, "Deneme metni.")],
            processing_time_seconds=0.01,
            model_name="stub-tr",
        )


def test_health_ready_and_routes(demo_config, tone_factory):
    path = tone_factory("a.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        files = [("audio_files", ("a.wav", path.read_bytes(), "audio/wav"))]
        response = client.post("/v1/enrollment", data={"speaker_id": "A"}, files=files)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "ENROLLED"
        assert response.json()["referenceCount"] == 1
        assert response.json()["speechDurationSeconds"] == 0.5
        response = client.post(
            "/v1/identify",
            data={"metric": "hybrid"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        assert response.json()["identity"] == "A"
        assert response.json()["metric"] == "hybrid"
        assert response.json()["candidatePoolSize"] == 1
        assert "referenceEvidence" in response.json()
        response = client.post(
            "/v1/identify",
            data={"all_metrics": "true"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        metric_results = response.json()["results"]
        assert [item["metric"] for item in metric_results] == [
            "hybrid",
            "cosine",
            "l2",
            "hamming",
        ]
        assert all(item["identity"] == "A" for item in metric_results)
        assert client.get("/v1/speakers").json()["speakers"][0]["externalId"] == "A"
        response = client.post(
            "/v1/process",
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200
        assert response.json()["processing"]["embeddingModel"] == "fake_deterministic"
        assert response.json()["emotion"]["emotionModel"] == "fake_emotion_deterministic"


def test_enrollment_hard_filtering_skips_short_records_with_warnings(demo_config, tone_factory):
    demo_config.enrollment.hard_filtering = True
    demo_config.enrollment.hard_filter_min_seconds = 1.0
    demo_config.enrollment.hard_filter_tail_seconds = 1.0
    app = create_app(demo_config)
    with TestClient(app) as client:
        short = tone_factory("short.wav", 300, duration=0.5)
        long = tone_factory("long.wav", 440, duration=3.0)
        files = [
            ("audio_files", (short.name, short.read_bytes(), "audio/wav")),
            ("audio_files", (long.name, long.read_bytes(), "audio/wav")),
        ]
        response = client.post("/v1/enrollment", data={"speaker_id": "A"}, files=files)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "ENROLLED"
        assert payload["referenceCount"] == 1
        assert payload["speechDurationSeconds"] == pytest.approx(1.0)
        assert any("below the minimum" in warning for warning in payload["warnings"]), payload[
            "warnings"
        ]


def test_enrollment_recording_registers_diarized_personas(demo_config, tone_factory):
    demo_config.diarization.enabled = True
    demo_config.diarization.provider = "fake"
    demo_config.enrollment.register_recordings_split = True
    demo_config.enrollment.registration_split_analysis = "full"
    demo_config.enrollment.registration_min_persona_speech_seconds = 0.1
    demo_config.enrollment.min_reference_speech_seconds = 0.1
    app = create_app(demo_config)
    with TestClient(app) as client:
        recording = tone_factory("544111.wav", 300, duration=6.0)
        response = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "544111"},
            files={"audio_file": ("544111.wav", recording.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["recordingId"] == "544111"
        assert payload["splitApplied"] is True
        assert payload["detectedSpeakerCount"] == 2
        assert [item["speakerId"] for item in payload["personas"]] == [
            "544111_s1",
            "544111_s2",
        ]
        assert all(item["status"] == "ENROLLED" for item in payload["personas"])
        speaker_ids = {item["externalId"] for item in client.get("/v1/speakers").json()["speakers"]}
        assert {"544111_s1", "544111_s2"} <= speaker_ids
        # re-running the same recording reuses the same persona ids
        again = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "544111"},
            files={"audio_file": ("544111b.wav", recording.read_bytes(), "audio/wav")},
        )
        assert again.status_code == 200, again.text
        assert [item["speakerId"] for item in again.json()["personas"]] == [
            "544111_s1",
            "544111_s2",
        ]


def test_enrollment_recording_without_split_uses_plain_id(demo_config, tone_factory):
    demo_config.diarization.enabled = True
    demo_config.diarization.provider = "fake"
    demo_config.enrollment.register_recordings_split = False
    demo_config.enrollment.registration_min_persona_speech_seconds = 0.1
    demo_config.enrollment.min_reference_speech_seconds = 0.1
    app = create_app(demo_config)
    with TestClient(app) as client:
        recording = tone_factory("plain.wav", 300, duration=6.0)
        response = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "PLAIN"},
            files={"audio_file": ("plain.wav", recording.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["splitApplied"] is False
        assert [item["speakerId"] for item in payload["personas"]] == ["PLAIN"]


def test_speaker_duplicates_detect_and_auto_merge(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    app = create_app(demo_config)

    def enroll(speaker_id: str, wav) -> None:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": speaker_id, "display_name": speaker_id},
            files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 200, response.text

    with TestClient(app) as client:
        same_a = tone_factory("dup-a.wav", 300, duration=1.0)
        same_b = tone_factory("dup-b.wav", 300, duration=1.0)
        other = tone_factory("other.wav", 990, duration=1.0)
        enroll("DUP_A", same_a)
        enroll("DUP_B", same_b)
        enroll("SOLO", other)

        detected = client.get("/v1/speakers/duplicates")
        assert detected.status_code == 200, detected.text
        payload = detected.json()
        assert payload["enabled"] is True
        assert payload["catalogSize"] == 3
        assert payload["metric"] == "cosine"  # auto -> search.metric
        assert len(payload["autoMergeCandidates"]) == 1
        cluster = payload["autoMergeCandidates"][0]
        assert cluster["memberIds"] == ["DUP_A", "DUP_B"]
        assert cluster["canonicalId"] == "DUP_A"  # tied references -> lexicographic
        assert cluster["componentScore"] >= 0.95
        assert cluster["scores"][0]["score"] >= 0.95

        merged = client.post("/v1/speakers/duplicates/auto-merge", json={})
        assert merged.status_code == 200, merged.text
        merged_body = merged.json()
        assert merged_body["status"] == "MERGED"
        assert merged_body["clusterCount"] == 1
        merged_cluster = merged_body["mergedClusters"][0]
        assert merged_cluster["canonicalId"] == "DUP_A"
        assert merged_cluster["mergedIds"] == ["DUP_B"]
        # identical enrollment audio is de-duplicated, not duplicated, on merge
        assert merged_cluster["droppedDuplicateCount"] == 1

        active = client.get("/v1/speakers").json()["speakers"]
        assert {item["externalId"] for item in active} == {"DUP_A", "SOLO"}
        remaining_refs = client.get("/v1/speakers/DUP_A/references").json()["references"]
        assert len(remaining_refs) == 1
        assert not client.get("/v1/speakers/duplicates").json()["autoMergeCandidates"]

        filtered = client.post(
            "/v1/speakers/duplicates/auto-merge", json={"canonicalIds": ["NOPE"]}
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["status"] == "NO_DUPLICATES"


def test_speaker_duplicates_disabled_when_dedup_toggled_off(demo_config, tone_factory):
    demo_config.speaker_management.dedup_enabled = False
    app = create_app(demo_config)
    with TestClient(app) as client:
        payload = client.get("/v1/speakers/duplicates").json()
        assert payload["enabled"] is False
        assert payload["autoMergeCandidates"] == []
        assert payload["suggestions"] == []
        assert client.post("/v1/speakers/duplicates/auto-merge", json={}).status_code == 503


def test_coherence_report_is_shared_across_checks(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    app = create_app(demo_config)
    with TestClient(app) as client:
        same = tone_factory("coh-a.wav", 300, duration=1.0)
        other = tone_factory("coh-b.wav", 990, duration=1.0)
        for speaker_id, wav in (("A", same), ("B", other)):
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id, "display_name": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        report = client.get("/v1/coherence")
        assert report.status_code == 200, report.text
        payload = report.json()
        assert payload["catalogSize"] == 2
        assert set(payload["checks"]) == {"config", "duplicates", "thinSpeakers", "coverage"}

        config_check = payload["checks"]["config"]
        assert config_check["count"] == 0
        assert config_check["speakerIds"] == []
        assert payload["checks"]["duplicates"]["enabled"] is True
        assert payload["checks"]["duplicates"]["catalogSize"] == 2
        assert payload["checks"]["coverage"]["perModelSpeakerCounts"]
        assert "thinSpeakers" in payload["checks"]

        # subset selection keeps an expensive search check out of the response
        cheap = client.get("/v1/coherence?checks=config,coverage").json()
        assert set(cheap["checks"]) == {"config", "coverage"}
        assert "duplicates" not in cheap["checks"]

        bad = client.get("/v1/coherence?checks=not-a-check")
        assert bad.status_code == 422

    # /v1/speakers/config-status reuses the shared fingerprint helpers
    with TestClient(create_app(demo_config)) as fresh:
        status = fresh.get("/v1/speakers/config-status")
        assert status.status_code == 200
        body = status.json()
        assert body["mismatchedSpeakerCount"] == 0
        assert body["mismatchedSpeakerIds"] == []


def test_coherence_duplicates_issue_after_merge_action(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    app = create_app(demo_config)
    with TestClient(app) as client:
        same_a = tone_factory("coh-dup-a.wav", 300, duration=1.0)
        same_b = tone_factory("coh-dup-b.wav", 300, duration=1.0)
        for speaker_id, wav in (("DUP_1", same_a), ("DUP_2", same_b)):
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id, "display_name": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        payload = client.get("/v1/coherence?checks=duplicates").json()
        cluster = [i for i in payload["issues"] if i["kind"] == "DUPLICATE_CLUSTER"]
        assert len(cluster) == 1
        assert set(cluster[0]["speakerIds"]) == {"DUP_1", "DUP_2"}
        assert cluster[0]["action"] == "merge"
        assert payload["status"] == "ISSUES"


def test_speaker_catalog_rename_delete_restore_and_references(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    first = tone_factory("cat-a1.wav", 300)
    second = tone_factory("cat-a2.wav", 420)
    app = create_app(demo_config)

    with TestClient(app) as client:
        for wav in (first, second):
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": "CAT_A", "display_name": "Katalog Kişisi"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text

        references = client.get("/v1/speakers/CAT_A/references").json()["references"]
        assert len(references) == 2

        renamed = client.patch("/v1/speakers/CAT_A", json={"displayName": "Yeni Ad"})
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["speaker"]["displayName"] == "Yeni Ad"
        assert client.get("/v1/speakers").json()["speakers"][0]["displayName"] == "Yeni Ad"
        assert client.patch("/v1/speakers/CAT_A", json={}).status_code == 422
        assert client.patch("/v1/speakers/NOPE", json={"displayName": "x"}).status_code == 404

        reference_id = references[0]["id"]
        removed = client.delete(f"/v1/speakers/CAT_A/references/{reference_id}")
        assert removed.status_code == 200, removed.text
        remaining = client.get("/v1/speakers/CAT_A/references").json()["references"]
        assert all(item["id"] != reference_id for item in remaining)
        assert any(item["active"] for item in remaining)
        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("x.wav", second.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "CAT_A"

        deleted = client.delete("/v1/speakers/CAT_A")
        assert deleted.status_code == 204
        assert client.get("/v1/speakers").json()["speakers"] == []
        hidden = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        assert [item["externalId"] for item in hidden] == ["CAT_A"]
        assert hidden[0]["active"] == 0
        assert client.delete("/v1/speakers/CAT_A").status_code == 404

        restored = client.post("/v1/speakers/CAT_A/restore")
        assert restored.status_code == 204, restored.text
        assert client.get("/v1/speakers").json()["speakers"][0]["externalId"] == "CAT_A"
        assert client.post("/v1/speakers/CAT_A/restore").status_code == 404


def test_configuration_ui_and_validation(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Analiz araçları" in response.text
        assert "Benzerlik puanı" in response.text
        assert "olasılık değildir" in response.text
        assert "Konuşmayı Metne Çevir" in response.text
        assert 'id="workForm"' in response.text
        # 0.28.0: the single workspace page serves every legacy route; the
        # "Konuşmacı kaydet" action links to its register tab.
        assert 'href="/ui/workspace?tab=register"' in response.text
        assert "Konuşmacı kaydet" in response.text
        assert "çalışma alanındadır" in response.text
        assert "her görevin tek akışı vardır" in response.text
        assert response.text.count('id="status"') == 1
        assert 'id="ds-status"' in response.text
        assert 'data-libtab="sources"' in response.text
        assert 'data-libtab="analysis"' in response.text
        assert "window.sesatlasWorkspace" in response.text
        # 0.29.0: multi-speaker results expose save/match/merge actions.
        assert "Kataloğa kaydet" in response.text
        assert "Birleştir…" in response.text
        assert "Eşleşme ara" in response.text
        assert "/v1/process/enroll" in response.text
        tools_css = client.get("/ui/tools.css")
        assert tools_css.status_code == 200
        assert ".speaker-actions" in tools_css.text
        assert 'href="/ui/workspace.css"' in response.text
        assert "Çalışma Alanı" in client.get("/ui/theme.js").text
        assert 'href="/ui/theme.css"' in response.text
        assert 'src="/ui/theme.js"' in response.text
        assert client.get("/ui/theme.css").headers["content-type"].startswith("text/css")
        theme_css = client.get("/ui/theme.css").text
        assert "--surface-input" in theme_css
        assert ':root[data-theme="light"]' in theme_css
        assert "focus-visible" in theme_css
        assert "@media(max-width:600px)" in theme_css
        theme_js = client.get("/ui/theme.js").text
        assert "prefers-color-scheme" in theme_js
        assert "app-footer" in theme_js
        assert "Backend sürümleri" in theme_js
        assert "/v1/version" in theme_js
        assert 'src="/ui/logo"' in theme_js
        # 0.28.0: navigation is Çalışma Alanı / Dashboard / Sistem / Ayarlar and
        # the brand links to the workspace (old pages are 307 redirects).
        assert "Çalışma Alanı" in theme_js
        assert "Dashboard" in theme_js
        assert "Sistem" in theme_js
        assert "Ayarlar" in theme_js
        assert "'/ui/workspace'" in theme_js
        assert "'/ui/dashboard'" in theme_js
        assert "'/ui/architecture'" in theme_js
        assert "'/ui/settings'" in theme_js
        assert "'/ui/tools'" not in theme_js
        assert "'/ui/library'" not in theme_js
        assert 'href="/ui/workspace"' in theme_js
        logo = client.get("/ui/logo")
        assert logo.status_code == 200
        assert logo.headers["content-type"] == "image/jpeg"
        assert logo.content.startswith(b"\xff\xd8\xff")

        # 0.28.0: every legacy page is a 307 redirect into the workspace page.
        legacy_redirects = {
            "/": "/ui/workspace",
            "/ui": "/ui/workspace",
            "/ui/tools": "/ui/workspace?tab=analysis",
            "/ui/speakers": "/ui/workspace?tab=catalog",
            "/ui/data": "/ui/workspace?tab=sources",
            "/ui/library": "/ui/workspace?tab=register",
        }
        for url, target in legacy_redirects.items():
            redirected = client.get(url, follow_redirects=False)
            assert redirected.status_code == 307, url
            assert redirected.headers["location"] == target, url
        redirected = client.get("/ui/library?tab=catalog", follow_redirects=False)
        assert redirected.headers["location"] == "/ui/workspace?tab=catalog"
        redirected = client.get("/ui/library?tab=register&source=abc123", follow_redirects=False)
        assert redirected.headers["location"] == "/ui/workspace?tab=register&source=abc123"
        redirected = client.get("/ui/library?tab=coherence", follow_redirects=False)
        assert redirected.headers["location"] == "/ui/workspace?tab=coherence"
        redirected = client.get("/ui/library?tab=bogus", follow_redirects=False)
        assert redirected.headers["location"] == "/ui/workspace?tab=register"

        library = client.get("/ui/library")
        assert library.status_code == 200
        assert "Kütüphane" in library.text
        assert "Konuşmacı Kaydet" in library.text
        assert "Toplu Kayıt" in library.text
        # The third record mode used to be labelled "Kayıt Kaydet", which read as
        # a duplicate of "Konuşmacı Kaydet"; it now names what it actually does.
        assert "Çok Konuşmacılı Kayıt" in library.text
        assert "Kayıt Kaydet" not in library.text
        assert "Kullanıcı klasörleri" in library.text
        assert "Kayıtlı veri kaynağı" in library.text
        assert "Toplam konuşma 20 saniye–5 dakika" in library.text
        assert 'id="en-folderPicker"' in library.text
        assert 'id="en-batchSpeakers"' in library.text
        assert "Konuşmacı Kataloğu" in library.text
        assert "Bütünlük" in library.text
        assert 'data-libtab="register"' in library.text
        assert 'data-libtab="catalog"' in library.text
        assert 'data-libtab="coherence"' in library.text

        # 0.21.0: searchable speaker picker, pre-flight summary and richer file list.
        assert 'id="en-speakerFilter" type="search" class="filter-input"' in library.text
        assert 'id="en-speakerAll"' in library.text
        assert 'id="en-speakerNone"' in library.text
        assert 'id="en-speakerCount"' in library.text
        assert 'id="en-batchSpeakers" class="choices" aria-live="polite"' in library.text
        assert 'id="en-gsmFilter"' in library.text
        assert 'id="en-gsmCount"' in library.text
        assert 'id="en-bulkPreview" class="bulk-preview" hidden' in library.text
        assert 'id="en-fileSummary"' in library.text
        assert "function renderBulkPreview" in library.text
        assert "function confirmBulk" in library.text
        assert "Envanter taranıyor" in library.text
        assert "Yeniden dene" in library.text
        assert "data-remove-file" in library.text
        assert "desteklenmeyen dosya atlandı" in library.text
        assert "Listeden seç modunda en az bir kişi seçin." in library.text
        assert "selectedOptions" not in library.text

        # 0.23.0: shared stylesheet, no inline page CSS, tightened copy.
        tools_page = client.get("/ui/tools").text
        assert "<style>" not in library.text
        assert '<link rel="stylesheet" href="/ui/base.css">' in library.text
        assert '<link rel="stylesheet" href="/ui/library.css">' in library.text
        assert "<style>" not in tools_page
        assert '<link rel="stylesheet" href="/ui/base.css">' in tools_page
        assert '<link rel="stylesheet" href="/ui/tools.css">' in tools_page
        for path in ("/ui/base.css", "/ui/library.css", "/ui/tools.css"):
            sheet = client.get(path)
            assert sheet.status_code == 200, path
            assert sheet.headers["content-type"].startswith("text/css"), path
        base_sheet = client.get("/ui/base.css").text
        assert ".shell {" in base_sheet
        assert ".drop {" in base_sheet
        assert ".quickbar" not in base_sheet
        assert ".bulk-preview" in client.get("/ui/library.css").text
        assert ".score-ring" in client.get("/ui/tools.css").text
        # Redundant navigation copy removed: the header nav now links Çalışma Alanı.
        assert "Kütüphane → Kayıt" not in tools_page
        assert 'class="quickbar"' not in tools_page
        assert "katalog ve bütünlük denetimi tek ekranda" in library.text
        # Deep links to an unknown/disabled source now say so instead of failing silently.
        assert "veri kaynağı bulunamadı veya etkin değil" in library.text

        # 0.17.0: per-operation record-filter quick settings in the Kayıt tab.
        assert 'id="en-quickSettings"' in library.text
        assert "Hızlı ayarlar" in library.text
        assert 'id="en-hardFilter"' in library.text
        assert 'id="en-hardMin" type="number" min="1" step="1" value="120"' in library.text
        assert 'id="en-hardTail" type="number" min="1" step="1" value="60"' in library.text
        assert "async function saveQuickSettings" in library.text
        assert "/v1/config/save" in library.text

        # 0.18.0-0.20.0: job controls live in the global header strip (theme.js);
        # the panel only mirrors progress and points at the strip.
        assert "Duraklat/Devam/Durdur kontrolleri sayfa başındaki iş şeridindedir" in library.text
        assert 'data-jobact="pause"' not in library.text

        # 0.19.0: quick settings are global, locked while busy, and announce status.
        assert 'id="en-quickStatus" class="hint" role="status" aria-live="polite"' in library.text
        assert "tüm kayıt türlerinde geçerli bir uygulama ayarıdır" in library.text
        assert "kayıtlı değerler geri yüklendi" in library.text
        theme_js = client.get("/ui/theme.js")
        assert theme_js.status_code == 200
        assert "Dosyalar yükleniyor" in theme_js.text
        assert "Konuşmacı kaydediliyor" in theme_js.text
        assert "job-phase" in theme_js.text
        # 0.20.0: global job strip with phase labels and gated controls.
        assert "appJobStrip" in theme_js.text
        assert "app-job-actions" in theme_js.text
        assert 'data-jobact="pause"' in theme_js.text
        assert 'data-jobact="resume"' in theme_js.text
        assert 'data-jobact="stop"' in theme_js.text
        assert "job.controllable" in theme_js.text
        assert "yükleme bitince kontroller açılır" in theme_js.text
        theme_css = client.get("/ui/theme.css")
        assert theme_css.status_code == 200
        assert ".app-job" in theme_css.text

        # 0.22.0: real tab semantics, keyboard file drop, live regions and focus.
        assert 'id="libtab-register" aria-controls="panel-register"' in library.text
        assert 'aria-controls="panel-register" aria-selected="true" tabindex="0"' in library.text
        assert 'role="tabpanel" aria-labelledby="libtab-register"' in library.text
        assert 'id="en-mode-enroll" aria-controls="en-workFormPanel"' in library.text
        assert 'aria-selected="false" tabindex="-1" data-en-mode="bulk"' in library.text
        # The inner enrollment panel is no longer a nested tabpanel (a11y sweep).
        assert 'id="en-workFormPanel"' in library.text
        assert '<div role="tabpanel" id="en-workFormPanel"' not in library.text
        assert 'class="drop" for="en-audioFiles" role="button" tabindex="0"' in library.text
        assert 'id="en-message" class="message" role="alert" tabindex="-1"' in library.text
        assert 'id="en-announce" class="sr-only" role="status"' in library.text
        assert 'class="card result" aria-live="off"' in library.text
        assert '<div id="en-result" tabindex="-1">' in library.text
        assert "window.sesatlasTabs($('en-modes')" in library.text
        assert "window.sesatlasDropKeys($('en-drop')" in library.text
        assert "$('en-result').focus()" in library.text

        tools = client.get("/ui/tools")
        assert tools.status_code == 200
        assert 'id="mode-identify" aria-controls="workFormPanel"' in tools.text
        assert 'aria-selected="false" tabindex="-1" data-mode="verify"' in tools.text
        assert 'id="workFormPanel" aria-labelledby="mode-identify"' in tools.text
        assert 'class="drop" for="audioFiles" role="button" tabindex="0"' in tools.text
        assert 'id="message" class="message" role="alert" tabindex="-1"' in tools.text
        assert 'id="announce" class="sr-only" role="status"' in tools.text
        assert 'class="card result" aria-live="off"' in tools.text
        assert "window.sesatlasTabs(document.querySelector('#panel-analysis .modes')" in tools.text
        assert "window.sesatlasDropKeys($('drop')" in tools.text
        # 0.25.0: source-first flow — pick the sound input, then the operation.
        assert "1 · Ses kaynağı" in tools.text
        assert "2 · İşlem" in tools.text
        assert '<div class="sources" role="radiogroup" aria-label="Ses kaynağı">' in tools.text
        assert (
            'id="source-upload" type="radio" name="sourceKind" value="upload" checked' in tools.text
        )
        assert 'id="source-folder" type="radio" name="sourceKind" value="folder"' in tools.text
        assert 'id="source-source" type="radio" name="sourceKind" value="source"' in tools.text
        assert 'id="source-library" type="radio" name="sourceKind" value="library"' in tools.text
        assert "webkitdirectory directory multiple" in tools.text
        assert "/v1/library/recordings" in tools.text
        assert "Referans ses saklama kapalı" in tools.text
        assert 'class="card batch-results" id="batchResults" hidden' in tools.text
        assert 'id="exportCsv" class="csv-export"' in tools.text
        assert "/v1/analysis/batch" in tools.text
        # 0.27.0: source/library batch kinds call the unified /v1/analysis/batch
        # (JSON body) instead of the legacy data-source/library aliases.
        assert "/process-batch" not in tools.text
        assert "/v1/library/process" not in tools.text
        assert "CSV olarak dışa aktar" in tools.text
        # 0.22.0: inline validation messages were never displayed (missing .error rule).
        assert ".message.error,.message.info{display:block}" in theme_css.text

        # 0.23.1: the tab/drop helpers moved out of the deferred theme.js into a
        # synchronous /ui/shared.js so page wiring always finds them at parse
        # time. Every page that loads theme.js must load shared.js first.
        shared_marker = '<script src="/ui/shared.js"></script>'
        theme_marker = '<script defer src="/ui/theme.js"></script>'
        for page_path in (
            "/ui/workspace",
            "/ui/settings",
            "/ui/architecture",
            "/ui/dashboard",
            "/ui/benchmark-details",
        ):
            page_text = client.get(page_path).text
            assert shared_marker in page_text, page_path
            assert theme_marker in page_text, page_path
            assert page_text.index(shared_marker) < page_text.index(theme_marker), (
                f"{page_path}: shared.js must load before deferred theme.js"
            )
        shared_js = client.get("/ui/shared.js")
        assert shared_js.status_code == 200
        assert shared_js.headers["content-type"].startswith("application/javascript")
        assert "window.sesatlasTabs=function" in shared_js.text
        assert "window.sesatlasDropKeys=function" in shared_js.text
        # Guards removed: wiring now runs unconditionally because shared.js is
        # guaranteed to be present before the page script executes.
        assert "if(window.sesatlasTabs)" not in library.text
        assert "if(window.sesatlasDropKeys)" not in library.text
        assert "if(window.sesatlasTabs)" not in tools.text
        assert "if(window.sesatlasDropKeys)" not in tools.text
        # theme.js no longer redefines the helpers its copy shipped before.
        assert "window.sesatlasTabs=" not in client.get("/ui/theme.js").text

        legacy = client.get("/ui/speakers")
        assert legacy.status_code == 200
        assert "Konuşmacı Kataloğu" in legacy.text
        assert (
            client.post(
                "/v1/transcribe",
                files={"audio_file": ("a.wav", b"audio", "audio/wav")},
            ).status_code
            == 503
        )

        version = client.get("/v1/version")
        assert version.status_code == 200
        assert version.json()["application"] == __version__
        assert version.json()["algorithms"]["matching"] == "0.2.0"
        assert version.json()["runtime"]["embedding"] == "fake_deterministic"
        assert version.json()["runtime"]["transcription"] == "disabled"
        assert version.json()["resources"]["cpuBudget"] >= 1
        assert version.json()["resources"]["threadBudget"] >= 1
        assert version.json()["resources"]["memoryBudgetMb"] >= 0

        response = client.get("/ui/architecture")
        assert response.status_code == 200
        assert "Sistem Mimarisi" in response.text
        assert "8 kHz" in response.text

        response = client.get("/ui/dashboard")
        assert response.status_code == 200
        assert "Benchmark Dashboard" in response.text
        assert client.get("/v1/benchmarks").json()["runs"] == []
        assert "Yeni kimlik tanıma testi" in response.text

        response = client.get("/ui/data")
        assert response.status_code == 200
        assert "Veri Kaynakları" in response.text

        response = client.get("/ui/settings")
        assert response.status_code == 200
        assert "Model ve ses işleme yapılandırmasını yönetin." in response.text
        assert "enrollment.gsm_use_channel_sides" in response.text
        assert "enrollment.gsm_extract_roles" in response.text
        assert "group.fields.filter(spec=>Array.isArray(spec)" in response.text
        assert "input.dataset.path||''" in response.text
        # Settings search: filter-as-you-type over labels, paths and help text.
        assert '<input id="search" type="search"' in response.text

        response = client.get("/v1/config")
        assert response.status_code == 200
        payload = response.json()["config"]
        assert payload["embedding"]["provider"] == "fake"

        response = client.post("/v1/config/validate", json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "VALID"

        payload["diarization"]["min_speakers"] = 5
        payload["diarization"]["max_speakers"] = 2
        response = client.post("/v1/config/validate", json=payload)
        assert response.status_code == 422

        # Regression: the settings UI once sent a stray top-level "H" key
        # (missing comma in the groups literal); strict validation must keep
        # rejecting it while a clean round-trip stays valid.
        fresh = client.get("/v1/config").json()["config"]
        stray = dict(fresh, H="")
        response = client.post("/v1/config/validate", json=stray)
        assert response.status_code == 422
        assert any(error.get("loc") == ["H"] for error in response.json()["detail"])


def test_transcription_endpoint_returns_and_persists_result(demo_config, tone_factory, tmp_path):
    audio = tone_factory("stt.wav", 220)
    app = create_app(demo_config)
    app.state.service_state.get().transcription = TranscriptionService(
        StubSTTEngine(), tmp_path / "transcripts"
    )

    with TestClient(app) as client:
        response = client.post(
            "/v1/transcribe",
            files={"audio_file": ("stt.wav", audio.read_bytes(), "audio/wav")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["transcript"]["text"] == "Deneme metni."
    assert payload["transcript"]["modelName"] == "stub-tr"
    transcripts = list((tmp_path / "transcripts").glob("*/*/transcript.txt"))
    assert len(transcripts) == 1
    assert transcripts[0].read_text(encoding="utf-8") == "Deneme metni.\n"


def test_save_configuration_applies_to_session_and_persists(monkeypatch, tmp_path, demo_config):
    monkeypatch.chdir(tmp_path)
    app = create_app(demo_config)
    with TestClient(app) as client:
        payload = client.get("/v1/config").json()["config"]
        payload["audio"]["max_duration_seconds"] = 900
        response = client.post("/v1/config/save", json=payload)

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "SAVED_AND_APPLIED"
        assert client.get("/v1/config").json()["config"]["audio"]["max_duration_seconds"] == 900
        assert (tmp_path / ".gui-local.json").is_file()


def test_benchmark_reports_job_during_slow_model_load(demo_config, monkeypatch):
    import sys
    import threading
    import time

    from speaker_recognition.api import app as fastapi_instance  # noqa: F401

    api_app_module = sys.modules["speaker_recognition.api.app"]

    real_create_services = api_app_module.create_services

    def slow_create_services(*args, **kwargs):
        time.sleep(0.5)
        return real_create_services(*args, **kwargs)

    monkeypatch.setattr(api_app_module, "create_services", slow_create_services)
    app = create_app(demo_config)
    seen: list[dict] = []
    stop = threading.Event()

    def poller():
        client = TestClient(app)
        while not stop.is_set():
            try:
                snapshot = client.get("/v1/jobs/active").json()
            except Exception:
                continue
            if snapshot.get("active"):
                seen.append(snapshot)
            time.sleep(0.05)

    watcher = threading.Thread(target=poller, daemon=True)
    watcher.start()
    with TestClient(app) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {"testRuns": 4, "warmupRuns": 0},
            },
        )
        assert response.status_code == 200, response.text
        time.sleep(0.2)
        stop.set()
        watcher.join(timeout=2)
        assert client.get("/v1/jobs/active").json() == {"active": False}

    assert seen, "job was not visible while services were loading"
    assert all(item["kind"] == "benchmark" for item in seen)
    assert any(item["currentFile"] for item in seen)


def test_job_pause_resume_stop_controls(demo_config):
    from speaker_recognition.api.jobs import JobBusyError, JobCancelledError

    app = create_app(demo_config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        handle = manager.begin("enroll", 20, "hazırlanıyor", phase="enroll", controllable=True)
        assert client.get("/v1/jobs/active").json()["state"] == "running"

        paused = client.post("/v1/jobs/pause")
        assert paused.status_code == 200, paused.text
        assert paused.json()["state"] == "paused"
        assert paused.json()["paused"] is True
        assert paused.json()["phase"] == "enroll"
        assert paused.json()["controllable"] is True
        assert client.get("/v1/jobs/active").json()["paused"] is True
        # A paused slot is still busy and pausing twice is a conflict.
        with pytest.raises(JobBusyError):
            manager.begin("benchmark", 1)
        assert client.post("/v1/jobs/pause").status_code == 409

        resumed = client.post("/v1/jobs/resume")
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["state"] == "running"
        assert client.post("/v1/jobs/resume").status_code == 409

        stopped = client.post("/v1/jobs/stop")
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["state"] == "cancelled"
        with pytest.raises(JobCancelledError):
            handle.checkpoint()

        manager.finish()
        assert client.get("/v1/jobs/active").json() == {"active": False}
        for action in ("pause", "resume", "stop"):
            assert client.post(f"/v1/jobs/{action}").status_code == 409


def test_job_cancelled_error_maps_to_409(demo_config):
    from fastapi import FastAPI

    from speaker_recognition.api.exception_handlers import register_handlers
    from speaker_recognition.api.jobs import JobCancelledError

    probe = FastAPI()
    register_handlers(probe)

    @probe.post("/probe/cancel")
    def cancel() -> None:
        raise JobCancelledError("Job was stopped")

    with TestClient(probe) as client:
        response = client.post("/probe/cancel")
    assert response.status_code == 409
    assert response.json() == {"error": "JOB_CANCELLED", "detail": "Job was stopped"}


def test_batch_enrollment_reports_upload_then_enroll_phase(demo_config, tone_factory, monkeypatch):
    import sys
    import threading
    import time

    from speaker_recognition.api import helpers as api_helpers

    api_app_module = sys.modules["speaker_recognition.api.app"]
    real_destination = api_helpers.batch_upload_destination
    real_enroll_batch = api_app_module.enroll_batch

    def slow_destination(*args, **kwargs):
        time.sleep(0.08)
        return real_destination(*args, **kwargs)

    def slow_enroll_batch(*args, **kwargs):
        time.sleep(0.3)
        return real_enroll_batch(*args, **kwargs)

    monkeypatch.setattr(api_helpers, "batch_upload_destination", slow_destination)
    monkeypatch.setattr(api_app_module, "enroll_batch", slow_enroll_batch)

    first = tone_factory("first.wav", 300)
    second = tone_factory("second.wav", 600)
    app = create_app(demo_config)
    seen: list[dict] = []
    stop = threading.Event()

    def poller():
        client = TestClient(app)
        while not stop.is_set():
            try:
                snapshot = client.get("/v1/jobs/active").json()
            except Exception:
                continue
            if snapshot.get("active"):
                seen.append(snapshot)
            time.sleep(0.05)

    watcher = threading.Thread(target=poller, daemon=True)
    watcher.start()
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "directory",
                "relative_paths": ["CUSTOMER_001/first.wav", "CUSTOMER_001/second.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("audio_files", ("second.wav", second.read_bytes(), "audio/wav")),
            ],
        )
    stop.set()
    watcher.join(timeout=2)

    assert response.status_code == 200, response.text
    phases = {snapshot["phase"] for snapshot in seen}
    assert "upload" in phases, seen
    assert "enroll" in phases, seen
    # The counted unit changes with the phase: 2 uploaded files, 1 enrolled speaker.
    assert {snapshot["total"] for snapshot in seen if snapshot["phase"] == "upload"} == {2}
    assert {snapshot["total"] for snapshot in seen if snapshot["phase"] == "enroll"} == {1}


def test_batch_enrollment_rejects_second_job_while_active(demo_config, tone_factory):
    audio = tone_factory("audio.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        app.state.job_manager.begin("enroll", 2, "meşgul")
        response = client.post(
            "/v1/enrollment/batch",
            data={"source_type": "directory", "relative_paths": ["CUSTOMER_001/a.wav"]},
            files=[("audio_files", ("a.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 409
        assert response.json()["error"] == "JOB_BUSY"


def test_builtin_smoke_endpoint_works_but_is_not_listed(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        assert all(item["path"] != "__builtin_smoke__" for item in datasets)

        response = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {
                    "metric": "cosine",
                    "similarityThreshold": 0.7,
                    "margin": 0.0,
                    "testRuns": 4,
                    "warmupRuns": 0,
                },
            },
        )

        assert response.status_code == 200, response.text
        assert response.json()["report"]["top1Accuracy"] > 0.4
        runs = client.get("/v1/benchmarks").json()["runs"]
        assert len(runs) == 1

        record = runs[0]
        report = record["report"]
        assert report["knownRows"] == 2
        assert report["unknownRows"] == 2
        assert "decisionReasons" in report
        assert report["catalog"]["modelKey"]
        detail = client.get(f"/v1/benchmarks/{record['id']}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["id"] == record["id"]
        assert client.get("/v1/benchmarks/does-not-exist").status_code == 404
        assert client.get("/v1/jobs/active").json() == {"active": False}

        version = client.get("/v1/version").json()
        devices = version["devices"]
        assert set(devices) == {
            "app",
            "embedding",
            "vad",
            "diarization",
            "emotion",
            "transcription",
        }
        assert devices["embedding"] in {"cpu", "cuda"}
        assert devices["transcription"] in {"cpu", "cuda", "disabled"}


def test_benchmark_dataset_list_hides_examples_and_builtin(tmp_path, demo_config, tone_factory):
    monkeypatched_root = tmp_path / "workspace"
    manifests = monkeypatched_root / "data" / "manifests"
    manifests.mkdir(parents=True)
    audio = tone_factory("gercek.wav", 300)
    (manifests / "gercek.csv").write_text(
        f"path,speaker_id,is_known\n{audio},K1,true\n", encoding="utf-8"
    )
    (manifests / "test.example.csv").write_text(
        f"path,speaker_id,is_known\n{audio},K2,true\n", encoding="utf-8"
    )
    import os

    original_cwd = os.getcwd()
    os.chdir(tmp_path / "workspace")
    try:
        app = create_app(demo_config)
        with TestClient(app) as client:
            datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        names = [item["name"] for item in datasets]
        assert "gercek" in names
        assert all(not name.endswith(".example") for name in names)
        assert all(item["path"] != "__builtin_smoke__" for item in datasets)
    finally:
        os.chdir(original_cwd)


def test_benchmark_run_history_delete_moves_record_to_trash(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {"testRuns": 4, "warmupRuns": 0},
            },
        )
        run_id = client.get("/v1/benchmarks").json()["runs"][0]["id"]

        deleted = client.delete(f"/v1/benchmarks/{run_id}")
        assert deleted.status_code == 204, deleted.text
        assert client.get("/v1/benchmarks").json()["runs"] == []
        trash_file = demo_config.benchmark.history_directory / "trash" / f"{run_id}.json"
        assert trash_file.is_file()
        assert client.delete(f"/v1/benchmarks/{run_id}").status_code == 404
        assert client.delete("/v1/benchmarks/not-a-valid-id").status_code == 404

        restored = client.post(f"/v1/benchmarks/{run_id}/undelete")
        assert restored.status_code == 204, restored.text
        assert not trash_file.exists()
        assert client.get("/v1/benchmarks").json()["runs"][0]["id"] == run_id
        assert client.post(f"/v1/benchmarks/{run_id}/undelete").status_code == 404
        assert client.post("/v1/benchmarks/nope/undelete").status_code == 404
        assert client.delete("/v1/benchmarks/not-a-valid-id").status_code == 404


def test_benchmark_runs_each_manifest_row_exactly_once(tmp_path, demo_config, tone_factory):
    rows = []
    for index, frequency in enumerate((300, 420, 520, 610, 700), start=1):
        wav = tone_factory(f"once-{index}.wav", frequency)
        rows.append(f"{wav},SPEAKER_{index},true")
    manifest = tmp_path / "bes-satir.csv"
    manifest.write_text("path,speaker_id,is_known\n" + "\n".join(rows) + "\n", encoding="utf-8")
    app = create_app(demo_config)

    with TestClient(app) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": str(manifest), "configuration": {"metric": "cosine"}},
        )

        assert response.status_code == 200, response.text
        report = response.json()["report"]
        assert report["files"] == 5
        assert report["knownRows"] == 5
        assert report["unknownRows"] == 0


def test_live_stream_accepts_8khz_pcm16_stereo_and_processes_channels(demo_config):
    app = create_app(demo_config)
    sample_rate = 8_000
    timeline = np.arange(sample_rate // 5, dtype=np.float32) / sample_rate
    left = (10_000 * np.sin(2 * np.pi * 300 * timeline)).astype("<i2")
    right = (10_000 * np.sin(2 * np.pi * 600 * timeline)).astype("<i2")
    interleaved = np.column_stack((left, right)).astype("<i2").tobytes()

    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream") as socket,
    ):
        ready = socket.receive_json()
        assert ready["format"] == {
            "encoding": "pcm_s16le",
            "sampleRate": 8000,
            "channels": 2,
            "channelLayout": ["speaker_0", "speaker_1"],
            "frameBytes": 4,
        }
        socket.send_bytes(interleaved)
        assert socket.receive_json()["type"] == "ack"
        socket.send_json({"type": "process"})
        result = socket.receive_json()

    assert result["type"] == "result"
    assert result["processing"]["sampleRate"] == 16000
    assert result["processing"]["channelMode"] == "split_channels"
    assert [item["speakerLabel"] for item in result["speakers"]] == [
        "CHANNEL_0",
        "CHANNEL_1",
    ]


def test_emotion_endpoint_and_opt_in_stream_events(demo_config, tone_factory):
    path = tone_factory("emotion.wav", 440)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/emotion",
            files={"audio_file": ("emotion.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        assert response.json()["tracks"][0]["summary"]["dominantSentiment"] in {
            "positive",
            "negative",
            "neutral",
            "uncertain",
        }

        samples = np.zeros((80_000, 2), dtype="<i2").tobytes()
        with client.websocket_connect("/v1/stream?emotion=true") as socket:
            ready = socket.receive_json()
            assert ready["emotion"]["enabled"] is True
            socket.send_bytes(samples)
            assert socket.receive_json()["type"] == "ack"
            event = socket.receive_json()
            assert event["type"] == "emotion"
            assert event["startSeconds"] == 0
            assert event["endSeconds"] == 10
            assert [track["speakerLabel"] for track in event["tracks"]] == [
                "CHANNEL_0",
                "CHANNEL_1",
            ]


def test_batch_enrollment_api_accepts_directory_and_manifest_uploads(demo_config, tone_factory):
    first = tone_factory("first.wav", 300)
    second = tone_factory("second.wav", 600)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "directory",
                "relative_paths": ["CUSTOMER_001/first.wav", "CUSTOMER_002/second.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("audio_files", ("second.wav", second.read_bytes(), "audio/wav")),
            ],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "COMPLETED"
        assert response.json()["enrolledCount"] == 2

        manifest = (
            "speaker_id,path,display_name\nCUSTOMER_003,audio/first.wav,Üçüncü Kullanıcı\n"
        ).encode()
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "manifest",
                "relative_paths": ["audio/first.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("manifest_file", ("batch.csv", manifest, "text/csv")),
            ],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "COMPLETED"
        assert response.json()["items"][0]["displayName"] == "Üçüncü Kullanıcı"
        assert len(client.get("/v1/speakers").json()["speakers"]) == 3


def test_batch_enrollment_api_rejects_path_traversal(demo_config, tone_factory):
    audio = tone_factory("audio.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={"source_type": "directory", "relative_paths": ["../escape.wav"]},
            files=[("audio_files", ("audio.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 422
        assert response.json()["error"] == "EnrollmentValidationError"


def test_registered_folder_is_shared_by_inventory_enrollment_benchmark_and_identify(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "shared-dataset"
    speaker = dataset / "SHARED_001"
    speaker.mkdir(parents=True)
    audio = tone_factory("shared.wav", 510)
    audio.replace(speaker / "query.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Shared", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert inventory["items"][0]["speakerId"] == "SHARED_001"
        assert inventory["items"][0]["files"] == ["SHARED_001/query.wav"]

        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "selected", "speakerIds": ["SHARED_001"]},
        )
        assert enrolled.status_code == 200, enrolled.text
        assert enrolled.json()["enrolledCount"] == 1

        datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        assert any(item["path"] == f"__source__:{added['id']}" for item in datasets)
        benchmark = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": f"__source__:{added['id']}",
                "configuration": {"metric": "cosine", "testRuns": 1, "warmupRuns": 0},
            },
        )
        assert benchmark.status_code == 200, benchmark.text
        assert benchmark.json()["report"]["top1Accuracy"] == 1.0

        identified = client.post(
            f"/v1/data-sources/{added['id']}/process",
            json={"operation": "identify", "relativePath": "SHARED_001/query.wav"},
        )
        assert identified.status_code == 200, identified.text
        assert all(item["identity"] == "SHARED_001" for item in identified.json()["results"])


def test_data_source_files_listing_and_audio_streaming(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "play-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    audio = tone_factory("first.wav", 510)
    audio_bytes = audio.read_bytes()
    audio.replace(speaker / "session-a.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Play", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        files = client.get(f"/v1/data-sources/{added['id']}/files").json()
        assert files["sourceType"] == "folder"
        assert files["items"] == [
            {"speakerId": "SPK_001", "fileCount": 1, "files": ["SPK_001/session-a.wav"]}
        ]

        stream = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "SPK_001/session-a.wav"},
        )
        assert stream.status_code == 200, stream.text
        assert stream.headers["content-type"].startswith("audio/wav")
        assert stream.content == audio_bytes

        traversal = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "../outside.wav"},
        )
        assert traversal.status_code == 422

        not_audio = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "SPK_001/session-a.wav.txt"},
        )
        assert not_audio.status_code == 422

        missing_source = client.get("/v1/data-sources/nope/files")
        assert missing_source.status_code == 404
        missing_audio = client.get("/v1/data-sources/nope/audio", params={"path": "x.wav"})
        assert missing_audio.status_code == 404


def test_analysis_batch_upload_reports_progress_and_per_file_results(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    import threading
    import time

    from speaker_recognition.api import inference_executor as executor_module

    monkeypatch.chdir(tmp_path)
    ok_a = tone_factory("batch-a.wav", 300)
    ok_b = tone_factory("batch-b.wav", 300)
    broken = b"this is definitely not audio data"
    app = create_app(demo_config)

    uploads = [
        ("ok-a.wav", ok_a.read_bytes(), "audio/wav"),
        ("ok-b.wav", ok_b.read_bytes(), "audio/wav"),
        ("broken.wav", broken, "audio/wav"),
    ]

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "BATCHA"},
            files=[("audio_files", ("ref.wav", ok_a.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        real_run = executor_module.run_operation

        def slow_run(*args, **kwargs):
            time.sleep(0.15)
            return real_run(*args, **kwargs)

        monkeypatch.setattr(executor_module, "run_operation", slow_run)
        seen: list[dict] = []
        stop = threading.Event()

        def poller():
            watcher = TestClient(app)
            while not stop.is_set():
                try:
                    snapshot = watcher.get("/v1/jobs/active").json()
                except Exception:
                    continue
                if snapshot.get("active"):
                    seen.append(snapshot)
                time.sleep(0.05)

        watcher = threading.Thread(target=poller, daemon=True)
        watcher.start()
        response = client.post(
            "/v1/analysis/batch",
            data={
                "operation": "identify",
                "relative_paths": ["ok-a.wav", "ok-b.wav", "broken.wav"],
            },
            files=[("audio_files", item) for item in uploads],
        )
        stop.set()
        watcher.join(timeout=3)
        assert response.status_code == 200, response.text
        assert client.get("/v1/jobs/active").json() == {"active": False}

    body = response.json()
    assert body["total"] == 3
    assert body["completed"] == 2
    assert body["failed"] == 1
    by_file = {item["file"]: item for item in body["results"]}
    assert set(by_file) == {"ok-a.wav", "ok-b.wav", "broken.wav"}
    assert by_file["ok-a.wav"]["status"] == "COMPLETED"
    assert by_file["ok-a.wav"]["identity"] == "BATCHA"
    assert by_file["broken.wav"]["status"] == "ERROR"
    assert by_file["broken.wav"]["error"]

    assert seen, "analysis batch job was not visible while running"
    assert all(item["kind"] == "analysis" for item in seen)
    assert any(item["phase"] == "analyze" for item in seen)


def test_analysis_batch_upload_validation(demo_config, tone_factory):
    audio = tone_factory("only.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        no_speaker = client.post(
            "/v1/analysis/batch",
            data={"operation": "verify", "relative_paths": ["only.wav"]},
            files=[("audio_files", ("only.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert no_speaker.status_code == 422

        misaligned = client.post(
            "/v1/analysis/batch",
            data={"operation": "identify"},
            files=[("audio_files", ("a.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert misaligned.status_code == 422


def test_analysis_batch_rejects_stringified_relative_paths(demo_config, tone_factory):
    """Browsers must send one relative_paths field per file; a single comma-joined
    value (what FormData.append(array, ...) produces) must not be accepted."""
    audio = tone_factory("a.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        joined = client.post(
            "/v1/analysis/batch",
            data={"operation": "identify", "relative_paths": ["a.wav,other.wav"]},
            files=[
                ("audio_files", ("a.wav", audio.read_bytes(), "audio/wav")),
                ("audio_files", ("other.wav", audio.read_bytes(), "audio/wav")),
            ],
        )
        assert joined.status_code == 422


def test_data_source_process_batch(monkeypatch, tmp_path, demo_config, tone_factory):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "batch-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    one = tone_factory("one.wav", 510)
    one_bytes = one.read_bytes()
    one.replace(speaker / "session-a.wav")
    tone_factory("two.wav", 510).replace(speaker / "session-b.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Batch", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SPK_001"},
            files=[("audio_files", ("session-a.wav", one_bytes, "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        batch = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={
                "operation": "identify",
                "paths": ["SPK_001/session-a.wav", "SPK_001/session-b.wav"],
            },
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["total"] == 2
        assert body["completed"] == 2
        assert body["failed"] == 0
        assert {item["file"] for item in body["results"]} == {
            "SPK_001/session-a.wav",
            "SPK_001/session-b.wav",
        }
        assert all(item["status"] == "COMPLETED" for item in body["results"])
        assert all(item["identity"] == "SPK_001" for item in body["results"])

        verify_without_speaker = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "verify", "paths": ["SPK_001/session-a.wav"]},
        )
        assert verify_without_speaker.status_code == 422

        empty_paths = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "identify", "paths": []},
        )
        assert empty_paths.status_code == 422

        traversal = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "identify", "paths": ["../outside.wav"]},
        )
        assert traversal.status_code == 422


def test_library_recordings_list_retained_references_and_process_them(
    tmp_path, demo_config, tone_factory
):
    from hashlib import sha256

    config = demo_config.model_copy(deep=True)
    config.enrollment.store_reference_audio = True
    audio = tone_factory("lib-ref.wav", 510)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBA"},
            files=[("audio_files", ("lib-ref.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        listing = client.get("/v1/library/recordings")
        assert listing.status_code == 200, listing.text
        body = listing.json()
        assert body["storeReferenceAudio"] is True
        assert [item["speakerId"] for item in body["speakers"]] == ["LIBA"]
        assert body["speakers"][0]["recordings"]
        recording = body["speakers"][0]["recordings"][0]
        expected_folder = config.paths.enrollment / sha256(b"LIBA").hexdigest()[:24]
        assert Path(recording["path"]).is_file()
        assert Path(recording["path"]).is_relative_to(config.paths.enrollment)

        processed = client.post(
            "/v1/library/process",
            json={"operation": "identify", "paths": [recording["path"]]},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["completed"] == 1
        assert processed.json()["results"][0]["identity"] == "LIBA"

        outside = client.post(
            "/v1/library/process",
            json={"operation": "identify", "paths": [str(tmp_path / "other.wav")]},
        )
        assert outside.status_code == 422
        assert expected_folder.is_dir()


def test_analysis_batch_json_data_source_kind(monkeypatch, tmp_path, demo_config, tone_factory):
    """JSON batch bodies on /v1/analysis/batch resolve registered data sources."""
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "json-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    one = tone_factory("one.wav", 510)
    one_bytes = one.read_bytes()
    one.replace(speaker / "session-a.wav")
    tone_factory("two.wav", 510).replace(speaker / "session-b.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Batch", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SPK_001"},
            files=[("audio_files", ("session-a.wav", one_bytes, "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        batch = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["SPK_001/session-a.wav", "SPK_001/session-b.wav"],
            },
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["total"] == 2
        assert body["completed"] == 2
        assert {item["file"] for item in body["results"]} == {
            "SPK_001/session-a.wav",
            "SPK_001/session-b.wav",
        }
        assert all(item["status"] == "COMPLETED" for item in body["results"])
        assert all(item["identity"] == "SPK_001" for item in body["results"])

        verify_without_speaker = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "verify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["SPK_001/session-a.wav"],
            },
        )
        assert verify_without_speaker.status_code == 422

        missing_id = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source"},
                "paths": ["SPK_001/session-a.wav"],
            },
        )
        assert missing_id.status_code == 422

        no_source = client.post(
            "/v1/analysis/batch",
            json={"operation": "identify", "paths": ["SPK_001/session-a.wav"]},
        )
        assert no_source.status_code == 422

        bad_type = client.post(
            "/v1/analysis/batch",
            json={"operation": "identify", "source": {"type": "database"}, "paths": ["x.wav"]},
        )
        assert bad_type.status_code == 422

        traversal = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["../outside.wav"],
            },
        )
        assert traversal.status_code == 422


def test_analysis_batch_json_library_kind(tmp_path, demo_config, tone_factory):
    """JSON batch bodies on /v1/analysis/batch resolve enrollment store paths."""
    config = demo_config.model_copy(deep=True)
    config.enrollment.store_reference_audio = True
    audio = tone_factory("lib-json.wav", 510)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBB"},
            files=[("audio_files", ("lib-json.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text
        listing = client.get("/v1/library/recordings").json()
        recording = listing["speakers"][0]["recordings"][0]["path"]

        processed = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "library"},
                "paths": [recording],
            },
        )
        assert processed.status_code == 200, processed.text
        body = processed.json()
        assert body["completed"] == 1
        assert body["results"][0]["identity"] == "LIBB"

        outside = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "library"},
                "paths": [str(tmp_path / "other.wav")],
            },
        )
        assert outside.status_code == 422


def test_data_sources_list_reports_library_store(demo_config):
    """GET /v1/data-sources exposes the enrollment store as a library source."""
    app = create_app(demo_config)
    with TestClient(app) as client:
        sources = client.get("/v1/data-sources").json()["sources"]
        store = next(item for item in sources if item["id"] == "library-store")
        assert store["sourceType"] == "library"
        assert store["managed"] is False
        assert store["enabled"] is demo_config.enrollment.store_reference_audio
        assert store["path"] == str(demo_config.paths.enrollment.resolve())
        # The listing contract (and the Kaynaklar panel) expects every item to
        # carry the stats shape; the store is informational and unprobed.
        assert set(store["stats"]) == {
            "fileCount",
            "speakerCount",
            "totalBytes",
            "totalDurationSeconds",
        }
        assert all(isinstance(store["stats"][key], int | float) for key in store["stats"])


def test_library_recordings_empty_when_store_disabled(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        body = client.get("/v1/library/recordings").json()
        assert body["storeReferenceAudio"] is False
        assert body["speakers"] == []


def test_upload_playback_retain_serve_and_expiry(tmp_path, demo_config, tone_factory):
    audio = tone_factory("retained.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        retained = client.post(
            "/v1/playback/retain",
            files={"audio_file": ("retained.wav", audio.read_bytes(), "audio/wav")},
        )
        assert retained.status_code == 200, retained.text
        token = retained.json()["playbackToken"]

        served = client.get(f"/v1/playback/{token}")
        assert served.status_code == 200, served.text
        assert served.headers["content-type"].startswith("audio/wav")
        assert served.content == audio.read_bytes()

        unknown = client.get("/v1/playback/does-not-exist")
        assert unknown.status_code == 404


def test_identify_and_process_return_playback_token(demo_config, tone_factory):
    path = tone_factory("id-play.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "PLAYA"},
            files=[("audio_files", ("id-play.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        identified = client.post(
            "/v1/identify",
            files={"audio_file": ("id-play.wav", path.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text
        assert identified.json()["identity"] == "PLAYA"
        token = identified.json()["playbackToken"]
        served = client.get(f"/v1/playback/{token}")
        assert served.status_code == 200
        assert served.content == path.read_bytes()

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("id-play.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["processing"]["embeddingModel"] == "fake_deterministic"
        assert processed.json()["playbackToken"]


def test_data_source_picker_and_moved_path_update(monkeypatch, tmp_path, demo_config, tone_factory):
    monkeypatch.chdir(tmp_path)
    original = tmp_path / "original-source"
    moved = tmp_path / "moved-source"
    original.mkdir()
    tone_factory("picked.wav", 440).replace(original / "sample.wav")
    app = create_app(demo_config)
    api_module = __import__("speaker_recognition.api.app", fromlist=["select_local_path"])
    monkeypatch.setattr(api_module, "select_local_path", lambda *_: original)

    with TestClient(app) as client:
        picked = client.post("/v1/data-sources/select-path", json={"sourceType": "folder"})
        assert picked.json() == {"status": "SELECTED", "path": str(original)}
        source = client.post(
            "/v1/data-sources",
            json={"name": "Original", "path": str(original), "sourceType": "folder"},
        ).json()["source"]
        original.rename(moved)
        updated = client.patch(
            f"/v1/data-sources/{source['id']}",
            json={"name": "Moved", "path": str(moved), "sourceType": "folder"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["source"]["name"] == "Moved"
        assert updated.json()["source"]["path"] == str(moved)


def test_data_source_paths_are_guarded_by_configuration(tmp_path, demo_config):
    demo_config.api.allow_local_file_dialog = False
    demo_config.api.allowed_data_roots = [tmp_path / "allowed"]
    app = create_app(demo_config)

    with TestClient(app) as client:
        picker = client.post("/v1/data-sources/select-path", json={"sourceType": "folder"})
        assert picker.status_code == 403
        rejected = client.post(
            "/v1/data-sources",
            json={"name": "Outside", "path": str(tmp_path), "sourceType": "folder"},
        )
        assert rejected.status_code == 422
        assert "allowed_data_roots" in rejected.json()["detail"]
        configuration = client.get("/v1/config").json()["config"]
        configuration["api"]["allowed_data_roots"] = [str(tmp_path)]
        widened = client.post("/v1/config/apply", json=configuration)
        assert widened.status_code == 200, widened.text
        newly_allowed = tmp_path / "newdir"
        newly_allowed.mkdir()
        added_after_widening = client.post(
            "/v1/data-sources",
            json={"name": "NewRoot", "path": str(newly_allowed), "sourceType": "folder"},
        )
        assert added_after_widening.status_code == 200, added_after_widening.text

        tightened = client.get("/v1/config").json()["config"]
        tightened["api"]["allowed_data_roots"] = [str(tmp_path / "allowed" / "inner")]
        applied_tightened = client.post("/v1/config/apply", json=tightened)
        assert applied_tightened.status_code == 200, applied_tightened.text
        narrowed_away = client.post(
            "/v1/data-sources",
            json={"name": "Sibling", "path": str(tmp_path / "other"), "sourceType": "folder"},
        )
        assert narrowed_away.status_code == 422
        assert "allowed_data_roots" in narrowed_away.json()["detail"]

        manifest = tmp_path / "outside.csv"
        manifest.write_text("path,speaker_id,is_known\n", encoding="utf-8")
        benchmark = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": str(manifest), "configuration": {}},
        )
        assert benchmark.status_code == 422
        assert "allowed_data_roots" in benchmark.json()["detail"]


def test_data_source_speaker_pattern_merges_sessions_end_to_end(
    tmp_path, demo_config, tone_factory
):
    pattern = r"^([^-]+)-\d{8}-[^-]+$"
    root = tmp_path / "voxforge"
    for name in ("aliperk-20150308-yyz", "aliperk-20150309-aab", "TR-x-20170211-ccr"):
        session = root / name / "wav"
        session.mkdir(parents=True)
        tone_factory(f"{name}.wav", 300).replace(session / "tr-0001.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        preview = client.get(
            "/v1/data-sources/preview-speakers",
            params={"path": str(root), "pattern": pattern},
        ).json()
        assert [item["speakerId"] for item in preview["speakers"]] == ["aliperk"]
        assert preview["speakers"][0]["fileCount"] == 2
        assert preview["ignoredFolders"] == ["TR-x-20170211-ccr"]

        added = client.post(
            "/v1/data-sources",
            json={
                "name": "VoxForge",
                "path": str(root),
                "sourceType": "folder",
                "speakerIdPattern": pattern,
            },
        ).json()["source"]
        assert added["stats"]["speakerCount"] == 1
        assert added["stats"]["fileCount"] == 2

        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert [item["speakerId"] for item in inventory["items"]] == ["aliperk"]

        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "all"},
        )
        assert enrolled.status_code == 200, enrolled.text
        assert enrolled.json()["enrolledCount"] == 1
        assert enrolled.json()["items"][0]["speakerId"] == "aliperk"

        renamed = client.patch(
            f"/v1/data-sources/{added['id']}",
            json={"speakerIdPattern": ""},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["source"]["speakerIdPattern"] is None
        assert renamed.json()["source"]["stats"]["speakerCount"] == 3


def test_data_source_browser_lists_directories_within_allowed_roots(tmp_path, demo_config):
    demo_config.api.allowed_data_roots = [tmp_path / "kayitlar"]
    root = tmp_path / "kayitlar"
    (root / "muzik" / "derin").mkdir(parents=True)
    (root / ".gizli").mkdir()
    (root / "notlar.txt").write_text("x", encoding="utf-8")
    (root / "katalog.db").write_text("", encoding="utf-8")
    app = create_app(demo_config)

    with TestClient(app) as client:
        roots_view = client.get("/v1/data-sources/browse").json()
        assert roots_view["path"] is None
        assert [item["name"] for item in roots_view["directories"]] == ["kayitlar"]

        listing = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root)},
        ).json()
        assert [item["name"] for item in listing["directories"]] == ["muzik"]
        assert listing["files"] == []
        assert listing["parent"] is None

        nested = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root / "muzik")},
        ).json()
        assert [item["name"] for item in nested["directories"]] == ["derin"]
        assert nested["parent"] == str(root)

        database = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "database", "path": str(root)},
        ).json()
        assert [item["name"] for item in database["files"]] == ["katalog.db"]

        outside = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(tmp_path)},
        )
        assert outside.status_code == 422
        assert "allowed_data_roots" in outside.json()["detail"]

        missing = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root / "yok")},
        )
        assert missing.status_code == 422

        invalid = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "printer"},
        )
        assert invalid.status_code == 422


def test_registered_database_profiles_can_be_imported_into_active_catalog(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    audio = tone_factory("database-source.wav", 640)
    source_config = demo_config.model_copy(deep=True)
    source_config.paths.database = tmp_path / "source.db"
    source_config.paths.index = tmp_path / "source.faiss"
    with TestClient(create_app(source_config)) as source_client:
        enrolled = source_client.post(
            "/v1/enrollment",
            data={"speaker_id": "DB_001", "display_name": "Veritabanı Kaydı"},
            files=[("audio_files", (audio.name, audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

    active_config = demo_config.model_copy(deep=True)
    active_config.paths.database = tmp_path / "active.db"
    active_config.paths.index = tmp_path / "active.faiss"
    with TestClient(create_app(active_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={
                "name": "Source DB",
                "path": str(source_config.paths.database),
                "sourceType": "database",
            },
        ).json()["source"]
        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert inventory["items"] == [
            {"speakerId": "DB_001", "displayName": "Veritabanı Kaydı", "profileCount": 1}
        ]

        imported = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "all"},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["enrolledCount"] == 1
        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": (audio.name, audio.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text
        assert identified.json()["identity"] == "DB_001"


def test_centroid_enrollment_does_not_persist_reference_evidence(demo_config, tone_factory):
    config = demo_config.model_copy(deep=True)
    config.enrollment.aggregation = "centroid"
    path = tone_factory("centroid.wav", 720)
    app = create_app(config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": "CENTROID_ONLY"},
            files=[("audio_files", ("centroid.wav", path.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 200, response.text
        runtime = app.state.service_state.get()
        assert runtime.repository.list_profiles(runtime.embedder.model_key)
        assert runtime.repository.list_references(runtime.embedder.model_key) == []


def test_speaker_list_includes_model_provenance_aggregates(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    path = tone_factory("prov.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "PROV", "display_name": "Provenance"},
            files=[("audio_files", ("prov.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text
        speaker = client.get("/v1/speakers").json()["speakers"][0]
        assert speaker["externalId"] == "PROV"
        assert speaker["models"] == [
            {
                "modelKey": "fake_deterministic",
                "dimension": speaker["models"][0]["dimension"],
                "profileCount": 1,
                "referenceCount": 1,
            }
        ]
        models = client.get("/v1/embedding-models").json()["models"]
        fake = next(item for item in models if item["key"] == "fake_deterministic")
        assert "label" in fake and "approach" in fake


def test_enrollment_new_person_mode_generates_unique_ids(demo_config, tone_factory):
    first = tone_factory("np1.wav", 300)
    second = tone_factory("np2.wav", 420)
    app = create_app(demo_config)
    with TestClient(app) as client:
        payloads = [
            {"speaker_id": "Ali Kaya", "display_name": "Ali Kaya", "mode": "newPerson"},
        ]
        generated = []
        for wav in (first, second):
            data = dict(payloads[0])
            files = [("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))]
            response = client.post("/v1/enrollment", data=data, files=files)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["generatedId"] is True
            generated.append(body["speakerId"])
        assert len(set(generated)) == 2
        assert all(item.startswith("ali-kaya-") for item in generated)
        speakers = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        names = sorted(item["displayName"] for item in speakers)
        ids = {item["externalId"] for item in speakers}
        assert names == ["Ali Kaya", "Ali Kaya"]
        assert ids == set(generated)


def test_bulk_delete_and_restore_speakers(demo_config, tone_factory):
    paths = [tone_factory(f"bulk{index}.wav", 200 + 40 * index) for index in range(3)]
    app = create_app(demo_config)
    with TestClient(app) as client:
        for index, wav in enumerate(paths):
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": f"BULK_{index}"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text

        invalid = client.post(
            "/v1/speakers/bulk",
            json={"action": "explode", "speakerIds": ["BULK_0"]},
        )
        assert invalid.status_code == 422

        missing = client.post(
            "/v1/speakers/bulk",
            json={"action": "delete", "speakerIds": ["BULK_0", "GHOST"]},
        )
        assert missing.status_code == 404

        deleted = client.post(
            "/v1/speakers/bulk",
            json={"action": "delete", "speakerIds": ["BULK_0", "BULK_1"]},
        )
        assert deleted.status_code == 200, deleted.text
        assert sorted(deleted.json()["changed"]) == ["BULK_0", "BULK_1"]
        active = client.get("/v1/speakers").json()["speakers"]
        assert [item["externalId"] for item in active] == ["BULK_2"]
        hidden = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        assert sum(1 for item in hidden if not item["active"]) == 2

        restored = client.post(
            "/v1/speakers/bulk",
            json={"action": "restore", "speakerIds": ["BULK_0", "BULK_2"]},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["changed"] == ["BULK_0"]
        assert restored.json()["unchanged"] == ["BULK_2"]
        active = client.get("/v1/speakers").json()["speakers"]
        assert sorted(item["externalId"] for item in active) == ["BULK_0", "BULK_2"]


def test_merge_speakers_moves_references_and_recomputes_centroid(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "multi_reference"
    source_tones = [tone_factory("mrg-s1.wav", 300), tone_factory("mrg-s2.wav", 330)]
    target_tone = tone_factory("mrg-t1.wav", 620)
    app = create_app(demo_config)
    with TestClient(app) as client:
        for wav in source_tones:
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": "MRG_SRC"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "MRG_TGT", "display_name": None},
            files=[("audio_files", ("mrg-t1.wav", target_tone.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        self_merge = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "MRG_TGT", "targetId": "MRG_TGT"},
        )
        assert self_merge.status_code == 422

        unknown = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "GHOST", "targetId": "MRG_TGT"},
        )
        assert unknown.status_code == 404

        merged = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "MRG_SRC", "targetId": "MRG_TGT"},
        )
        assert merged.status_code == 200, merged.text
        summary = merged.json()["summary"]
        assert summary["movedReferenceCount"] == 2
        assert summary["droppedDuplicateCount"] == 0
        assert summary["modelKeys"] == ["fake_deterministic"]
        assert merged.json()["activeReferenceCount"] >= 3

        remaining = client.get("/v1/speakers").json()["speakers"]
        assert [item["externalId"] for item in remaining] == ["MRG_TGT"]
        references = client.get("/v1/speakers/MRG_TGT/references").json()["references"]
        assert len(references) == 3

        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("q.wav", source_tones[0].read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "MRG_TGT"


def test_sub_center_enrollment_persists_and_migrates(demo_config, tone_factory):
    import sqlite3

    demo_config.enrollment.aggregation = "sub_center"
    first = tone_factory("sub-a1.wav", 300)
    second = tone_factory("sub-a2.wav", 420)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrollment = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SUB_A", "display_name": "Alt Merkez"},
            files=[
                ("audio_files", (first.name, first.read_bytes(), "audio/wav")),
                ("audio_files", (second.name, second.read_bytes(), "audio/wav")),
            ],
        )
        assert enrollment.status_code == 200, enrollment.text
        assert enrollment.json()["status"] == "ENROLLED"

        config_payload = client.get("/v1/config").json()["config"]
        assert config_payload["enrollment"]["aggregation"] == "sub_center"
        assert config_payload["enrollment"]["max_sub_centers"] == 3
        assert config_payload["enrollment"]["sub_center_split_threshold"] == 0.15

        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("q.wav", first.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "SUB_A"

        rebuilt = client.post("/v1/index/rebuild")
        assert rebuilt.status_code == 200, rebuilt.text
        assert rebuilt.json()["catalogRevision"] > 0

    with sqlite3.connect(demo_config.paths.database) as connection:
        connection.row_factory = sqlite3.Row
        count = connection.execute("SELECT COUNT(*) FROM speaker_sub_centers").fetchone()[0]
    assert count >= 1


def test_switching_to_centroid_clears_persisted_sub_centers(demo_config, tone_factory):
    demo_config.enrollment.aggregation = "sub_center"
    tone = tone_factory("clear-a1.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "CLEAR_A"},
            files=[("audio_files", (tone.name, tone.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

    demo_config.enrollment.aggregation = "centroid"
    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/v1/config").json()["config"]["enrollment"]["aggregation"] == "centroid"
        assert client.post("/v1/index/rebuild").status_code == 200

    import sqlite3

    with sqlite3.connect(demo_config.paths.database) as connection:
        count = connection.execute("SELECT COUNT(*) FROM speaker_sub_centers").fetchone()[0]
    assert count == 0


def test_process_enroll_saves_detected_speaker_and_merges_into_existing(demo_config, tone_factory):
    path = tone_factory("detected.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "TARGET"},
            files=[("audio_files", ("target.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("detected.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        token = processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "newPerson",
                "displayName": "Detected Ali",
            },
        )
        assert saved.status_code == 200, saved.text
        payload = saved.json()
        assert payload["generatedId"] is True
        assert payload["speakerId"].startswith("detected-ali")
        assert payload["referenceCount"] >= 1
        assert payload["clipCount"] >= 1

        merged = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "existing",
                "speakerId": "TARGET",
            },
        )
        assert merged.status_code == 200, merged.text
        assert merged.json()["speakerId"] == "TARGET"
        assert merged.json()["addedReferenceCount"] >= 1

        unknown_label = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": "NOT_A_LABEL",
                "mode": "newPerson",
            },
        )
        assert unknown_label.status_code == 422

        missing_target = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "existing",
                "speakerId": "DOES_NOT_EXIST",
            },
        )
        assert missing_target.status_code == 404

    with TestClient(app) as client:
        missing = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": "no-such-token"},
                "speakerLabel": "SPEAKER_00",
                "mode": "newPerson",
            },
        )
        assert missing.status_code == 410

        invalid_mode = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": "no-such-token"},
                "speakerLabel": "SPEAKER_00",
                "mode": "sideways",
            },
        )
        assert invalid_mode.status_code == 422

        no_source = client.post(
            "/v1/process/enroll",
            json={"speakerLabel": "SPEAKER_00", "mode": "newPerson"},
        )
        assert no_source.status_code == 422


def test_process_enroll_bypasses_registration_hard_filter(demo_config, tone_factory):
    # The 120s registration floor normally rejects short recordings; the
    # detected-speaker save feeds already-vetted speech slices, so the hard
    # filter must not apply to it.
    demo_config.enrollment.hard_filtering = True
    path = tone_factory("short-detect.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        processed = client.post(
            "/v1/process",
            files={"audio_file": ("short-detect.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        token = processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={"source": {"token": token}, "speakerLabel": label, "mode": "newPerson"},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["referenceCount"] >= 1


def test_folder_batch_process_retains_tree_for_detected_speaker_enroll(demo_config, tone_factory):
    path = tone_factory("batch-process.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        batch = client.post(
            "/v1/analysis/batch",
            data={
                "operation": "process",
                "relative_paths": ["subfolder/batch-process.wav"],
            },
            files=[("audio_files", ("batch-process.wav", path.read_bytes(), "audio/wav"))],
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["retentionToken"]
        assert body["results"][0]["status"] == "COMPLETED"
        row = body["results"][0]
        label = row["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": body["retentionToken"], "path": row["sourcePath"]},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["generatedId"] is True

        path_escape = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": body["retentionToken"], "path": "../outside.wav"},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert path_escape.status_code == 422


def test_process_enroll_accepts_library_store_path_reference(tmp_path, demo_config, tone_factory):
    config = demo_config.model_copy(deep=True)
    config.enrollment.store_reference_audio = True
    audio = tone_factory("lib-detected.wav", 300)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBSAVE"},
            files=[("audio_files", ("lib-detected.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("lib-detected.wav", audio.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        stored = client.get("/v1/library/recordings").json()["speakers"][0]["recordings"][0]["path"]
        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"path": stored},
                "speakerLabel": label,
                "mode": "newPerson",
                "displayName": "Lib Path Save",
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["speakerId"].startswith("lib-path-save")

        outside = client.post(
            "/v1/process/enroll",
            json={
                "source": {"path": str(tmp_path / "outside.wav")},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert outside.status_code == 422
