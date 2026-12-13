"""Повтор временных ошибок хранилища с экспоненциальной задержкой."""

import logging
import time
from collections.abc import Callable

from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception_type,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)


def retry_policy(
    max_attempts: int,
    base_delay: float,
    max_delay: float,
    backoff_factor: float = 2.0,
    jitter: float = 0.1,
    sleep: Callable[[float], None] = time.sleep,
) -> Retrying:
    return Retrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(
            multiplier=base_delay,
            max=max_delay,
            exp_base=backoff_factor,
            jitter=jitter,
        ),
        # StorageError и ошибки валидации Pydantic — подклассы ValueError.
        retry=retry_if_exception_type() & retry_if_not_exception_type(ValueError),
        before_sleep=before_sleep_log(logging.getLogger(__name__), logging.WARNING),
        sleep=sleep,
    )
