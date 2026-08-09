from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter


@contextmanager
def measure(target: object, attribute: str) -> Iterator[None]:
    start = perf_counter()
    try:
        yield
    finally:
        setattr(target, attribute, (perf_counter() - start) * 1000.0)
