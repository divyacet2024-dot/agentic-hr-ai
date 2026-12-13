"""Concrete connector implementations (Phase 10).

Each module in this package implements a plug-in connector that consumes ONLY
official REST APIs / enterprise integration endpoints. No scraping, browser
automation, Playwright, Selenium, or login automation is ever performed.

Current implementations:
  - AICTEConnector (`aicte_connector.py`): AICTE college/program data.
  - InternshalaConnector (`internshala_connector.py`): internship applicants
    from official integration endpoints.

Future connectors (same `Connector` base + capability contract):
  LinkedIn, Naukri, Indeed, Gmail, Outlook, Google Calendar, Microsoft Teams,
  Zoom, Internal ATS, HRMS, Company ERP.
"""
from __future__ import annotations

from connectors.connectors.aicte_connector import AICTEConnector
from connectors.connectors.internshala_connector import InternshalaConnector

__all__ = ["AICTEConnector", "InternshalaConnector"]
