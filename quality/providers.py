"""Fixed-origin PageSpeed client, bounded response, no retry or raw error logging."""
import json
import time
import httpx
from django.conf import settings
from .results import MAX_REPORT, QualityError

ENDPOINT = 'https://pagespeedonline.googleapis.com/pagespeedonline/v5/runPagespeed'


def pagespeed(url, strategy, checkpoint=lambda: None, *, transport=None):
    checkpoint()
    deadline = time.monotonic() + 150
    params = [('url', url), ('strategy', strategy), ('locale', 'es')]
    params.extend(('category', category) for category in ('PERFORMANCE', 'ACCESSIBILITY', 'BEST_PRACTICES', 'SEO'))
    if settings.PAGESPEED_API_KEY:
        params.append(('key', settings.PAGESPEED_API_KEY))
    try:
        with httpx.Client(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, trust_env=False, transport=transport) as client:
            with client.stream('GET', ENDPOINT, params=params, headers={'Accept': 'application/json'}) as response:
                checkpoint()
                if response.status_code == 429:
                    raise QualityError('quota')
                if response.status_code in {401, 403}:
                    raise QualityError('auth')
                if response.status_code != 200:
                    raise QualityError('unavailable')
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    checkpoint()
                    if time.monotonic() >= deadline:
                        raise QualityError('unavailable')
                    body.extend(chunk)
                    if len(body) > MAX_REPORT:
                        raise QualityError('unavailable')
                return json.loads(body)
    except QualityError:
        raise
    except (httpx.HTTPError, ValueError, UnicodeError, RecursionError):
        raise QualityError('unavailable') from None
