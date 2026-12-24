"""Domain errors mapped to clean HTTP responses."""
from __future__ import annotations


class SentinelError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(SentinelError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(message, 404, "not_found")


class ValidationError(SentinelError):
    def __init__(self, message: str):
        super().__init__(message, 422, "validation_error")


class ConflictError(SentinelError):
    def __init__(self, message: str):
        super().__init__(message, 409, "conflict")


class AnalysisError(SentinelError):
    def __init__(self, message: str, code: str = "analysis_error"):
        super().__init__(message, 422, code)
