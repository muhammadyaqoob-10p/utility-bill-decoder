"""Error types shown to users. Each carries a message that is safe to display."""


class BillDecoderError(Exception):
    """Base class for all expected, user-facing errors."""


class ConfigError(BillDecoderError):
    """Missing or invalid configuration, such as no API key."""


class ImageError(BillDecoderError):
    """The bill image can't be opened or is unusable."""


class ModelError(BillDecoderError):
    """The model call failed, was refused, or returned unusable output."""
