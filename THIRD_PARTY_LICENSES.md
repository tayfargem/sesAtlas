# Third-party software and model notices

This file is an engineering summary, not legal advice. Re-check every dependency and model license before production deployment. Model weights and the datasets used to train them can have different terms.

| Component                           | Purpose                                                | License/source                                                                     |
| ----------------------------------- | ------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| NumPy                               | Vector operations                                      | BSD-3-Clause, https://numpy.org                                                    |
| SciPy                               | Resampling and metrics                                 | BSD-3-Clause, https://scipy.org                                                    |
| SoundFile/libsndfile                | Audio I/O                                              | BSD-3-Clause / LGPL-2.1, https://python-soundfile.readthedocs.io                   |
| PyYAML                              | Configuration                                          | MIT, https://pyyaml.org                                                            |
| Pydantic                            | Typed configuration/API models                         | MIT, https://github.com/pydantic/pydantic                                          |
| FastAPI / Uvicorn                   | HTTP API                                               | MIT / BSD-3-Clause                                                                 |
| FAISS                               | Vector search                                          | MIT, https://github.com/facebookresearch/faiss                                     |
| ONNX Runtime                        | Local inference runtime                                | MIT, https://github.com/microsoft/onnxruntime                                      |
| sherpa-onnx                         | Offline diarization runtime                            | Apache-2.0, https://github.com/k2-fsa/sherpa-onnx                                  |
| Silero VAD code and model           | Voice activity detection                               | MIT, https://github.com/snakers4/silero-vad                                        |
| ReDimNet2 code and released weights | Speaker embedding                                      | MIT, https://github.com/PalabraAI/redimnet2                                        |
| 3D-Speaker / CAM++                  | Speaker embedding                                      | Apache-2.0, https://github.com/modelscope/3D-Speaker                               |
| SpeechBrain / spkrec-ecapa-voxceleb | ECAPA embedding                                        | Apache-2.0, https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb               |
| pyannote segmentation 3.0           | Diarization segmentation model                         | MIT, https://huggingface.co/pyannote/segmentation-3.0                              |
| FunASR                              | Emotion2Vec inference toolkit                          | MIT, https://github.com/modelscope/FunASR                                          |
| Emotion2Vec+ Base/Large             | Acoustic emotion recognition model                     | FunASR model license; review before production, https://huggingface.co/emotion2vec |
| Antalia-2 Mini                      | Turkish text-to-speech model (code, weights, normalizer) | Apache-2.0, https://huggingface.co/cloud0day3/antalia-mini                        |
| cmudict                             | Grapheme-to-phoneme dictionary used by Antalia-2 Mini  | BSD-2-Clause, https://github.com/cmusphinx/cmudict                                 |
| CREMA-D                             | SER smoke-test source data (downloaded, not committed) | ODbL-1.0, https://github.com/CheyneyComputerScience/CREMA-D                        |

The downloader writes resolved revisions and SHA-256 hashes to `models/model-manifest.json`.
The Rev.ai Reverb diarization model is deliberately not used because its public license is restricted to non-production uses.

VoxCeleb, CN-Celeb, 3D-Speaker and other training datasets have their own access and usage conditions. A permissive code/checkpoint license does not replace a legal review of training data provenance for a particular commercial deployment.
