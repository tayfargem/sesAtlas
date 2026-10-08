# Test Coverage Report

Generated: 2026-10-08 05:00 (local) — line coverage, worst first within each group.
Branch-aware total: 84.3%.
Regenerate with `make coverage`; the Coverage CI workflow refreshes these pages
as an artifact whenever the tests or the source under test change.

Overall line coverage per package:

| Package | Covered | Statements | Coverage |
|---|---:|---:|---:|
| sa_app | 5399 | 6424 | 84.0% |
| sa_emotion | 235 | 269 | 87.4% |
| sa_stt | 171 | 195 | 87.7% |
| sa_speaker | 2953 | 3248 | 90.9% |
| sa_core | 599 | 647 | 92.6% |
| sa_tts | 19 | 19 | 100.0% |

## sa_app — 84.0%

### cli — 61.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| cli/main.py | 138 | 226 | 61.1% |
| cli/__init__.py | 0 | 0 | 100.0% |

### benchmark — 78.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| benchmark/emotion.py | 34 | 87 | 39.1% |
| benchmark/store.py | 77 | 91 | 84.6% |
| benchmark/comparison.py | 40 | 47 | 85.1% |
| benchmark/diarization.py | 32 | 36 | 88.9% |
| benchmark/runner.py | 129 | 135 | 95.6% |
| benchmark/__init__.py | 3 | 3 | 100.0% |

### api/routers — 79.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/routers/enrollment.py | 181 | 255 | 71.0% |
| api/routers/ui.py | 1193 | 1553 | 76.8% |
| api/routers/analysis.py | 263 | 324 | 81.2% |
| api/routers/speakers.py | 194 | 218 | 89.0% |
| api/routers/sources.py | 178 | 200 | 89.0% |
| api/routers/system.py | 134 | 150 | 89.3% |
| api/routers/audit.py | 11 | 12 | 91.7% |
| api/routers/__init__.py | 0 | 0 | 100.0% |
| api/routers/playback.py | 20 | 20 | 100.0% |
| api/routers/stt.py | 14 | 14 | 100.0% |

### application — 88.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| application/source_resolution.py | 39 | 45 | 86.7% |
| application/benchmark_sampling.py | 99 | 114 | 86.8% |
| application/benchmark_config.py | 23 | 25 | 92.0% |
| application/benchmark_sources.py | 15 | 15 | 100.0% |

### api — 88.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/local_path_picker.py | 2 | 20 | 10.0% |
| api/__init__.py | 8 | 15 | 53.3% |
| api/instance_guard.py | 39 | 57 | 68.4% |
| api/inference_worker.py | 73 | 97 | 75.3% |
| api/benchmark_runs.py | 164 | 214 | 76.6% |
| api/exception_handlers.py | 47 | 57 | 82.5% |
| api/helpers.py | 44 | 52 | 84.6% |
| api/workflows.py | 119 | 140 | 85.0% |
| api/inference_executor.py | 198 | 210 | 94.3% |
| api/decision_audit.py | 52 | 55 | 94.5% |
| api/serializers.py | 27 | 28 | 96.4% |
| api/playback.py | 73 | 75 | 97.3% |
| api/app.py | 176 | 180 | 97.8% |
| api/persistent_jobs.py | 56 | 57 | 98.2% |
| api/analysis.py | 61 | 62 | 98.4% |
| api/audit.py | 12 | 12 | 100.0% |
| api/auth.py | 17 | 17 | 100.0% |
| api/jobs.py | 165 | 165 | 100.0% |
| api/rate_limit.py | 19 | 19 | 100.0% |
| api/runtime.py | 32 | 32 | 100.0% |
| api/source_inventory.py | 19 | 19 | 100.0% |

### streaming — 88.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| streaming/live_stream.py | 95 | 107 | 88.8% |
| streaming/__init__.py | 0 | 0 | 100.0% |

### orchestration — 90.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| orchestration/emotion_factory.py | 22 | 27 | 81.5% |
| orchestration/services.py | 29 | 30 | 96.7% |
| orchestration/__init__.py | 3 | 3 | 100.0% |

### config — 91.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/loader.py | 113 | 130 | 86.9% |
| config/__init__.py | 3 | 3 | 100.0% |
| config/assembly.py | 53 | 53 | 100.0% |
| config/models.py | 3 | 3 | 100.0% |

### ui — 92.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| ui/advanced_settings.py | 165 | 178 | 92.7% |
| ui/i18n.py | 40 | 43 | 93.0% |
| ui/__init__.py | 0 | 0 | 100.0% |

### sa_app — 94.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| resources.py | 73 | 79 | 92.4% |
| data_sources.py | 403 | 434 | 92.9% |
| audio_duration.py | 25 | 26 | 96.2% |
| data_source_analysis.py | 106 | 109 | 97.2% |
| __init__.py | 1 | 1 | 100.0% |
| record_filters.py | 40 | 40 | 100.0% |
| versions.py | 5 | 5 | 100.0% |

