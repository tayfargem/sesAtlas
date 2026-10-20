# Audio processing

Status verified: 0.120.2 working tree (2026-10-20)

This document covers the audio pipeline in `sa_core/audio`: loading, transcoding, the pre-flight/duration/window rules and the channel decision. The speech/non-speech decision that runs on the
resulting mono streams — the VAD backends, benchmarks, robustness and calibration — is in [vad.md](vad.md).

## Internal audio format

`audio/loader.py` reads the file with libsndfile-based `soundfile` and produces this contract:

- `float32`, value range `[-1, 1]`
- channel-first shape: `[channels, samples]`
- non-finite values and empty audio are rejected
- `AudioData` is created preserving the source sample rate

## Container coverage and import-time transcoding

libsndfile reads WAV, AIFF, CAF, FLAC, MP3 and OGG (Vorbis/Opus). It does **not** read AAC-in-MP4 (`.m4a`) or WebM — so a file the loader cannot open is refused with `InvalidAudioError`, whatever
produced it.

That gap is closed at the boundary rather than in the hot path: `audio/transcode.py` defines an `AudioTranscoder` with a `create_transcoder(audio.transcoder)` factory, and an import the loader cannot
read is normalised **once** to FLAC before it is ever staged. The analysis path therefore stays libsndfile-only and dependency-free, and an installation without ffmpeg behaves exactly as before (the
default `sndfile` backend refuses the file and names the setting). See [../architecture/configuration.md](../architecture/configuration.md#importing-audio-from-outside-the-data-sources).

Note that `.m4a` has been in `AUDIO_SUFFIXES` (the registry's accept list) since before the loader could read it: with the default `sndfile` transcoder an `.m4a` is offered by the file picker and then
fails to load. Setting `transcoder: ffmpeg` makes such files work on every path.

The preprocessor applies the pre-flight rules first. Files below either `min_file_duration_seconds` or `min_file_size_bytes` are skipped according to `skip_policy` (`skip` → `AudioSkippedError`,
`error` → `InvalidAudioError`). `AudioSkippedError` is an internal control-flow exception: the enrollment loop catches it per file, records the file in `EnrollmentResult.warnings` and moves on — it
never reaches the API as an error. Then — when no explicit analysis window is set — the duration policy applies: `reject` stops a long file with an error; `truncate` cuts only from the head of the
original timeline. When `analysis_window_origin` is `head`/`tail` it takes precedence over the explicit window duration limit: only the first/last `analysis_window_seconds` of the recording is kept,
and a long file is processed from its tail instead of being rejected (the call-center profile uses the tail to cut the robot at the start of a call). This window is applied before resampling. Finally
`scipy.signal.resample_poly` resamples to the target rate, 16 kHz by default.

This pre-flight, duration policy and analysis window apply only to **speaker enrollment** (the `enrollment` scope); single-file identification/verification, emotion analysis and benchmark call
`AudioPreprocessor.preprocess(..., scope="inference")`, apply none of these rules and process the whole file. `/v1/transcribe` is unaffected as well: the STT engines decode the uploaded file
themselves and never pass through this preprocessor. A file caught by a rule during enrollment does not stop the run: it is appended to the `EnrollmentResult.warnings` list and skipped. The channel
decision (`channel_mode`, `prefer_channel_separation`, `mono_merge`, `energy_select`, `merge_window_seconds`) is shared by both scopes.

When `enrollment.hard_filtering` is enabled, the registration-side rules harden with a single switch: recordings shorter than `enrollment.hard_filter_min_seconds` (default 120 s) are skipped, and only
the last `enrollment.hard_filter_tail_seconds` (default 60 s) of every kept recording is analyzed. This eliminates the tele-secretary/robot announcements that open phone calls and targets real human
speech (see [enrollment-and-persistence.md](enrollment-and-persistence.md)).

## Channel decision

| `channel_mode` | Behaviour |
|---|---|
| `mono` | All channels are merged according to the `mono_merge` method (`mean` is a per-sample average; `energy_select` picks the louder channel in every `merge_window_seconds` window). |
| `split_channels` | Each channel becomes an independent `AudioStream`. |
| `auto` | Splits the channels when there are exactly two and `prefer_channel_separation=true`; otherwise merges to mono. |

With `energy_select` merging, speech on the other channel survives even when one channel is silent or intermittent; crosstalk stays inside a single stream without relying on channel separation.

`channel_mode=auto` merges only strongly **positively** correlated stereo channels (stereo channels whose waveform correlation is at least `0.95`, and non-finite correlation counts as separable).
Anti-phase or weakly correlated channels are processed separately; this prevents phase cancellation caused by mono downmixing.

When stereo separation is performed, diarization is skipped; the channels are already a physical speaker separation. Enrollment, embed, identify and verify expect a single stream, so with a
multi-channel result the user must choose mono or use `/v1/process`.
