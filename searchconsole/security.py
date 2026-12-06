import logging
import re


class OAuthQueryFilter(logging.Filter):
    def filter(self, record):
        # Django's development request line must not persist authorization codes or state.
        message = record.getMessage()
        record.msg = re.sub(r'(/integrations/google/callback/)\?[^\s\"]*', r'\1?[redactado]', message)
        record.args = ()
        return True
