"""Public failure types for scans that cannot return a result."""


class DocuMindError(Exception):
    """Base class for errors raised by the SDK."""


class InvalidDocumentError(DocuMindError):
    """The input is damaged, encrypted or unsupported."""


class DocumentLimitError(DocuMindError):
    """The document exceeds a configured processing limit."""


class EngineUnavailableError(DocuMindError):
    """A required extraction engine or local asset is unavailable."""
