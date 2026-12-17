"""Error taxonomy.

Every failure that crosses a module boundary is raised as one of these types so that logs,
metrics and failure records can name the class of problem rather than a stack trace.
The ``kind`` attribute is what ends up in structured logs and in the
``stellwerk_collector_failures_total{kind=...}`` metric.
"""

from __future__ import annotations


class StellwerkError(Exception):
    """Base class for all project errors."""

    kind: str = "internal"


class UpstreamUnavailableError(StellwerkError):
    """A remote source (gtfs.de, Hugging Face) could not be reached or answered with 5xx/429."""

    kind = "upstream_unavailable"


class UpstreamRejectedError(StellwerkError):
    """A remote source answered with a non-retryable client error (4xx other than 429)."""

    kind = "upstream_rejected"


class SchemaDriftError(StellwerkError):
    """Input no longer has the shape the code was written against (missing column, bad protobuf)."""

    kind = "schema_drift"


class DataContractError(StellwerkError):
    """Input has the right shape but violates a semantic rule (nulls in keys, impossible values)."""

    kind = "data_contract_violation"


class StaleFeedError(StellwerkError):
    """The feed header timestamp is older than the configured staleness budget."""

    kind = "stale_feed"


class LeakageError(StellwerkError):
    """A dataset row uses information that was not available at its snapshot time."""

    kind = "leakage"


class ConfigurationError(StellwerkError):
    """Invalid command-line or file configuration."""

    kind = "configuration"
