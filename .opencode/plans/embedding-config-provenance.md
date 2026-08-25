# Embedding Configuration Provenance & Mismatch Warning

## Problem Statement

When speaker embeddings are enrolled with one set of configuration parameters (VAD threshold, window size, etc.) and the configuration changes later, existing embeddings become silently incompatible with new enrollments under the same `model_key`. The system has no mechanism to detect or prevent this mixing, which can degrade matching performance.

## Critical Parameters (Direct Effect on Embedding Output)

These parameters **directly affect** the embedding vectors produced:

### Tier 1: Embedding Model (Already Stored)
- `model_key` - stored in `speaker_references.model_key` and `speaker_profiles.model_key`

### Tier 2: Windowing Parameters
- `window_seconds` (default: 3.0) - audio window duration for embedding
- `window_hop_seconds` (default: 1.5) - overlap between windows
- `max_query_windows` (default: 6) - maximum windows per segment
- `min_segment_seconds` (default: 1.0) - minimum speech segment duration

### Tier 3: Audio Preprocessing
- `target_sample_rate` (default: 16000) - must match model requirement
- `channel_mode` (default: "auto") - affects which audio channel is used

### Tier 4: VAD Configuration
- `vad_threshold` (default: 0.5) - speech/silence decision threshold
- `vad_min_speech_duration_ms` (default: 250) - minimum speech duration
- `vad_min_silence_duration_ms` (default: 100) - minimum silence gap

## Implementation Plan

### Phase 1: Database Schema Extension

**File: `src/speaker_recognition/persistence/database.py`**

Add two new columns to store extraction configuration:

```sql
-- Add to speaker_references table
ALTER TABLE speaker_references ADD COLUMN extraction_config TEXT;
ALTER TABLE speaker_references ADD COLUMN config_fingerprint TEXT;

-- Add to speaker_profiles table
ALTER TABLE speaker_profiles ADD COLUMN extraction_config TEXT;
ALTER TABLE speaker_profiles ADD COLUMN config_fingerprint TEXT;

-- Update schema version
UPDATE metadata SET value='3' WHERE key='schema_version';
```

**Migration Strategy:**
- Use `ALTER TABLE ... ADD COLUMN` which is safe for SQLite
- Existing rows will have `NULL` values (no extraction config)
- Schema version bumped from 2 to 3

### Phase 2: Configuration Fingerprinting Module

**New File: `src/speaker_recognition/config/fingerprint.py`**

```python
"""Configuration fingerprinting for embedding provenance."""
import json
from hashlib import sha256
from typing import Any

# Critical parameters that directly affect embedding output
CRITICAL_PARAMS = {
    "embedding.window_seconds",
    "embedding.window_hop_seconds", 
    "embedding.max_query_windows",
    "embedding.min_segment_seconds",
    "audio.target_sample_rate",
    "audio.channel_mode",
    "vad.threshold",
    "vad.min_speech_duration_ms",
    "vad.min_silence_duration_ms",
}

def extract_extraction_config(config: ApplicationConfig) -> dict[str, Any]:
    """Extract critical parameters into a JSON-serializable dict."""
    return {
        "window_seconds": config.embedding.window_seconds,
        "window_hop_seconds": config.embedding.window_hop_seconds,
        "max_query_windows": config.embedding.max_query_windows,
        "min_segment_seconds": config.embedding.min_segment_seconds,
        "target_sample_rate": config.audio.target_sample_rate,
        "channel_mode": config.audio.channel_mode,
        "vad_threshold": config.vad.threshold,
        "vad_min_speech_duration_ms": config.vad.min_speech_duration_ms,
        "vad_min_silence_duration_ms": config.vad.min_silence_duration_ms,
    }

def compute_fingerprint(config_dict: dict[str, Any]) -> str:
    """Compute SHA-256 fingerprint from config dict."""
    serialized = json.dumps(config_dict, sort_keys=True, ensure_ascii=False)
    return sha256(serialized.encode()).hexdigest()[:16]  # First 16 chars

def compare_fingerprints(
    stored: str | None, 
    current: str
) -> tuple[bool, list[str]]:
    """Compare stored fingerprint with current. Returns (match, mismatched_params)."""
    if stored is None:
        return True, []  # No stored config = assume compatible
    if stored == current:
        return True, []
    # Fingerprints differ - need to compare individual params
    # This requires storing the full config dict, not just the hash
    return False, ["config_mismatch"]
```

### Phase 3: Enrollment Service Modifications

**File: `src/speaker_recognition/enrollment/service.py`**

