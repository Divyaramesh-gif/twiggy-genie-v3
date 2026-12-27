class TwiggyError(Exception):
    """An expected failure with a stable code that a client or a model can act on."""

    def __init__(self, code: str, message: str, status: int = 400, **details):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}
