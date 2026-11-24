# Test Coverage Report

Generated: 2026-11-24 16:26 (local) — line coverage, worst first within each group.
Branch-aware total: 87.3%.
Regenerate with `make coverage`; the Coverage CI workflow refreshes these pages
as an artifact whenever the tests or the source under test change.

Overall line coverage per package:

| Package | Covered | Statements | Coverage |
|---|---:|---:|---:|
| sa_app | 7167 | 8209 | 87.3% |
| sa_core | 1240 | 1362 | 91.0% |
| sa_stt | 192 | 208 | 92.3% |
| sa_speaker | 4099 | 4432 | 92.5% |
| sa_emotion | 346 | 363 | 95.3% |
| sa_tts | 164 | 167 | 98.2% |

## sa_app — 87.3%

### streaming — 80.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| streaming\live_stream.py | 84 | 105 | 80.0% |
| streaming\__init__.py | 0 | 0 | 100.0% |

### api\operations — 81.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api\operations\enrollment.py | 175 | 221 | 79.2% |
| api\operations\synthesis.py | 8 | 10 | 80.0% |
| api\operations\analysis.py | 56 | 66 | 84.8% |
| api\operations\__init__.py | 15 | 15 | 100.0% |

### api\routers — 82.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api\routers\ui.py | 1502 | 1886 | 79.6% |
| api\routers\enrollment.py | 186 | 231 | 80.5% |
| api\routers\analysis.py | 289 | 358 | 80.7% |
| api\routers\sources.py | 164 | 184 | 89.1% |
| api\routers\speakers.py | 212 | 236 | 89.8% |
| api\routers\system.py | 142 | 157 | 90.4% |
| api\routers\audit.py | 11 | 12 | 91.7% |
| api\routers\imports.py | 60 | 65 | 92.3% |
| api\routers\__init__.py | 0 | 0 | 100.0% |
| api\routers\playback.py | 20 | 20 | 100.0% |
| api\routers\stt.py | 14 | 14 | 100.0% |
| api\routers\tts.py | 15 | 15 | 100.0% |

### application — 89.5%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| application\benchmark_sampling.py | 99 | 114 | 86.8% |
| application\source_resolution.py | 41 | 47 | 87.2% |
| application\benchmark_config.py | 24 | 24 | 100.0% |
| application\benchmark_sources.py | 15 | 15 | 100.0% |

### api — 89.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| api\__init__.py | 8 | 15 | 53.3% |
| api\benchmark_runs.py | 152 | 201 | 75.6% |
| api\workflows.py | 148 | 194 | 76.3% |
| api\inference_worker.py | 54 | 66 | 81.8% |
| api\helpers.py | 44 | 52 | 84.6% |
| api\instance_guard.py | 66 | 77 | 85.7% |
| api\reruns.py | 137 | 159 | 86.2% |
| api\local_path_picker.py | 26 | 29 | 89.7% |
| api\exception_handlers.py | 61 | 68 | 89.7% |
| api\inference_executor.py | 272 | 298 | 91.3% |
| api\jobs.py | 260 | 278 | 93.5% |
| api\decision_audit.py | 70 | 74 | 94.6% |
| api\app.py | 196 | 205 | 95.6% |
| api\job_configs.py | 168 | 174 | 96.6% |
| api\serializers.py | 34 | 35 | 97.1% |
| api\playback.py | 73 | 75 | 97.3% |
| api\analysis.py | 64 | 65 | 98.5% |
| api\persistent_jobs.py | 67 | 68 | 98.5% |
| api\audit.py | 12 | 12 | 100.0% |
| api\auth.py | 18 | 18 | 100.0% |
| api\catalog_gate.py | 36 | 36 | 100.0% |
| api\rate_limit.py | 21 | 21 | 100.0% |
| api\runtime.py | 35 | 35 | 100.0% |
| api\source_inventory.py | 20 | 20 | 100.0% |