Modify `EnrollmentService.__init__()` to accept and store extraction config:

```python
class EnrollmentService:
    def __init__(
        self,
        config: EnrollmentConfig,
        preprocessor: AudioPreprocessor,
        vad: VoiceActivityDetector,
        embedder: SpeakerEmbedder,
        repository: SpeakerRepository,
        search: SpeakerSearchBackend,
        audio_store: Path,
        embedding_config: EmbeddingConfig | None = None,
        # NEW: full application config for fingerprinting
        app_config: ApplicationConfig | None = None,
    ):
        # ... existing code ...
        self.extraction_config = extract_extraction_config(app_config) if app_config else {}
        self.config_fingerprint = compute_fingerprint(self.extraction_config)
```

Modify `enroll()` method to pass extraction config to repository:

```python
# In add_reference() call:
_, inserted = self.repository.add_reference(
    speaker_id,
    display_name,
    self.embedder.model_key,
    item["embedding"],
    # ... existing params ...
    extraction_config=self.extraction_config,  # NEW
    config_fingerprint=self.config_fingerprint,  # NEW
)
```

### Phase 4: Repository Modifications

**File: `src/speaker_recognition/persistence/speaker_repository.py`**

Update `add_reference()` signature and SQL:

```python
def add_reference(
    self,
    external_id: str,
    display_name: str | None,
    model_key: str,
    embedding: np.ndarray,
    *,
    audio_sha256: str,
    source_name: str,
    recording_id: str | None,
    channel_index: int,
    speech_duration_seconds: float,
    vad_activity_ratio: float,
    clipping_ratio: float,
    quality_score: float,
    extraction_config: dict | None = None,  # NEW
    config_fingerprint: str | None = None,  # NEW
) -> tuple[SpeakerReference, bool]:
    # ... existing code ...
    if inserted:
        connection.execute(
            """
            INSERT INTO speaker_references(
              speaker_id, model_key, dimension, embedding, embedding_sha256,
              audio_sha256, source_name, recording_id, channel_index,
              speech_duration_seconds, vad_activity_ratio, clipping_ratio,
              quality_score, active, normalized, created_at, updated_at,
              extraction_config, config_fingerprint  -- NEW columns
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?, ?, ?)
            """,
            (
                # ... existing values ...
                json.dumps(extraction_config) if extraction_config else None,
                config_fingerprint,
            ),
        )
```

Update `_row_to_reference()` to parse extraction config:

```python
@staticmethod
def _row_to_reference(row) -> SpeakerReference:
    extraction_config = None
    if row["extraction_config"]:
        extraction_config = json.loads(row["extraction_config"])
    return SpeakerReference(
        # ... existing fields ...
        extraction_config=extraction_config,  # NEW field
        config_fingerprint=row["config_fingerprint"],  # NEW field
    )
```

### Phase 5: Domain Model Updates

**File: `src/speaker_recognition/domain/models.py`**

Add new fields to `SpeakerReference`:

```python
@dataclass(slots=True)
class SpeakerReference:
    # ... existing fields ...
    extraction_config: dict[str, Any] | None = None
    config_fingerprint: str | None = None
```

Add new field to `SpeakerProfile`:

```python
@dataclass(slots=True)
class SpeakerProfile:
    # ... existing fields ...
    extraction_config: dict[str, Any] | None = None
    config_fingerprint: str | None = None
```

### Phase 6: API Modifications

**File: `src/speaker_recognition/api/app.py`**

Update `/v1/speakers` endpoint to return extraction config info:

```python
@application.get("/v1/speakers")
def list_speakers(
    includeInactive: Annotated[bool, Query()] = False,
):
    # ... existing code ...
    current_fingerprint = compute_fingerprint(
        extract_extraction_config(services().config)
    )
    
    for row in rows:
        item = serialize(row)
        # ... existing models code ...
        
        # NEW: Check for config mismatch
        speaker_fingerprints = set()
        for ref in services().repository.list_references(
            services().embedder.model_key, 
            row["external_id"], 
            active_only=True
        ):
            if ref.config_fingerprint:
                speaker_fingerprints.add(ref.config_fingerprint)
        
        item["configMismatch"] = bool(speaker_fingerprints - {current_fingerprint})
        item["currentFingerprint"] = current_fingerprint
        speakers.append(item)
    
    return {"speakers": speakers}
```

Add new endpoint for detailed mismatch info:

