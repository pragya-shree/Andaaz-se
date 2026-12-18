"""Domain-level exceptions independent of HTTP transport."""


class DomainError(Exception):
    """Base domain error."""


class NotFoundError(DomainError):
    """Requested resource does not exist."""


class PermissionDeniedError(DomainError):
    """Authenticated user lacks permission for the operation."""


class ConflictError(DomainError):
    """State conflict such as duplicate membership or exhausted invitation."""


class InvalidOperationError(DomainError):
    """Invalid input or state transition such as expired or revoked invitation."""


class ServiceUnavailableError(DomainError):
    """Required cloud service or external integration is not configured/available."""


class QuotaExceededError(DomainError):
    """Upstream AI provider quota or rate limit was exceeded."""


class GatewayTimeoutError(DomainError):
    """Upstream AI provider timed out before completing the request."""


class PayloadTooLargeError(DomainError):
    """Uploaded payload exceeds the configured maximum size limit."""
