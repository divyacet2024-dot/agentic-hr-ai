"""Fallback provider implementations for the MCP layer (Phase 6).

Each provider implements the tool contract of its corresponding MCP server
(Calendar, Email, File Storage, HR Database) as a local fallback. These are the
single source of truth for the local path when an MCP server is unavailable or
unconfigured.
"""
from __future__ import annotations

from mcp.providers.calendar import CalendarProvider, calendar_provider
from mcp.providers.email import EmailProvider, email_provider
from mcp.providers.file_storage import FileStorageProvider, file_storage_provider
from mcp.providers.hr_database import HRDatabaseProvider, hr_database_provider
from mcp.providers.voice import VoiceProvider, voice_provider

__all__ = [
    "CalendarProvider",
    "calendar_provider",
    "EmailProvider",
    "email_provider",
    "FileStorageProvider",
    "file_storage_provider",
    "HRDatabaseProvider",
    "hr_database_provider",
    "VoiceProvider",
    "voice_provider",
]
