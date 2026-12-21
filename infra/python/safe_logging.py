"""Remove URL queries from Uvicorn HTTP, WebSocket and exception logs."""
import logging
import re

class QueryFilter(logging.Filter):
    def filter(self, record):
        record.msg = self.redact(record.getMessage())
        record.args = ()
        if record.exc_info:
            import traceback
            record.exc_text = self.redact(''.join(traceback.format_exception(*record.exc_info)))
            record.exc_info = None
        return True

    @staticmethod
    def redact(message):
        return re.sub(r"([/?][^\s\"'<>?]*)\?[^\s\"'<>]*", r"\1?[redacted]", message)
