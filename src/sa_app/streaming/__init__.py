"""Streaming hosts (telephony / IVR) built on the engine facades.

The frame handler buffers PCM16LE input and drives a speaker pipeline and an
emotion service, so it belongs to the host layer rather than to `sa_core`.
"""
