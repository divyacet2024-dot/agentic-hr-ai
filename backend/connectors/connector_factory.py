"""Factory for building connector instances (Phase 10).

Given a connector name, returns a concrete `Connector` instance wired with the
shared credential vault and config. This is the single place where connector
names map to classes, so adding a new connector is a one-line registration here
(plus the connector class itself).
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from connectors.base import Connector
from connectors.config import ConnectorsConfig, connectors_config
from connectors.credential_vault import EnvCredentialVault, env_credential_vault


def build_connector(
    name: str,
    logger: Optional[logging.Logger] = None,
    config: Optional[ConnectorsConfig] = None,
    credential_vault: Any = None,
) -> Optional[Connector]:
    """Build a connector instance by name.

    Returns None when the connector name is unknown. The returned connector is
    not yet authenticated/connected — the manager drives the lifecycle.

    To add a new connector (e.g. LinkedIn, Naukri, Indeed, Gmail, Outlook,
    Google Calendar, Microsoft Teams, Zoom, Internal ATS, HRMS, ERP):
      1. Create a subclass of `Connector` in `connectors/connectors/`.
      2. Register it in the `_BUILDERS` map below.
    """
    _logger = logger or logging.getLogger(__name__)
    cfg = config or connectors_config
    vault = credential_vault or env_credential_vault

    builder = _BUILDERS.get(name)
    if builder is None:
        _logger.warning("Unknown connector requested: %s", name)
        return None

    return builder(logger=_logger, config=cfg, credential_vault=vault)


def _build_aicte(
    *,
    logger: logging.Logger,
    config: ConnectorsConfig,
    credential_vault,
) -> Connector:
    """Build the AICTE connector (first implementation)."""
    from connectors.connectors.aicte_connector import AICTEConnector

    return AICTEConnector(
        logger=logger,
        credential_vault=credential_vault,
        config=config,
    )


def _build_internshala(
    *,
    logger: logging.Logger,
    config: ConnectorsConfig,
    credential_vault,
) -> Connector:
    """Build the Internshala official-integration connector."""
    from connectors.connectors.internshala_connector import InternshalaConnector

    return InternshalaConnector(
        logger=logger,
        credential_vault=credential_vault,
        config=config,
    )


def _build_approved_candidate_source(
    *,
    logger: Optional[logging.Logger] = None,
    config: Optional[ConnectorsConfig] = None,
    credential_vault: Any = None,
) -> Connector:
    """Build the inert approved-source contract connector."""
    from connectors.connectors.approved_candidate_source_connector import ApprovedCandidateSourceConnector
    return ApprovedCandidateSourceConnector(
        logger=logger,
        config=config or connectors_config,
        credential_vault=credential_vault or env_credential_vault,
    )


# name -> builder function. Registration point for future connectors.
_BUILDERS = {
    "aicte": _build_aicte,
    "internshala": _build_internshala,
    "approved_candidate_source": _build_approved_candidate_source,
}
