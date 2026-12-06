import logging
import re


class OAuthQueryFilter(logging.Filter):
    def filter(self, record):
        # Django's development request line must not persist authorization codes or state.
        message = record.getMessage()
        message = re.sub(r'(/integrations/(?:google|analytics)/callback/)\?[^\s\"]*', r'\1?[redactado]', message)
        record.msg = re.sub(r'(/shared/)[0-9a-f]{64}', r'\1[redactado]', message)
        record.args = ()
        return True
