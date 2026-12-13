"""Central, metadata-only catalog of legitimate internship data sources."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from connectors.source_integration_contract import SourceIntegrationContract


@dataclass(frozen=True)
class InternshipSourceCatalogEntry:
    source_id: str
    display_name: str
    category: str
    connector_name: Optional[str]
    capabilities: List[str] = field(default_factory=list)
    enabled_by_default: bool = False
    documentation_url: Optional[str] = None
    requires_credentials: bool = False
    notes: str = ""
    integration_contract: Optional[SourceIntegrationContract] = None


# This catalog deliberately stores no API endpoint, credential, or claim that a
# third party offers a public applicant API. Entries without a connector are
# metadata only and remain disabled until a lawful integration is implemented.
SOURCE_CATALOG: Dict[str, InternshipSourceCatalogEntry] = {
    "aicte": InternshipSourceCatalogEntry(
        "aicte", "AICTE", "government_education", "aicte",
        ["academic.programs", "academic.colleges", "academic.approvals", "academic.affiliations"],
        True, notes="Official integration or authorized file import only.",
    ),
    "internshala": InternshipSourceCatalogEntry(
        "internshala", "Internshala", "internship_platform", "internshala",
        ["internship.applicants"], True, requires_credentials=True,
        notes="Official approved integration or authorized file import only.",
    ),
    "approved_candidate_source": InternshipSourceCatalogEntry(
        "approved_candidate_source", "Approved candidate source", "approved_integration",
        "approved_candidate_source", ["internship.applicants", "internship.applicant_sync"],
        True, requires_credentials=True,
        notes="Inactive until the client supplies documented authorization, endpoint, and credentials.",
        integration_contract=SourceIntegrationContract(
            source_id="approved_candidate_source", display_name="Approved candidate source",
            integration_type="official_api",
            official_api_base_url_reference="APPROVED_CANDIDATE_SOURCE_API_BASE_URL",
            required_credentials=["APPROVED_CANDIDATE_SOURCE_API_KEY"],
            supported_capabilities=["internship.applicants", "internship.applicant_sync"],
            notes="Contract only. No endpoint, authorization, or external transport is implemented.",
        ),
    ),
    "linkedin": InternshipSourceCatalogEntry(
        "linkedin", "LinkedIn", "job_platform", None,
        ["internship.applicants", "internship.jobs", "internship.application_status"],
        notes="Disabled pending an approved LinkedIn integration or authorized export.",
    ),
    "indeed": InternshipSourceCatalogEntry(
        "indeed", "Indeed", "job_platform", None,
        ["internship.applicants", "internship.jobs", "internship.application_status"],
        notes="Disabled pending an approved Indeed integration or authorized export.",
    ),
    "naukri": InternshipSourceCatalogEntry(
        "naukri", "Naukri", "job_platform", None,
        ["internship.applicants", "internship.jobs", "internship.application_status"],
        notes="Disabled pending an approved Naukri integration or authorized export.",
    ),
    "wellfound": InternshipSourceCatalogEntry(
        "wellfound", "Wellfound", "job_platform", None,
        ["internship.applicants", "internship.jobs", "internship.application_status"],
        notes="Disabled pending an approved Wellfound integration or authorized export.",
    ),
    "company_career_portal": InternshipSourceCatalogEntry(
        "company_career_portal", "Company career portal", "employer_portal", None,
        ["internship.applicants", "internship.jobs", "internship.application_status"],
        notes="Disabled pending a contractually approved employer integration or export.",
    ),
    "university_placement_portal": InternshipSourceCatalogEntry(
        "university_placement_portal", "University placement portal", "education_portal", None,
        ["internship.applicants", "internship.programs", "internship.application_status"],
        notes="Disabled pending an approved university integration or export.",
    ),
    "manual_file_import": InternshipSourceCatalogEntry(
        "manual_file_import", "Authorized file import", "manual", None,
        ["internship.applicants"],
        notes="Disabled catalog entry; use the protected import gateway for authorized CSV, XLSX, or JSON exports.",
    ),
}


def list_catalog_entries() -> List[InternshipSourceCatalogEntry]:
    return list(SOURCE_CATALOG.values())


def get_catalog_entry(source_id: str) -> Optional[InternshipSourceCatalogEntry]:
    return SOURCE_CATALOG.get(source_id)
