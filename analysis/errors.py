"""Expected, readable pipeline failures. Flask shows their messages to the user."""


class PipelineError(Exception):
    """Base class for expected pipeline failures."""


class DataNotFoundError(PipelineError):
    """Raw data folder or protocol folder is missing."""


class EmptySubsetError(PipelineError):
    """A filter or cleaning step left no usable observations."""


class InsufficientDataError(PipelineError):
    """Too few valid observations to compute the requested statistics."""
