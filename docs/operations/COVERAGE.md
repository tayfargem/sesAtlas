# Test Coverage Report

Generated: 2026-10-17 18:48 (local) — line coverage, worst first within each group.
Branch-aware total: 85.3%.
Regenerate with `make coverage`; the Coverage CI workflow refreshes these pages
as an artifact whenever the tests or the source under test change.

Overall line coverage per package:

| Package | Covered | Statements | Coverage |
|---|---:|---:|---:|
| sa_app | 6750 | 7855 | 85.9% |
| sa_emotion | 284 | 330 | 86.1% |
| sa_speaker | 3511 | 3901 | 90.0% |
| sa_stt | 198 | 217 | 91.2% |
| sa_core | 858 | 935 | 91.8% |
| sa_tts | 170 | 174 | 97.7% |

## sa_app — 85.9%

### cli — 61.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| cli/main.py | 138 | 226 | 61.1% |
| cli/__init__.py | 0 | 0 | 100.0% |

### benchmark — 81.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| benchmark/emotion.py | 34 | 87 | 39.1% |
| benchmark/store.py | 77 | 91 | 84.6% |
| benchmark/comparison.py | 40 | 47 | 85.1% |
| benchmark/diarization.py | 32 | 36 | 88.9% |
| benchmark/two_speaker.py | 43 | 47 | 91.5% |
| benchmark/runner.py | 154 | 160 | 96.2% |
| benchmark/__init__.py | 3 | 3 | 100.0% |

### api/routers — 82.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/routers/ui.py | 1477 | 1869 | 79.0% |
| api/routers/analysis.py | 290 | 358 | 81.0% |
| api/routers/enrollment.py | 219 | 253 | 86.6% |
| api/routers/sources.py | 165 | 186 | 88.7% |
| api/routers/speakers.py | 212 | 236 | 89.8% |
| api/routers/system.py | 143 | 157 | 91.1% |
| api/routers/audit.py | 11 | 12 | 91.7% |
| api/routers/imports.py | 60 | 65 | 92.3% |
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

### api — 90.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api/__init__.py | 8 | 15 | 53.3% |
| api/instance_guard.py | 57 | 77 | 74.0% |
| api/inference_worker.py | 90 | 115 | 78.3% |
| api/benchmark_runs.py | 179 | 228 | 78.5% |
| api/helpers.py | 44 | 52 | 84.6% |
| api/workflows.py | 164 | 192 | 85.4% |
| api/reruns.py | 134 | 155 | 86.5% |
| api/local_path_picker.py | 26 | 29 | 89.7% |
| api/exception_handlers.py | 61 | 68 | 89.7% |
| api/inference_executor.py | 238 | 255 | 93.3% |
| api/decision_audit.py | 70 | 74 | 94.6% |
| api/app.py | 191 | 201 | 95.0% |
| api/jobs.py | 257 | 268 | 95.9% |
| api/job_configs.py | 168 | 174 | 96.6% |
| api/serializers.py | 34 | 35 | 97.1% |
| api/playback.py | 73 | 75 | 97.3% |
| api/analysis.py | 63 | 64 | 98.4% |
| api/persistent_jobs.py | 67 | 68 | 98.5% |
| api/audit.py | 12 | 12 | 100.0% |
| api/auth.py | 19 | 19 | 100.0% |
| api/catalog_gate.py | 36 | 36 | 100.0% |
| api/rate_limit.py | 21 | 21 | 100.0% |
| api/runtime.py | 32 | 32 | 100.0% |
| api/source_inventory.py | 20 | 20 | 100.0% |

### orchestration — 90.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| orchestration/emotion_factory.py | 22 | 27 | 81.5% |
| orchestration/services.py | 32 | 33 | 97.0% |
| orchestration/__init__.py | 3 | 3 | 100.0% |

### ui — 91.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| ui/advanced_settings.py | 186 | 205 | 90.7% |
| ui/i18n.py | 40 | 43 | 93.0% |
| ui/__init__.py | 0 | 0 | 100.0% |

### config — 91.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/loader.py | 113 | 130 | 86.9% |
| config/__init__.py | 3 | 3 | 100.0% |
| config/assembly.py | 67 | 67 | 100.0% |
| config/models.py | 3 | 3 | 100.0% |

### sa_app — 92.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio_import.py | 137 | 163 | 84.0% |
| resources.py | 73 | 79 | 92.4% |
| data_sources.py | 404 | 435 | 92.9% |
| audio_duration.py | 25 | 26 | 96.2% |
| data_source_analysis.py | 106 | 109 | 97.2% |
| __init__.py | 1 | 1 | 100.0% |
| record_filters.py | 40 | 40 | 100.0% |
| versions.py | 5 | 5 | 100.0% |

## sa_emotion — 86.1%

### sa_emotion — 86.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| emotion2vec.py | 75 | 109 | 68.8% |
| base.py | 13 | 16 | 81.2% |
| fake.py | 16 | 17 | 94.1% |
| service.py | 124 | 131 | 94.7% |
| config.py | 18 | 19 | 94.7% |
| __init__.py | 7 | 7 | 100.0% |
| types.py | 31 | 31 | 100.0% |

