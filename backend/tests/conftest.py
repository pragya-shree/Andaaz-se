from collections.abc import Generator
import pytest

from app.core.rate_limit import clear_rate_limits


@pytest.fixture(autouse=True)
def _reset_in_memory_rate_limiter() -> Generator[None, None, None]:
    clear_rate_limits()
    yield
    clear_rate_limits()
