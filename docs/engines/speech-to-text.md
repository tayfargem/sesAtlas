# Turkish speech-to-text (STT)

Status verified: 0.126.5 working tree (2026-10-21)

STT is optional and ships enabled (`stt.enabled: true`). The API uses the provider and model id selected on the Settings screen. Heavy runtimes load lazily on the first transcription, so boot/recycle
never pays the model load while STT is idle; a missing backend or broken model surfaces the actionable `ModelUnavailableError` on that first use. Set `stt.enabled: false` to remove the transcription
surface entirely.

| Provider | Suggested model | Install | Use |
|---|---|---|---|
| `faster_whisper` | `ogulcanakca/faster-whisper-small-tr` | `pip install -e ".[stt]"` | Balanced default |
| `wav2vec2` | `mpoyraz/wav2vec2-xls-r-300m-cv7-turkish` | `pip install -e ".[stt-wav2vec]"` | CTC/research |
| `noisy_whisper` | `Cosmobillian/turkish_whisper_for_noisy_datas_v1` | `pip install -e ".[stt-noisy]"` | Noisy audio |

The ids above are the recommended model per provider, not separate per-provider defaults: `stt.model` is one shared key (default `ogulcanakca/faster-whisper-small-tr`) passed unchanged to whichever
provider is selected, so set it to the new provider's id when switching providers.

`POST /v1/transcribe` accepts a multipart audio file named `audio_file`. The "Transcribe speech" action in the interface uses the same endpoint. The result contains the full text, timed segments, the
model id and the processing duration.

Every successful run produces two files under `stt.output_directory/YYYY-MM-DD/<time>-<run-id>/`:

- `transcript.txt`: UTF-8 plain text;
- `result.json`: source file name, UTC time, model and segment metadata.

Retention is bounded: before each run writes its own artifacts, date folders older than `stt.retention_days` (default 30) are removed — transcripts carry call content, so they do not accumulate
forever. The response's `artifacts` paths are relative to `stt.output_directory` (`YYYY-MM-DD/<run-id>/transcript.txt`), never the server's absolute paths.

Decoding is configurable for the `faster_whisper` provider: `stt.language` (ISO code, default `tr`), `stt.beam_size` (default 5) and `stt.condition_on_previous_text` (default `true`). The `wav2vec2`
and `noisy_whisper` models are Turkish-locked; their decoding is fixed by the model itself and these knobs do not apply.

The uploaded raw audio is processed from a temporary file and deleted after the response. Wav2Vec returns a single whole-recording segment because it does not produce native timestamps. Streaming is
not supported in this release.

## Determinism

Transcripts are **not bit-reproducible across runs**. The `faster_whisper` provider runs CTranslate2 int8 CPU inference with thread-parallel reductions, so re-transcribing the same audio with the same
configuration can yield slightly different texts, confidences and segment boundaries (observed across subprocess and inline modes). The speaker-identification stack is deterministic by comparison —
identical scores across repeated runs. Consequences:

- retry or caching logic must not assume transcript stability;
- comparing two runs of the same recording on transcript equality will report false
  differences — compare on speaker identity instead.

There is no configuration knob that pins the thread count today; a deterministic mode would trade single-threaded inference for throughput and is not planned for the default profile.
