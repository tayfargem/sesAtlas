# Turkish text-to-speech (TTS)

Status verified: 0.116.0 working tree (2026-10-17)

TTS is optional and ships enabled (`tts.enabled: true`). The API and the
"Metinden konuşma" page turn Turkish text into a single synthetic voice with
**Antalia-2 Mini**. The package and model load lazily on the first synthesis, so
boot/recycle never pays the model load while TTS is idle; a missing backend or damaged
download surfaces the actionable `ModelUnavailableError` on that first use. Set
`tts.enabled: false` to remove the synthesis surface entirely.

| Voice | Default model | Install | Use |
|---|---|---|---|
| Antalia-2 Mini | `cloud0day3/antalia-mini` | `pip install -e ".[tts]"` | Turkish-only, one synthetic male voice |

The model is pinned by revision (`tts.model_revision`), so a run is reproducible and
never silently tracks the moving `main` branch. `tts.model` is the Hugging Face repo
id; set `tts.model_directory` to a local model directory for a fully offline install
(a local directory takes precedence and ignores the revision). A local directory in the
shared layout (`<models>/antalia_mini/release`, what `scripts/download_models.py
antalia_mini` creates) is checksum-verified against the generated
`models/model-manifest.json` at load time, like every other engine's weights; a damaged
or partial download fails with an actionable `ModelUnavailableError` instead of an
opaque package failure.

`POST /v1/synthesize` accepts JSON `{"text": "..."}`. The "Seslendir" action in the
interface posts to the same endpoint. The response contains the synthesized text (raw
and normalized), the model id and revision, the sample rate, the duration, the
processing time and the seed/settings used, plus `artifacts` and a `playbackToken`.

Synthesis is single-slot: only one generation runs at a time. A second concurrent
request is refused with `SynthesisBusyError` (HTTP 409) rather than queued, so a long
generation cannot pile up requests.

Like the other analysis endpoints, `/v1/synthesize` runs the model in the shared supervised
inference child process (`api.inference_executor=subprocess`); the API process only validates
the request and retains the resulting WAV for playback, so the call is non-blocking for the
API worker and a native synthesis crash takes down a replaceable child, not the worker. See
[architecture.md](../architecture/architecture.md#inference-isolation-subprocess).

Every successful run writes its audio under
`tts.output_directory/YYYY-MM-DD/<time>-<run-id>/`:

- `speech.wav`: 16-bit PCM at `tts.sample_rate` (default 48000 Hz, the model's native
  rate);
- `result.json`: the text, the normalized text, the model id and revision, the
  variant, the sample rate, the duration, the seed and decoding settings, and
  `"synthetic": true`.

Retention is bounded: before each run writes its own artifacts, date folders older
than `tts.retention_days` (default 30) are removed. The run directory is deleted when
generation fails, so a partial recording never lingers. The response's `artifacts`
paths are relative to `tts.output_directory` (`YYYY-MM-DD/<run-id>/speech.wav`),
never the server's absolute paths.

Decoding is configurable: `tts.steps` (default 8), `tts.cfg` (default 2.0),
`tts.speed` (default 0.95), `tts.seed` (unset means non-deterministic) and
`tts.eq` (default `true`). With a fixed text, seed and settings the output is
deterministic. `tts.max_characters` bounds the input; a longer request is rejected
before any model work. Supported sample rates are 48000, 24000, 16000 and 8000.

`tts.device` follows the same convention as the other engines: `auto` lets the
package pick CUDA, MPS or CPU, while `cpu`/`cuda` are validated explicitly.

Every result is synthetic speech, not a human recording, and the UI labels it as
such with the visible model attribution. There is no voice cloning and no
impersonation; the model ships one fixed voice.

Licensing: the model code, weights and normalizer are Apache-2.0 (`cmudict` is BSD).
The voice is **Antalia-2 Mini** by PatientDesk AI
(https://huggingface.co/cloud0day3/antalia-mini).
