class TuneInError(Exception):
    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.message = message
        self.code = code


class NetworkError(TuneInError):
    """TuneIn (or a stream server) could not be reached."""
