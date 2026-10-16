# Test Coverage Report

Generated: 2026-10-16 18:12 (local) — line coverage, worst first within each group.
Branch-aware total: 85.0%.
Regenerate with `make coverage`; the Coverage CI workflow refreshes these pages
as an artifact whenever the tests or the source under test change.

Overall line coverage per package:

| Package | Covered | Statements | Coverage |
|---|---:|---:|---:|
| sa_stt | 221 | 257 | 86.0% |
| sa_app | 6342 | 7366 | 86.1% |
| sa_emotion | 249 | 283 | 88.0% |
| sa_speaker | 3309 | 3745 | 88.4% |
| sa_core | 665 | 709 | 93.8% |
| sa_tts | 164 | 170 | 96.5% |

## sa_stt — 86.0%

### sa_stt — 86.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| types.py | 0 | 2 | 0.0% |
| engines.py | 128 | 158 | 81.0% |
| base.py | 21 | 23 | 91.3% |
| service.py | 37 | 39 | 94.9% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 16 | 16 | 100.0% |
| factory.py | 14 | 14 | 100.0% |

## sa_app — 86.1%

### cli — 61.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| cli/main.py | 138 | 226 | 61.1% |
| cli/__init__.py | 0 | 0 | 100.0% |

### benchmark — 80.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| benchmark/emotion.py | 34 | 87 | 39.1% |
| benchmark/store.py | 77 | 91 | 84.6% |
| benchmark/comparison.py | 40 | 47 | 85.1% |
| benchmark/diarization.py | 32 | 36 | 88.9% |
| benchmark/two_speaker.py | 43 | 47 | 91.5% |
| benchmark/runner.py | 136 | 142 | 95.8% |
| benchmark/__init__.py | 3 | 3 | 100.0% |

### api/routers — 82.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/routers/ui.py | 1363 | 1726 | 79.0% |
| api/routers/analysis.py | 290 | 358 | 81.0% |
| api/routers/enrollment.py | 219 | 253 | 86.6% |
| api/routers/sources.py | 165 | 186 | 88.7% |
| api/routers/speakers.py | 212 | 236 | 89.8% |
| api/routers/system.py | 141 | 155 | 91.0% |
| api/routers/audit.py | 11 | 12 | 91.7% |
| api/routers/__init__.py | 0 | 0 | 100.0% |
| api/routers/playback.py | 20 | 20 | 100.0% |
| api/routers/stt.py | 14 | 14 | 100.0% |
| api/routers/tts.py | 15 | 15 | 100.0% |

### streaming — 87.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| streaming/live_stream.py | 101 | 115 | 87.8% |
| streaming/__init__.py | 0 | 0 | 100.0% |

### application — 88.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| application/benchmark_sampling.py | 99 | 114 | 86.8% |
| application/source_resolution.py | 41 | 47 | 87.2% |
| application/benchmark_config.py | 23 | 25 | 92.0% |
| application/benchmark_sources.py | 15 | 15 | 100.0% |

### orchestration — 90.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| orchestration/emotion_factory.py | 22 | 27 | 81.5% |
| orchestration/services.py | 32 | 33 | 97.0% |
| orchestration/__init__.py | 3 | 3 | 100.0% |

### api — 90.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/__init__.py | 8 | 15 | 53.3% |
| api/instance_guard.py | 57 | 77 | 74.0% |
| api/inference_worker.py | 90 | 115 | 78.3% |
| api/benchmark_runs.py | 179 | 228 | 78.5% |
| api/helpers.py | 44 | 52 | 84.6% |
| api/workflows.py | 158 | 186 | 84.9% |
| api/reruns.py | 134 | 155 | 86.5% |
| api/local_path_picker.py | 26 | 29 | 89.7% |
| api/exception_handlers.py | 61 | 68 | 89.7% |
| api/inference_executor.py | 238 | 255 | 93.3% |
| api/decision_audit.py | 70 | 74 | 94.6% |
| api/app.py | 184 | 191 | 96.3% |
| api/job_configs.py | 168 | 174 | 96.6% |
| api/serializers.py | 29 | 30 | 96.7% |
| api/playback.py | 73 | 75 | 97.3% |
| api/analysis.py | 63 | 64 | 98.4% |
| api/persistent_jobs.py | 67 | 68 | 98.5% |
| api/audit.py | 12 | 12 | 100.0% |
| api/auth.py | 19 | 19 | 100.0% |
| api/catalog_gate.py | 31 | 31 | 100.0% |
| api/jobs.py | 232 | 232 | 100.0% |
| api/rate_limit.py | 21 | 21 | 100.0% |
| api/runtime.py | 32 | 32 | 100.0% |
| api/source_inventory.py | 20 | 20 | 100.0% |

### config — 91.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/loader.py | 113 | 130 | 86.9% |
| config/__init__.py | 3 | 3 | 100.0% |
| config/assembly.py | 59 | 59 | 100.0% |
| config/models.py | 3 | 3 | 100.0% |