### orchestration — 89.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| orchestration\emotion_factory.py | 17 | 22 | 77.3% |
| orchestration\services.py | 33 | 34 | 97.1% |
| orchestration\__init__.py | 3 | 3 | 100.0% |

### sa_app — 91.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio_import.py | 158 | 189 | 83.6% |
| resources.py | 72 | 79 | 91.1% |
| data_sources.py | 399 | 430 | 92.8% |
| audio_duration.py | 25 | 26 | 96.2% |
| data_source_analysis.py | 106 | 109 | 97.2% |
| __init__.py | 1 | 1 | 100.0% |
| record_filters.py | 40 | 40 | 100.0% |
| versions.py | 5 | 5 | 100.0% |

### config — 92.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config\loader.py | 120 | 136 | 88.2% |
| config\__init__.py | 3 | 3 | 100.0% |
| config\assembly.py | 73 | 73 | 100.0% |
| config\models.py | 3 | 3 | 100.0% |

### benchmark — 93.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| benchmark\store.py | 77 | 91 | 84.6% |
| benchmark\two_speaker.py | 28 | 32 | 87.5% |
| benchmark\diarization.py | 32 | 36 | 88.9% |
| benchmark\comparison.py | 37 | 41 | 90.2% |
| benchmark\runner.py | 154 | 160 | 96.2% |
| benchmark\emotion.py | 84 | 87 | 96.6% |
| benchmark\__init__.py | 3 | 3 | 100.0% |
| benchmark\channel_role.py | 67 | 67 | 100.0% |

### ui — 94.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| ui\advanced_settings.py | 188 | 200 | 94.0% |
| ui\i18n.py | 41 | 43 | 95.3% |
| ui\__init__.py | 0 | 0 | 100.0% |

### cli — 99.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| cli\main.py | 224 | 226 | 99.1% |
| cli\__init__.py | 0 | 0 | 100.0% |

## sa_core — 91.0%

### diarization — 82.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| diarization\nemo_diarizer.py | 74 | 102 | 72.5% |
| diarization\base.py | 6 | 8 | 75.0% |
| diarization\pyannote_diarizer.py | 72 | 96 | 75.0% |
| diarization\sherpa_diarizer.py | 77 | 88 | 87.5% |
| diarization\__init__.py | 22 | 25 | 88.0% |
| diarization\refine.py | 31 | 32 | 96.9% |
| diarization\postprocess.py | 43 | 44 | 97.7% |

### media — 86.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| media\download.py | 56 | 65 | 86.2% |
| media\__init__.py | 2 | 2 | 100.0% |

### audio — 93.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| audio\transcode.py | 56 | 70 | 80.0% |
| audio\loader.py | 15 | 17 | 88.2% |
| audio\preprocessor.py | 97 | 100 | 97.0% |
| audio\__init__.py | 7 | 7 | 100.0% |
| audio\analysis.py | 38 | 38 | 100.0% |
| audio\files.py | 6 | 6 | 100.0% |
| audio\g711.py | 38 | 38 | 100.0% |
| audio\slicing.py | 6 | 6 | 100.0% |

### vad — 93.7%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| vad\base.py | 8 | 10 | 80.0% |
| vad\__init__.py | 19 | 21 | 90.5% |
| vad\firered_vad.py | 65 | 70 | 92.9% |
| vad\silero_vad.py | 83 | 88 | 94.3% |
| vad\ten_vad.py | 91 | 96 | 94.8% |
| vad\placeholders.py | 15 | 15 | 100.0% |

### utils — 97.8%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| utils\model_manifest.py | 19 | 20 | 95.0% |
| utils\speaker_ids.py | 39 | 41 | 95.1% |
| utils\__init__.py | 3 | 3 | 100.0% |
| utils\artifacts.py | 35 | 35 | 100.0% |
| utils\device.py | 15 | 15 | 100.0% |
| utils\normalization.py | 19 | 19 | 100.0% |
| utils\request_context.py | 2 | 2 | 100.0% |
| utils\speaker_tags.py | 1 | 1 | 100.0% |

