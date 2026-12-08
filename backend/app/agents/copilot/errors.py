"""Copilot errors."""

from backend.app.agents.copilot.runtime import CopilotDependencyError


class CopilotModelOutputError(CopilotDependencyError):
    """A model response failed its contract; never includes raw content."""

    def __init__(self):
        super().__init__("model output contract invalid")


class CopilotProviderTimeout(CopilotDependencyError):  # noqa: N818
    """The provider did not respond within the model call's budget."""
