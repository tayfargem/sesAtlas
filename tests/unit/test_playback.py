from pathlib import Path

from sa_app.api.playback import PlaybackStore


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


def test_retain_evicts_oldest_entries_beyond_the_cap(tmp_path: Path):
    """The store must stay bounded: retaining past ``max_entries`` drops the
    least recently inserted entry and deletes its file, so an unauthenticated
    flood cannot fill the temp filesystem."""
    store = PlaybackStore(ttl_seconds=60, max_entries=2)
    try:
        sources = []
        for index in range(3):
            source = tmp_path / f"clip-{index}.wav"
            source.write_bytes(f"audio-{index}".encode())
            sources.append(source)

        first = store.retain(sources[0])
        second = store.retain(sources[1])
        third = store.retain(sources[2])

        # The oldest entry was evicted to make room for the newest.
        try:
            store.resolve(first)
            raise AssertionError("the oldest entry should have been evicted")
        except KeyError:
            pass
        assert store.resolve(second).read_bytes() == b"audio-1"
        assert store.resolve(third).read_bytes() == b"audio-2"
        assert len(store._entries) == 2
    finally:
        store.close()


def test_retain_sweeps_expired_entries_lazily(tmp_path: Path):
    """Expired-but-never-resolved entries must not wait for a restart."""
    store = PlaybackStore(ttl_seconds=60)
    try:
        source = tmp_path / "expired.wav"
        source.write_bytes(b"audio")
        token = store.retain(source)
        import time

        with store._lock:
            path, _created = store._entries[token]
            store._entries[token] = (path, time.monotonic() - 61.0)

        fresh = tmp_path / "fresh.wav"
        fresh.write_bytes(b"fresh")
        store.retain(fresh)

        try:
            store.resolve(token)
            raise AssertionError("the expired entry should have been swept")
        except KeyError:
            pass
    finally:
        store.close()
