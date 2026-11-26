"""Typed errors. Each one maps to its own CLI exit code."""


class DocIndexError(Exception):
    exit_code = 1


class ConfigError(DocIndexError):
    exit_code = 1


class MissingFileError(DocIndexError):
    exit_code = 3


class UnreadableFileError(MissingFileError):
    """The file exists but cannot be opened, e.g. no read permission."""


class UnsupportedFileError(DocIndexError):
    exit_code = 4


class NoTextError(DocIndexError):
    exit_code = 5


class EmbeddingError(DocIndexError):
    exit_code = 6


class DatabaseError(DocIndexError):
    exit_code = 7
