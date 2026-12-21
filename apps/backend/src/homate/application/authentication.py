"""Authentication errors independent of HTTP transport."""


class PinRateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__('Bạn đã thử PIN quá nhiều lần. Vui lòng chờ rồi thử lại.')
