# Audio processing and VAD

Status verified: 0.120.0 working tree (2026-10-20)

## Internal audio format

`audio/loader.py` reads the file with libsndfile-based `soundfile` and produces this
contract:

- `float32`, value range `[-1, 1]`
- channel-first shape: `[channels, samples]`
- non-finite values and empty audio are rejected
- `AudioData` is created preserving the source sample rate

## Container coverage and import-time transcoding

libsndfile reads WAV, AIFF, CAF, FLAC, MP3 and OGG (Vorbis/Opus). It does **not** read
AAC-in-MP4 (`.m4a`) or WebM — so a file the loader cannot open is refused with
`InvalidAudioError`, whatever produced it.

That gap is closed at the boundary rather than in the hot path: `audio/transcode.py`
defines an `AudioTranscoder` with a `create_transcoder(audio.transcoder)` factory, and an
import the loader cannot read is normalised **once** to FLAC before it is ever staged.
The analysis path therefore stays libsndfile-only and dependency-free, and an
installation without ffmpeg behaves exactly as before (the default `sndfile` backend
refuses the file and names the setting). See
[../architecture/configuration.md](../architecture/configuration.md#importing-audio-from-outside-the-data-sources).

Note that `.m4a` has been in `AUDIO_SUFFIXES` (the registry's accept list) since before
the loader could read it: with the default `sndfile` transcoder an `.m4a` is offered by
the file picker and then fails to load. Setting `transcoder: ffmpeg` makes such files
work on every path.

The preprocessor applies the pre-flight rules first. Files below either
`min_file_duration_seconds` or `min_file_size_bytes` are skipped according to `skip_policy`
(`skip` → `AudioSkippedError`, `error` → `InvalidAudioError`). `AudioSkippedError` is an
internal control-flow exception: the enrollment loop catches it per file, records the file
in `EnrollmentResult.warnings` and moves on — it never reaches the API as an error.
Then — when no explicit
analysis window is set — the duration policy applies: `reject` stops a long file with an
error; `truncate` cuts only from the head of the original timeline. When
`analysis_window_origin` is `head`/`tail` it takes precedence over the explicit window
duration limit: only the first/last `analysis_window_seconds` of the recording is kept, and a
long file is processed from its tail instead of being rejected (the call-center profile uses
the tail to cut the robot at the start of a call). This window is applied before resampling.
Finally `scipy.signal.resample_poly` resamples to the target rate, 16 kHz by default.

This pre-flight, duration policy and analysis window apply only to **speaker enrollment**
(the `enrollment` scope); single-file identification/verification, emotion analysis and
benchmark call `AudioPreprocessor.preprocess(..., scope="inference")`, apply none of these
rules and process the whole file. `/v1/transcribe` is unaffected as well: the STT engines
decode the uploaded file themselves and never pass through this preprocessor. A file caught
by a rule during enrollment does not stop the run: it is appended to the
`EnrollmentResult.warnings` list and skipped. The channel decision
(`channel_mode`, `prefer_channel_separation`, `mono_merge`, `energy_select`,
`merge_window_seconds`) is shared by both scopes.

When `enrollment.hard_filtering` is enabled, the registration-side rules harden with a single
switch: recordings shorter than `enrollment.hard_filter_min_seconds` (default 120 s) are
skipped, and only the last `enrollment.hard_filter_tail_seconds` (default 60 s) of every kept
recording is analyzed. This eliminates the tele-secretary/robot announcements that open phone
calls and targets real human speech (see
[enrollment-and-persistence.md](enrollment-and-persistence.md)).

## Channel decision

| `channel_mode` | Behaviour |
|---|---|
| `mono` | All channels are merged according to the `mono_merge` method (`mean` is a per-sample average; `energy_select` picks the louder channel in every `merge_window_seconds` window). |
| `split_channels` | Each channel becomes an independent `AudioStream`. |
| `auto` | Splits the channels when there are exactly two and `prefer_channel_separation=true`; otherwise merges to mono. |

With `energy_select` merging, speech on the other channel survives even when one channel is
silent or intermittent; crosstalk stays inside a single stream without relying on channel
separation.

When stereo separation is performed, diarization is skipped; the channels are already a
physical speaker separation. Enrollment, embed, identify and verify expect a single stream,
so with a multi-channel result the user must choose mono or use `/v1/process`.

## What does VAD do?

Voice Activity Detection makes a **speech present/absent** decision on every mono stream and
produces a list of `SpeechSegment(start_seconds, end_seconds)`. VAD does not say who is
speaking or how many people there are. It limits how much silence and long noise corrupt the
embedding centroid and avoids unnecessary model computation.

## Current method: selectable VAD backend, default FireRedVAD

`vad.provider` selects the backend and defaults to `firered`; `silero` remains fully
supported and `pyannote`/`webrtc` are selectable placeholders that raise an actionable
`ModelUnavailableError` at use (they are not wired to a real engine yet). The factory in
`vad/__init__.py` routes each value; the `fake` value gives the deterministic
`PassThroughVad` used by demos and tests. The full comparison — advantages, disadvantages
and the web benchmark data behind the default — is in
[vad-providers.md](vad-providers.md).

- `firered` (`vad/firered_vad.py`) loads the `fireredvad` package's non-streaming model from
  the pinned snapshot under `vad.model_dir` (default `models/fireredvad/VAD`; download it with
  `python scripts/download_models.py fireredvad`). It is a **16 kHz-only** backend: assembly
  rejects a non-16 kHz target rate when `firered` is selected, and the float stream is
  converted to int16 PCM for the model's Kaldi fbank. One model instance is lazily built per
  threshold so the retry ladder below can reuse it.
- `silero` (`vad/silero_vad.py`) loads the official `silero-vad` package with `onnx=True`.
  Because the pipeline has already converted the audio to 16 kHz, the sample rate the model
  expects is supplied; the official project supports 8 and 16 kHz.

Configuration effects:

- `threshold` (default `0.5`): speech probability threshold. Raising it may reduce false
  positives, but quiet or noisy speech can be lost.
- `min_speech_duration_ms`: very short activations do not count as speech.
- `min_silence_duration_ms`: the silence required to separate adjacent speech chunks.
- `smooth_window_size` (firered only, default `5`): the smoothing window over frame posteriors.
- `enabled=false`: `PassThroughVad` accepts the whole stream as a single speech segment.

Sources: [FireRedVAD repository](https://github.com/FireRedTeam/FireRedVAD),
[Silero VAD official repository](https://github.com/snakers4/silero-vad)

## Automatic VAD robustness

The default `vad.robustness` policy inspects the audio level before VAD, on a copy used only
for the decision. Peak, total RMS, the 95th percentile of 20 ms frame RMS and the clipping
ratio are measured. When the frame level is below `-23 dBFS`, at most `+20 dB` of gain is
applied; the result is bounded by the `-1 dBFS` ceiling. This ceiling caps the boosted
**decision copy** only: the stream that reaches the embedder is not modified.

If the first call returns nothing and the recording is not silent, the selected backend is
retried at the `0.40` and `0.30` thresholds in that order. This is not a VAD bypass: the
recording must still satisfy the minimum speech duration condition. No retry happens for real
silence below `-60 dBFS` frame level.

Empty results are returned in the 422 response under `diagnostics` with peak/RMS, clipping,
applied gain, the thresholds tried, the attempt count, the segment count and a reason code;
the same information is logged with the request id. The sample rate the VAD can consume
depends on the backend: `firered` is 16 kHz only, `silero` accepts 8 or 16 kHz.

`audio.channel_mode=auto` merges only strongly **positively** correlated stereo channels
(stereo channels whose waveform correlation is at least `0.95`, and non-finite correlation
counts as separable). Anti-phase or weakly correlated channels are processed separately;
this prevents phase cancellation caused by mono downmixing.

## Relation to diarization

When diarization is enabled, VAD chunks are not merged. Sherpa-ONNX processes the original
time-consistent waveform; the resulting diarization segments are intersected with the VAD
speech intervals. This filters non-speech results while keeping the clustering timeline
intact.

## Alternatives

The four selectable engines — FireRedVAD, Silero, pyannote.audio and WebRTC — are compared
advantage-by-advantage with benchmark data in [vad-providers.md](vad-providers.md); this table
lists the ideas that are **not** selectable backends.

| Alternative | Strength | Weakness / when to choose it |
|---|---|---|
| Energy/RMS threshold | Dependency-free and explainable | Fragile when noise changes; for production only in a controlled environment |
| NVIDIA MarbleNet | Small 1D separable-convolution VAD, compatible with NeMo diarization | The NeMo dependency may be too heavy for this CPU PoC |
| TEN VAD and similar ONNX VADs | Low-latency alternative runtime | A new model needs Turkish/telephone/noise calibration again |

For MarbleNet see the [NVIDIA NeMo model documentation](https://docs.nvidia.com/nemo/speech/nightly/asr/speech_classification/models.html);
for the pyannote approach see the [pyannote.audio paper](https://arxiv.org/abs/1911.01255).

## Calibration advice

The VAD threshold is independent of the speaker-recognition threshold. On clean studio,
telephone, far-microphone and noisy sets, measure separately:

- how many seconds of real speech are lost
- how much non-speech is accepted
- the net effect on the embedding/identification result
- the real-time factor and CPU cost