### ui — 93.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| ui/i18n.py | 40 | 43 | 93.0% |
| ui/advanced_settings.py | 166 | 178 | 93.3% |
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

## sa_emotion — 88.0%

### sa_emotion — 88.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| emotion2vec.py | 52 | 75 | 69.3% |
| base.py | 11 | 13 | 84.6% |
| fake.py | 16 | 17 | 94.1% |
| service.py | 114 | 121 | 94.2% |
| config.py | 18 | 19 | 94.7% |
| __init__.py | 7 | 7 | 100.0% |
| types.py | 31 | 31 | 100.0% |

## sa_speaker — 88.4%

### embedding — 46.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| embedding/redimnet2.py | 0 | 76 | 0.0% |
| embedding/campplus.py | 29 | 84 | 34.5% |
| embedding/ecapa.py | 30 | 85 | 35.3% |
| embedding/factory.py | 13 | 20 | 65.0% |
| embedding/registry.py | 9 | 13 | 69.2% |
| embedding/base.py | 14 | 16 | 87.5% |
| embedding/fake.py | 20 | 21 | 95.2% |
| embedding/windowing.py | 56 | 57 | 98.2% |
| embedding/__init__.py | 3 | 3 | 100.0% |

### enrollment — 90.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| enrollment/owner.py | 83 | 99 | 83.8% |
| enrollment/service.py | 490 | 554 | 88.4% |
| enrollment/batch.py | 151 | 168 | 89.9% |
| enrollment/gsm.py | 252 | 277 | 91.0% |
| enrollment/centroids.py | 52 | 55 | 94.5% |
| enrollment/coherence.py | 79 | 80 | 98.8% |
| enrollment/dedup.py | 96 | 97 | 99.0% |
| enrollment/__init__.py | 6 | 6 | 100.0% |
| enrollment/run_recorder.py | 20 | 20 | 100.0% |

### search — 93.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| search/factory.py | 32 | 37 | 86.5% |
| search/numpy_search.py | 98 | 107 | 91.6% |
| search/base.py | 97 | 104 | 93.3% |
| search/faiss_search.py | 267 | 281 | 95.0% |
| search/__init__.py | 2 | 2 | 100.0% |

### sa_speaker — 94.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| speaker_engine.py | 224 | 258 | 86.8% |
| cohort.py | 18 | 19 | 94.7% |
| matching.py | 151 | 159 | 95.0% |
| config.py | 234 | 244 | 95.9% |
| identification.py | 58 | 59 | 98.3% |
| __init__.py | 12 | 12 | 100.0% |
| calibration.py | 47 | 47 | 100.0% |
| types.py | 265 | 265 | 100.0% |

### persistence — 95.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| persistence/database.py | 53 | 60 | 88.3% |
| persistence/speaker_repository.py | 346 | 358 | 96.6% |
| persistence/__init__.py | 2 | 2 | 100.0% |

## sa_core — 93.8%

### vad — 80.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| vad/silero_vad.py | 40 | 53 | 75.5% |
| vad/base.py | 8 | 10 | 80.0% |
| vad/__init__.py | 12 | 12 | 100.0% |

### diarization — 90.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| diarization/base.py | 6 | 8 | 75.0% |
| diarization/__init__.py | 16 | 19 | 84.2% |
| diarization/sherpa_diarizer.py | 51 | 60 | 85.0% |
| diarization/refine.py | 31 | 32 | 96.9% |
| diarization/postprocess.py | 43 | 44 | 97.7% |

### utils — 94.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| utils/normalization.py | 13 | 15 | 86.7% |
| utils/speaker_ids.py | 32 | 34 | 94.1% |
| utils/model_manifest.py | 25 | 26 | 96.2% |
| utils/__init__.py | 2 | 2 | 100.0% |
| utils/device.py | 15 | 15 | 100.0% |
| utils/request_context.py | 2 | 2 | 100.0% |
| utils/speaker_tags.py | 3 | 3 | 100.0% |

### audio — 97.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio/loader.py | 15 | 17 | 88.2% |
| audio/preprocessor.py | 91 | 95 | 95.8% |
| audio/__init__.py | 5 | 5 | 100.0% |
| audio/analysis.py | 38 | 38 | 100.0% |
| audio/g711.py | 38 | 38 | 100.0% |
| audio/slicing.py | 6 | 6 | 100.0% |

### config — 97.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/models.py | 83 | 85 | 97.6% |
| config/__init__.py | 2 | 2 | 100.0% |

### sa_core — 100.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| __init__.py | 0 | 0 | 100.0% |
| exceptions.py | 38 | 38 | 100.0% |
| types.py | 50 | 50 | 100.0% |

## sa_tts — 96.5%

### sa_tts — 96.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| engines.py | 36 | 40 | 90.0% |
| base.py | 24 | 25 | 96.0% |
| service.py | 59 | 60 | 98.3% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 30 | 30 | 100.0% |
| factory.py | 10 | 10 | 100.0% |
