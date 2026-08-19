* Add Core Packages: Inject funasr, modelscope, soundfile, and numpy into Python 3.12 dependencies.
* Create Modular Interface: Build sentiment_analyzer.py exposing a single analyze_audio(file_path) function.
* Configure Local Inference: Initialize iic/emotion2vec_base_finetuned with disable_update=True for offline execution.
* Preprocess Telephony Waves: Handle dual-channel/stereo separation and enforce a 16kHz sampling rate baseline.
* Standardize Payload Output: Return a clean dictionary containing dominant_sentiment and raw confidence_scores.
* Implement Exception Handling: Wrap the inference execution block to catch corrupt audio arrays safely.