## sa_emotion — 87.4%

### sa_emotion — 87.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| emotion2vec.py | 52 | 75 | 69.3% |
| base.py | 11 | 13 | 84.6% |
| service.py | 100 | 107 | 93.5% |
| fake.py | 16 | 17 | 94.1% |
| config.py | 18 | 19 | 94.7% |
| __init__.py | 7 | 7 | 100.0% |
| types.py | 31 | 31 | 100.0% |

## sa_stt — 87.7%

### sa_stt — 87.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| types.py | 0 | 2 | 0.0% |
| engines.py | 78 | 96 | 81.2% |
| base.py | 21 | 23 | 91.3% |
| service.py | 37 | 39 | 94.9% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 16 | 16 | 100.0% |
| factory.py | 14 | 14 | 100.0% |

## sa_speaker — 90.9%

### embedding — 55.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| embedding/redimnet2.py | 0 | 50 | 0.0% |
| embedding/campplus.py | 27 | 59 | 45.8% |
| embedding/ecapa.py | 28 | 59 | 47.5% |
| embedding/factory.py | 13 | 20 | 65.0% |
| embedding/registry.py | 9 | 13 | 69.2% |
| embedding/base.py | 14 | 16 | 87.5% |
| embedding/fake.py | 20 | 21 | 95.2% |
| embedding/__init__.py | 3 | 3 | 100.0% |
| embedding/windowing.py | 41 | 41 | 100.0% |

### enrollment — 92.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| enrollment/batch.py | 151 | 168 | 89.9% |
| enrollment/gsm.py | 252 | 277 | 91.0% |
| enrollment/service.py | 357 | 390 | 91.5% |
| enrollment/centroids.py | 52 | 55 | 94.5% |
| enrollment/coherence.py | 79 | 80 | 98.8% |
| enrollment/dedup.py | 96 | 97 | 99.0% |
| enrollment/__init__.py | 5 | 5 | 100.0% |
| enrollment/run_recorder.py | 20 | 20 | 100.0% |

### search — 93.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| search/factory.py | 32 | 37 | 86.5% |
| search/numpy_search.py | 92 | 101 | 91.1% |
| search/base.py | 88 | 95 | 92.6% |
| search/faiss_search.py | 259 | 273 | 94.9% |
| search/__init__.py | 2 | 2 | 100.0% |

### sa_speaker — 96.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| speaker_engine.py | 179 | 199 | 89.9% |
| matching.py | 149 | 157 | 94.9% |
| config.py | 232 | 242 | 95.9% |
| identification.py | 58 | 59 | 98.3% |
| __init__.py | 12 | 12 | 100.0% |
| calibration.py | 47 | 47 | 100.0% |
| types.py | 247 | 247 | 100.0% |

### persistence — 96.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| persistence/database.py | 51 | 57 | 89.5% |
| persistence/speaker_repository.py | 336 | 344 | 97.7% |
| persistence/__init__.py | 2 | 2 | 100.0% |

## sa_core — 92.6%

### vad — 77.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| vad/silero_vad.py | 40 | 53 | 75.5% |
| vad/base.py | 8 | 10 | 80.0% |
| vad/__init__.py | 10 | 12 | 83.3% |

### diarization — 85.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| diarization/base.py | 6 | 8 | 75.0% |
| diarization/sherpa_diarizer.py | 48 | 60 | 80.0% |
| diarization/__init__.py | 16 | 19 | 84.2% |
| diarization/postprocess.py | 29 | 29 | 100.0% |

### utils — 93.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| utils/normalization.py | 13 | 15 | 86.7% |
| utils/model_manifest.py | 24 | 26 | 92.3% |
| utils/speaker_ids.py | 32 | 34 | 94.1% |
| utils/__init__.py | 2 | 2 | 100.0% |
| utils/device.py | 15 | 15 | 100.0% |
| utils/request_context.py | 2 | 2 | 100.0% |
| utils/speaker_tags.py | 3 | 3 | 100.0% |

### audio — 96.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio/loader.py | 15 | 17 | 88.2% |
| audio/preprocessor.py | 85 | 89 | 95.5% |
| audio/__init__.py | 5 | 5 | 100.0% |
| audio/analysis.py | 38 | 38 | 100.0% |
| audio/g711.py | 38 | 38 | 100.0% |
| audio/slicing.py | 6 | 6 | 100.0% |

### config — 97.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/models.py | 79 | 81 | 97.5% |
| config/__init__.py | 2 | 2 | 100.0% |

### sa_core — 100.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| __init__.py | 0 | 0 | 100.0% |
| exceptions.py | 35 | 35 | 100.0% |
| types.py | 48 | 48 | 100.0% |

## sa_tts — 100.0%

### sa_tts — 100.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| __init__.py | 2 | 2 | 100.0% |
| config.py | 17 | 17 | 100.0% |