## sa_speaker — 90.0%

### embedding — 65.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| embedding/campplus.py | 48 | 97 | 49.5% |
| embedding/redimnet2.py | 54 | 94 | 57.4% |
| embedding/ecapa.py | 64 | 106 | 60.4% |
| embedding/factory.py | 13 | 20 | 65.0% |
| embedding/registry.py | 9 | 13 | 69.2% |
| embedding/base.py | 14 | 16 | 87.5% |
| embedding/fake.py | 20 | 21 | 95.2% |
| embedding/windowing.py | 56 | 57 | 98.2% |
| embedding/__init__.py | 3 | 3 | 100.0% |

### enrollment — 90.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| enrollment/owner.py | 93 | 113 | 82.3% |
| enrollment/service.py | 507 | 572 | 88.6% |
| enrollment/batch.py | 168 | 185 | 90.8% |
| enrollment/gsm.py | 276 | 301 | 91.7% |
| enrollment/centroids.py | 52 | 55 | 94.5% |
| enrollment/coherence.py | 79 | 80 | 98.8% |
| enrollment/dedup.py | 94 | 95 | 98.9% |
| enrollment/__init__.py | 6 | 6 | 100.0% |
| enrollment/run_recorder.py | 20 | 20 | 100.0% |

### search — 93.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| search/factory.py | 32 | 37 | 86.5% |
| search/numpy_search.py | 98 | 107 | 91.6% |
| search/base.py | 97 | 104 | 93.3% |
| search/faiss_search.py | 289 | 307 | 94.1% |
| search/__init__.py | 2 | 2 | 100.0% |

### sa_speaker — 95.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| speaker_engine.py | 224 | 258 | 86.8% |
| cohort.py | 18 | 19 | 94.7% |
| matching.py | 151 | 159 | 95.0% |
| config.py | 240 | 250 | 96.0% |
| identification.py | 58 | 59 | 98.3% |
| __init__.py | 12 | 12 | 100.0% |
| calibration.py | 47 | 47 | 100.0% |
| types.py | 266 | 266 | 100.0% |

### persistence — 95.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| persistence/database.py | 53 | 60 | 88.3% |
| persistence/speaker_repository.py | 346 | 358 | 96.6% |
| persistence/__init__.py | 2 | 2 | 100.0% |

## sa_stt — 91.2%

### sa_stt — 91.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| types.py | 0 | 2 | 0.0% |
| engines.py | 114 | 129 | 88.4% |
| base.py | 21 | 23 | 91.3% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 16 | 16 | 100.0% |
| factory.py | 14 | 14 | 100.0% |
| service.py | 28 | 28 | 100.0% |

## sa_core — 91.8%

### vad — 72.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| vad/silero_vad.py | 60 | 88 | 68.2% |
| vad/base.py | 8 | 10 | 80.0% |
| vad/__init__.py | 12 | 12 | 100.0% |

### media — 86.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| media/download.py | 56 | 65 | 86.2% |
| media/__init__.py | 2 | 2 | 100.0% |

### diarization — 90.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| diarization/base.py | 6 | 8 | 75.0% |
| diarization/__init__.py | 16 | 19 | 84.2% |
| diarization/sherpa_diarizer.py | 76 | 88 | 86.4% |
| diarization/refine.py | 31 | 32 | 96.9% |
| diarization/postprocess.py | 43 | 44 | 97.7% |

### audio — 95.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio/loader.py | 15 | 17 | 88.2% |
| audio/transcode.py | 64 | 70 | 91.4% |
| audio/preprocessor.py | 91 | 95 | 95.8% |
| audio/__init__.py | 6 | 6 | 100.0% |
| audio/analysis.py | 38 | 38 | 100.0% |
| audio/g711.py | 38 | 38 | 100.0% |
| audio/slicing.py | 6 | 6 | 100.0% |

### utils — 95.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| utils/normalization.py | 13 | 15 | 86.7% |
| utils/speaker_ids.py | 32 | 34 | 94.1% |
| utils/model_manifest.py | 19 | 20 | 95.0% |
| utils/__init__.py | 3 | 3 | 100.0% |
| utils/artifacts.py | 28 | 28 | 100.0% |
| utils/device.py | 15 | 15 | 100.0% |
| utils/request_context.py | 2 | 2 | 100.0% |
| utils/speaker_tags.py | 3 | 3 | 100.0% |

### config — 97.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config/models.py | 85 | 87 | 97.7% |
| config/__init__.py | 2 | 2 | 100.0% |

### sa_core — 100.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| __init__.py | 0 | 0 | 100.0% |
| exceptions.py | 38 | 38 | 100.0% |
| types.py | 50 | 50 | 100.0% |

## sa_tts — 97.7%

### sa_tts — 97.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| engines.py | 51 | 54 | 94.4% |
| base.py | 24 | 25 | 96.0% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 30 | 30 | 100.0% |
| factory.py | 10 | 10 | 100.0% |
| service.py | 50 | 50 | 100.0% |
