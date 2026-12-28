class PipelineError(Exception):
    code = "pipeline_error"

    def __init__(self, message: str, *, recoverable: bool = False):
        super().__init__(message)
        self.message = message
        self.recoverable = recoverable


class RetrievalError(PipelineError):
    code = "retrieval_failed"


class GuardrailServiceError(PipelineError):
    code = "guardrail_unavailable"


class GenerationError(PipelineError):
    code = "generation_failed"


class BudgetExceeded(PipelineError):
    code = "budget_exceeded"


class ProviderError(GenerationError):
    def __init__(self, message: str, provider: str, *, recoverable: bool = True, status: int | None = None):
        super().__init__(f"[{provider}] {message}", recoverable=recoverable)
        self.provider = provider
        self.status = status

    @property
    def worth_retrying(self) -> bool:
        """Overload and brief outages pass; a wrong key, an unknown model or a used-up quota does not."""
        return self.status in (500, 502, 503, 504)
