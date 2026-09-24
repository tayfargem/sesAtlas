from pathlib import Path

from speaker_recognition.api.playback import PlaybackStore


def test_retain_tree_round_trip_and_directory_cleanup(tmp_path: Path):
    store = PlaybackStore(ttl_seconds=60)
    try:
        tree = tmp_path / "upload"
        (tree / "sub").mkdir(parents=True)
        (tree / "a.wav").write_bytes(b"audio-a")
        (tree / "sub" / "b.wav").write_bytes(b"audio-b")

        token = store.retain_tree(tree)
        resolved = store.resolve(token)
        assert (resolved / "a.wav").read_bytes() == b"audio-a"
        assert (resolved / "sub" / "b.wav").read_bytes() == b"audio-b"

        # Preparing the retained tree must not have removed it.
        assert (resolved / "a.wav").is_file()
    finally:
        store.close()
        # close() must delete directory trees, not only files.
        assert not store._root.exists() or not any(store._root.iterdir())


def test_retain_tree_expiry_removes_directory(tmp_path: Path):
    store = PlaybackStore(ttl_seconds=0)
    try:
        tree = tmp_path / "batch"
        tree.mkdir()
        (tree / "clip.wav").write_bytes(b"audio")
        token = store.retain_tree(tree)
        # ttl=0 uses monotonic time; an immediate resolve may still succeed for
        # a few microseconds. Force expiry by rewriting the entry timestamp.
        import time

        with store._lock:
            path, _created = store._entries[token]
            store._entries[token] = (path, time.monotonic() - 1.0)
        try:
            store.resolve(token)
            raise AssertionError("expired tree should raise KeyError")
        except KeyError:
            pass
        assert not path.exists()
    finally:
        store.close()


def test_retain_single_file_still_works(tmp_path: Path):
    store = PlaybackStore(ttl_seconds=60)
    try:
        source = tmp_path / "single.wav"
        source.write_bytes(b"audio")
        token = store.retain(source)
        assert store.resolve(token).read_bytes() == b"audio"
    finally:
        store.close()
