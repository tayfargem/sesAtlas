Here is the complete previous response, translated into English.

---

For speaker recognition tasks, the current State-of-the-Art (SOTA) approach has evolved from a simple pipeline of independent modules. Today's landscape features a parallel coexistence of **modular systems** and **end-to-end systems**, with a growing trend toward integrating the strengths of both.

Given your specific **8kHz telephone audio** scenario, low-quality signals demand higher robustness from the system. The most practical and high-performance approach is the **joint optimization of modular systems**.

Here is the complete recommended technology stack based on this approach:

---

### 🎤 1. Voice Activity Detection (VAD)

**Primary Recommendation: FireRedVAD**
This is currently a top-tier industrial-grade SOTA solution. It achieves an F1 score of **97.57%** on multilingual VAD benchmarks, significantly outperforming mainstream alternatives like Silero-VAD.
*   **Parameter Suggestion**: For telephone speech, start with `min_speech_duration_ms=300` and `min_silence_duration_ms=700`, and fine-tune these based on the earlier latency/accuracy trade-off advice.

**Alternative Recommendation: Silero VAD**
If you require a lightweight, low-latency solution, Silero VAD is an excellent choice. It is compact (~2MB), supports multiple languages, and achieves a great balance between accuracy and speed.

---

### 🧬 2. Speaker Embedding Extraction

**Primary Recommendation: ECAPA-TDNN**
This is widely recognized as one of the SOTA models in the speaker recognition field. It emphasizes channel attention, propagation, and aggregation mechanisms to extract more discriminative speaker embeddings (voiceprints).
*   **Operational Suggestion**: Use a pre-trained ECAPA-TDNN model (e.g., trained on VoxCeleb2) and then fine-tune it with your specific 8kHz telephone voice data for optimal results.

**Alternative Recommendation: WavLM + ECAPA-TDNN**
This combination uses the powerful self-supervised pre-trained model WavLM as a front-end feature extractor, followed by ECAPA-TDNN for embedding extraction. This setup generally provides superior robustness in complex, noisy environments but comes with significantly higher computational costs.

---

### 🧩 3. Signature Profiling and Clustering

This step is crucial for converting the extracted embeddings into final speaker labels. There are two main approaches, depending on whether speakers are known in advance:

#### Approach A: Classical Probabilistic Modeling (For Enrollment / Verification Scenarios)
*   **PLDA (Probabilistic Linear Discriminant Analysis)**: This models each embedding as a generative process combining "global mean + speaker-specific factor + noise." In scenarios with a fixed set of known speakers (e.g., employee check-in systems), PLDA is the gold standard for scoring whether two embeddings belong to the same speaker.
*   **Centroid (Centroid / Mean Vector)**: For each enrolled speaker, average all their utterance embeddings to create a single "centroid" vector. During inference, identify a new utterance by measuring its similarity (e.g., cosine similarity) to each enrolled centroid.

#### Approach B: Unsupervised Clustering (For Unknown Speakers / Diarization)
*   **VBx (Variational Bayes x-vector clustering)**: A powerful, Bayesian-inference-based clustering method often combined with PLDA. It uses a Hidden Markov Model (HMM) to model speaker transitions. In authoritative benchmarks like the DIHARD II challenge, VBx has consistently performed as a top-tier baseline.
*   **AHC (Agglomerative Hierarchical Clustering)**: A simpler and more intuitive clustering method. It starts with each segment as its own cluster and iteratively merges the most similar ones. When using PLDA scores as the similarity metric, AHC performs exceptionally well.
*   **DBSCAN**: A density-based clustering algorithm. Its advantage is that it does not require pre-specifying the number of speakers. However, it is highly sensitive to its parameters (neighborhood radius and minimum samples) and is generally less commonly used in audio than AHC or VBx.

---

### 🚀 Cutting-Edge Trend: The Fusion of End-to-End and Modular Approaches

Current research frontiers are actively working to combine the advantages of both system types:

*   **EEND-VC (End-to-End Neural Diarization + Vector Clustering)**: This approach uses a neural network to estimate speaker activity within short local windows. It then employs global clustering to link the "local speaker" identities across different windows. Recent works like **SphereVBx** have further improved performance by refining this clustering stage.
*   **Joint / Unified Training**: The latest research is exploring the **joint training** of multiple modules—such as VAD, embedding extraction, and Overlapped Speech Detection (OSD)—as a single, unified system. This not only simplifies the overall pipeline but also allows each module to cooperate and optimize toward a global objective, maximizing overall performance.

---

### 💎 Summary and Recommended Roadmap for Your Task

For your specific 8kHz telephone voice task, I recommend the following pragmatic yet high-performance technical route:

1.  **VAD**: Use **FireRedVAD** or **Silero VAD**. Start tuning with `min_speech_duration_ms=300` and `min_silence_duration_ms=700`.
2.  **Embedding Extraction**: Use an **ECAPA-TDNN** model pre-trained on VoxCeleb2, and strongly consider fine-tuning it with your 8kHz telephone dataset.
3.  **Profiling & Clustering**:
    *   If you have a **known set of speakers** (e.g., verification/identification tasks): Use **PLDA** scoring combined with a pre-computed **Centroid** vector for each speaker.
    *   If you have an **unknown set of speakers** (e.g., diarization / blind segmentation): Use **AHC** or **VBx** clustering, both of which leverage **PLDA-based** similarity scores.