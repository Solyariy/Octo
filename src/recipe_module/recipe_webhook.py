"""Deliver a finished recipe job to its `callback_url`.

The body is `RecipeWebhookPayload` JSON. With `RECIPE_WEBHOOK_SECRET` set, `X-Octo-Signature` is
`sha256=<hex HMAC-SHA256 of the exact body bytes>`; receivers verify it before trusting the body.
Any non-2xx answer, timeout or connection error is retried with exponential backoff.
"""

import hashlib
import hmac
from dataclasses import dataclass

import aiohttp
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.db.postgres.schemas import RecipeParseJob
from src.enums import WebhookStatus
from src.services.schemas import RecipeWebhookPayload
from src.settings import main_settings
from src.utils.basic import describe_error
from src.utils.logs import Logger

SIGNATURE_HEADER = "X-Octo-Signature"
JOB_ID_HEADER = "X-Octo-Job-Id"


class WebhookResponseError(Exception):
    """The receiver answered with a non-2xx status."""


@dataclass(frozen=True)
class WebhookOutcome:
    status: WebhookStatus
    attempts: int
    error: str | None = None


def build_payload(job: RecipeParseJob) -> RecipeWebhookPayload:
    result = job.result
    stage_seconds = result.stage_seconds if result else {}
    return RecipeWebhookPayload(
        job_id=str(job.id),
        external_id=job.external_id,
        url=job.url,
        shortcode=job.shortcode,
        config=job.config,
        status=job.status,
        recipe=job.recipe,
        error=job.error,
        path=result.path if result else None,
        reused=job.reused_from is not None,
        models=result.models if result else {},
        stage_seconds=stage_seconds,
        parse_seconds=round(sum(stage_seconds.values()), 3),
    )


def sign(body: bytes) -> str | None:
    secret = main_settings.RECIPE_WEBHOOK_SECRET
    if secret is None:
        return None
    digest = hmac.new(
        secret.get_secret_value().encode(),
        body,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def _log_retry(state: RetryCallState) -> None:
    Logger.warning(
        "Webhook attempt failed",
        attempt=state.attempt_number,
        error=describe_error(state.outcome.exception()),
    )


async def deliver_webhook(
        session: aiohttp.ClientSession,
        job: RecipeParseJob,
) -> WebhookOutcome:
    """POST the job's payload to `callback_url`; never raises."""
    body = build_payload(job).model_dump_json().encode()
    headers = {"Content-Type": "application/json", JOB_ID_HEADER: str(job.id)}
    if signature := sign(body):
        headers[SIGNATURE_HEADER] = signature
    timeout = aiohttp.ClientTimeout(total=main_settings.RECIPE_WEBHOOK_TIMEOUT_S)

    attempts = 0
    try:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(main_settings.RECIPE_WEBHOOK_ATTEMPTS),
            wait=wait_exponential(multiplier=2, max=60),
            retry=retry_if_exception_type(
                (aiohttp.ClientError, TimeoutError, WebhookResponseError),
            ),
            before_sleep=_log_retry,
            reraise=True,
        ):
            with attempt:
                attempts = attempt.retry_state.attempt_number
                async with session.post(
                    job.callback_url,
                    data=body,
                    headers=headers,
                    timeout=timeout,
                ) as response:
                    if not 200 <= response.status < 300:
                        text = (await response.text())[:300]
                        raise WebhookResponseError(f"HTTP {response.status}: {text}")
    except Exception as error:
        Logger.error(
            "Webhook delivery failed",
            job_id=str(job.id),
            attempts=attempts,
            error=describe_error(error),
        )
        return WebhookOutcome(
            WebhookStatus.FAILED,
            attempts,
            describe_error(error),
        )
    Logger.info(
        "Webhook delivered",
        job_id=str(job.id),
        attempts=attempts,
    )
    return WebhookOutcome(WebhookStatus.DELIVERED, attempts)
