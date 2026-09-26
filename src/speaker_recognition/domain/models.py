"""Compatibility shim: the speaker result models now live in :mod:`sa_speaker.types`.

This module keeps every pre-split `speaker_recognition.domain.models` import
resolving. It holds no models of its own.
"""

from sa_core.types import (
    AudioData as AudioData,
)
from sa_core.types import (
    AudioStream as AudioStream,
)
from sa_core.types import (
    DiarizedSegment as DiarizedSegment,
)
from sa_core.types import (
    SpeechSegment as SpeechSegment,
)
from sa_core.types import (
    StageTiming as StageTiming,
)
from sa_core.types import (
    VadDetectionResult as VadDetectionResult,
)
from sa_emotion.types import (
    EmotionAnalysisResult as EmotionAnalysisResult,
)
from sa_emotion.types import (
    EmotionSummary as EmotionSummary,
)
from sa_emotion.types import (
    EmotionTrackResult as EmotionTrackResult,
)
from sa_emotion.types import (
    EmotionWindowResult as EmotionWindowResult,
)
from sa_speaker.types import (
    BatchEnrollmentItemResult as BatchEnrollmentItemResult,
)
from sa_speaker.types import (
    BatchEnrollmentResult as BatchEnrollmentResult,
)
from sa_speaker.types import (
    EnrollmentResult as EnrollmentResult,
)
from sa_speaker.types import (
    GsmFolderReport as GsmFolderReport,
)
from sa_speaker.types import (
    GsmPhoneReport as GsmPhoneReport,
)
from sa_speaker.types import (
    GsmRecordingReport as GsmRecordingReport,
)
from sa_speaker.types import (
    PersonaEnrollmentItem as PersonaEnrollmentItem,
)
from sa_speaker.types import (
    ProcessingResult as ProcessingResult,
)
from sa_speaker.types import (
    QueryEmbeddingSet as QueryEmbeddingSet,
)
from sa_speaker.types import (
    RecordingEnrollmentResult as RecordingEnrollmentResult,
)
from sa_speaker.types import (
    SpeakerCandidate as SpeakerCandidate,
)
from sa_speaker.types import (
    SpeakerProfile as SpeakerProfile,
)
from sa_speaker.types import (
    SpeakerReference as SpeakerReference,
)
from sa_speaker.types import (
    SpeakerResult as SpeakerResult,
)
from sa_speaker.types import (
    VerificationResult as VerificationResult,
)