### config — 97.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| config\models.py | 90 | 92 | 97.8% |
| config\__init__.py | 2 | 2 | 100.0% |

### sa_core — 100.0%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| __init__.py | 0 | 0 | 100.0% |
| exceptions.py | 38 | 38 | 100.0% |
| types.py | 50 | 50 | 100.0% |

## sa_stt — 92.3%

### sa_stt — 92.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| engines.py | 114 | 129 | 88.4% |
| base.py | 19 | 20 | 95.0% |
| __init__.py | 5 | 5 | 100.0% |
| config.py | 16 | 16 | 100.0% |
| factory.py | 14 | 14 | 100.0% |
| service.py | 24 | 24 | 100.0% |

## sa_speaker — 92.5%

### embedding — 87.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| embedding\factory.py | 32 | 62 | 51.6% |
| embedding\registry.py | 9 | 13 | 69.2% |
| embedding\campplus.py | 82 | 97 | 84.5% |
| embedding\base.py | 14 | 16 | 87.5% |
| embedding\fake.py | 21 | 22 | 95.5% |
| embedding\redimnet2.py | 92 | 94 | 97.9% |
| embedding\ecapa.py | 104 | 106 | 98.1% |
| embedding\windowing.py | 56 | 57 | 98.2% |
| embedding\__init__.py | 3 | 3 | 100.0% |

### enrollment — 91.1%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| enrollment\owner.py | 93 | 108 | 86.1% |
| enrollment\service.py | 507 | 572 | 88.6% |
| enrollment\batch.py | 165 | 181 | 91.2% |
| enrollment\gsm.py | 276 | 301 | 91.7% |
| enrollment\centroids.py | 52 | 55 | 94.5% |
| enrollment\coherence.py | 79 | 80 | 98.8% |
| enrollment\dedup.py | 94 | 95 | 98.9% |
| enrollment\__init__.py | 6 | 6 | 100.0% |
| enrollment\run_recorder.py | 20 | 20 | 100.0% |

### search — 93.4%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| search\factory.py | 32 | 37 | 86.5% |
| search\base.py | 97 | 104 | 93.3% |
| search\faiss_search.py | 284 | 303 | 93.7% |
| search\numpy_search.py | 97 | 102 | 95.1% |
| search\__init__.py | 2 | 2 | 100.0% |

### sa_speaker — 93.9%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| speaker_engine.py | 367 | 418 | 87.8% |
| fusion.py | 146 | 161 | 90.7% |
| matching.py | 162 | 174 | 93.1% |
| channel_role.py | 150 | 158 | 94.9% |
| config.py | 276 | 286 | 96.5% |
| __init__.py | 13 | 13 | 100.0% |
| calibration.py | 52 | 52 | 100.0% |
| identification.py | 56 | 56 | 100.0% |
| types.py | 267 | 267 | 100.0% |

### persistence — 95.6%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| persistence\database.py | 53 | 60 | 88.3% |
| persistence\speaker_repository.py | 338 | 349 | 96.8% |
| persistence\__init__.py | 2 | 2 | 100.0% |

## sa_emotion — 95.3%

### sa_emotion — 95.3%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| base.py | 14 | 16 | 87.5% |
| emotion2vec.py | 106 | 112 | 94.6% |
| config.py | 19 | 20 | 95.0% |
| service.py | 143 | 150 | 95.3% |
| fake.py | 24 | 25 | 96.0% |
| __init__.py | 7 | 7 | 100.0% |
| types.py | 33 | 33 | 100.0% |

## sa_tts — 98.2%

### sa_tts — 98.2%

| File | Covered | Statements | Coverage |
|---|---:|---:|---:|
| engines.py | 51 | 54 | 94.4% |
| __init__.py | 5 | 5 | 100.0% |
| base.py | 22 | 22 | 100.0% |
| config.py | 30 | 30 | 100.0% |
| factory.py | 10 | 10 | 100.0% |
| service.py | 46 | 46 | 100.0% |
