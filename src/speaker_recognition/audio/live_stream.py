"""Compatibility shim: this module now lives in :mod:`sa_app.streaming.live_stream`."""

from sa_app.streaming.live_stream import (
    TelephonyLiveStreamHandler as TelephonyLiveStreamHandler,
)
from sa_app.streaming.live_stream import (
    parse_stream_command as parse_stream_command,
)

__all__ = [
    "TelephonyLiveStreamHandler",
    "parse_stream_command",
]