```python
@application.get("/v1/speakers/config-status")
def config_status():
    """Return current extraction config and mismatch summary."""
    runtime = services()
    current_config = extract_extraction_config(runtime.config)
    current_fingerprint = compute_fingerprint(current_config)
    
    # Count speakers with mismatches
    all_refs = runtime.repository.list_references(
        runtime.embedder.model_key, active_only=True
    )
    
    mismatched_speakers = set()
    for ref in all_refs:
        if ref.config_fingerprint and ref.config_fingerprint != current_fingerprint:
            mismatched_speakers.add(ref.speaker_id)
    
    return {
        "currentConfig": current_config,
        "currentFingerprint": current_fingerprint,
        "mismatchedSpeakerCount": len(mismatched_speakers),
        "mismatchedSpeakerIds": list(mismatched_speakers),
    }
```

### Phase 7: UI Warning Indicators

**File: `src/speaker_recognition/api/speakers_ui.py`**

Add CSS for warning badge:

```css
.badge.warn {
    color: var(--warn);
    border-color: #6d5a2c;
    background: rgba(255,201,99,.08);
}
```

Add warning indicator in speaker row rendering:

```javascript
// Inside render() function, after model badges:
const configWarn = s.configMismatch 
    ? `<span class="badge warn" title="Yapılandırma uyumsuzluğu: Bu konuşmacı farklı ayarlarla kaydedilmiş">⚠</span>`
    : '';
const badges = (s.models||[]).map(m => `...`).join('') || '<span class="muted">—</span>';
// Then in the <td> cell:
<td>${badges}${configWarn}</td>
```

Add config status banner at top of page:

```javascript
// In load() function, after fetching speakers:
try {
    const status = await request('/v1/speakers/config-status');
    if (status.mismatchedSpeakerCount > 0) {
        $('warnings').style.display = 'block';
        $('warnings').innerHTML = `
            <b>⚠ ${status.mismatchedSpeakerCount} konuşmacı yapılandırma uyumsuzluğu</b><br>
            Mevcut ayarlarla kaydedilmemiş konuşmacılar var. Kimlik tanıma doğruluğu 
            etkilenebilir. Bu konuşmacıları yeniden kaydetmeyi düşünün.
        `;
    }
} catch(e) { /* ignore */ }
```

Add warning HTML element:

```html
<div id="warnings" class="issue warn" style="display:none"></div>
```

## Implementation Order

1. **Phase 1**: Database schema extension (safe migration)
2. **Phase 2**: Configuration fingerprinting module (new file, no deps)
3. **Phase 5**: Domain model updates (add fields)
4. **Phase 4**: Repository modifications (store/load config)
5. **Phase 3**: Enrollment service modifications (pass config)
6. **Phase 6**: API modifications (return mismatch info)
7. **Phase 7**: UI warning indicators (visual feedback)

## Testing Strategy

### Unit Tests
- `tests/unit/test_config_fingerprint.py`: Test fingerprint computation and comparison
- `tests/unit/test_speaker_repository.py`: Test extraction config storage/retrieval

### Integration Tests
- `tests/integration/test_enrollment_config.py`: Test enrollment stores config correctly
- `tests/integration/test_config_mismatch.py`: Test mismatch detection

### Manual Testing
1. Enroll a speaker with default config
2. Change `window_seconds` from 3.0 to 5.0
3. Enroll another speaker
4. Verify warning appears in speakers UI
5. Verify `/v1/speakers/config-status` returns mismatch info

## Backward Compatibility

- Existing embeddings without `extraction_config` will have `NULL` values
- The system treats `NULL` as "compatible" (no warning)
- This ensures smooth migration for existing databases
- Users can re-enroll speakers to add config metadata if needed

## Files to Modify

| File | Changes |
|------|---------|
| `src/speaker_recognition/persistence/database.py` | Add columns, bump schema |
| `src/speaker_recognition/config/fingerprint.py` | NEW - fingerprinting module |
| `src/speaker_recognition/domain/models.py` | Add fields to dataclasses |
| `src/speaker_recognition/persistence/speaker_repository.py` | Store/load extraction config |
| `src/speaker_recognition/enrollment/service.py` | Pass config to repository |
| `src/speaker_recognition/pipeline/factory.py` | Pass app_config to enrollment |
| `src/speaker_recognition/api/app.py` | Add config-status endpoint, update speakers |
| `src/speaker_recognition/api/speakers_ui.py` | Add warning badges |
| `tests/unit/test_config_fingerprint.py` | NEW - unit tests |
| `tests/unit/test_speaker_repository.py` | Add extraction config tests |
| `tests/integration/test_config_mismatch.py` | NEW - integration tests |
