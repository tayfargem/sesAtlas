"""The synthesis page: text in, labelled synthetic audio out.

Two invariants matter for a generated-speech surface. It must not offer a form
that cannot run (disabled synthesis), and every result it shows must say, in
words, that the audio is synthetic and name the voice model, because a listener
who misses that has been misled.
"""

from pathlib import Path

from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.ui.i18n import translate
from sa_tts import SynthesisResult, SynthesisService, TurkishTTSEngine

ATTRIBUTION_TEXT = "Antalia-2 Mini"


class StubTTSEngine(TurkishTTSEngine):
    def synthesize(self, text, destination: Path):
        destination.write_bytes(b"RIFFstub")
        return SynthesisResult(
            text=text,
            normalized_text=text.lower(),
            model_name="cloud0day3/antalia-mini",
            model_revision="stub-rev",
            variant="fp32",
            sample_rate=48000,
            duration_seconds=0.5,
            processing_time_seconds=0.01,
            seed=1,
            steps=8,
            cfg=2.0,
            speed=0.95,
        )


def _enabled_app(demo_config, tmp_path):
    # Build the runtime with synthesis off so the factory does not reach for the
    # real (uninstalled) Antalia package, then install the stub and flip the flag
    # the page reads. The trees are frozen, so the flag flip is a derived tree
    # swapped onto the state — the same adoption state.apply performs.
    app = create_app(demo_config)
    runtime = app.state.service_state.get()
    runtime.synthesis = SynthesisService(StubTTSEngine(), tmp_path / "speech")
    app.state.service_state.config = updated(
        demo_config, tts={"enabled": True, "output_directory": tmp_path / "speech"}
    )
    return app


def test_the_page_hides_the_form_when_synthesis_is_disabled(demo_config) -> None:
    demo_config = updated(demo_config, tts={"enabled": False})
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/tts")

    assert page.status_code == 200
    assert "<textarea" not in page.text
    assert translate("tts.disabled.help", "tr") in page.text


def test_the_page_offers_the_form_with_the_configured_limit(demo_config, tmp_path) -> None:
    app = _enabled_app(demo_config, tmp_path)
    with TestClient(app) as client:
        page = client.get("/ui/tts")

    assert page.status_code == 200
    assert f'maxlength="{demo_config.tts.max_characters}"' in page.text
    assert 'hx-post="/ui/tts"' in page.text


def test_synthesis_labels_the_audio_and_names_the_voice(demo_config, tmp_path) -> None:
    app = _enabled_app(demo_config, tmp_path)
    with TestClient(app) as client:
        response = client.post("/ui/tts", data={"text": "Merhaba dünya"})

    assert response.status_code == 200, response.text
    assert translate("tts.result.synthetic", "tr") in response.text
    assert ATTRIBUTION_TEXT in response.text
    assert "/v1/playback/" in response.text
    wavs = list((tmp_path / "speech").glob("*/*/speech.wav"))
    assert len(wavs) == 1


def test_an_htmx_post_returns_only_the_result_region(demo_config, tmp_path) -> None:
    app = _enabled_app(demo_config, tmp_path)
    with TestClient(app) as client:
        response = client.post("/ui/tts", data={"text": "Merhaba"}, headers={"HX-Request": "true"})

    assert response.status_code == 200
    assert "<html" not in response.text
    assert translate("tts.result.synthetic", "tr") in response.text


def test_a_post_is_refused_while_synthesis_is_disabled(demo_config) -> None:
    demo_config = updated(demo_config, tts={"enabled": False})
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/ui/tts", data={"text": "Merhaba"})

    assert response.status_code == 503
    assert translate("tts.error.disabled", "tr") in response.text
