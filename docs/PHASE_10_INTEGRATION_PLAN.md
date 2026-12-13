# Phase 10 – Frontend & Backend Full Integration Plan

## Overview

This document outlines the complete integration plan to convert the Agentic HR AI platform from a UI demo with placeholder data into a fully functional Enterprise AI application connected to real backend APIs.

## Current Issues

1. **Authentication Bypassed**: Login page exists but is not enforced
2. **Placeholder Data**: Dashboard, Analytics, Candidates use fake data
3. **Missing Pages**: /conversation, /knowledge, /mcp, /candidates, /settings return 404
4. **Hardcoded User**: "Priya Sharma" displayed in sidebar
5. **No API Integration**: Frontend doesn't communicate with backend
6. **Broken Navigation**: Sidebar links to non-existent pages

## Implementation Checklist

### 1. Authentication Setup ✅ (PARTIAL)
- [x] Created AuthContext (`frontend/contexts/AuthContext.tsx`)
- [ ] Wrap app with AuthProvider in `frontend/app/layout.tsx`
- [ ] Update login page to use AuthContext
- [ ] Redirect to /login if not authenticated
- [ ] Remove hardcoded "Priya Sharma" from sidebar
- [ ] Display authenticated user's name and role

### 2. Missing Pages (Need Creation)
- [ ] `frontend/app/conversation/page.tsx` - Conversation interface
- [ ] `frontend/app/knowledge/page.tsx` - Knowledge Base (RAG)
- [ ] `frontend/app/mcp/page.tsx` - MCP Tools interface
- [ ] `frontend/app/candidates/page.tsx` - Candidates list
- [ ] `frontend/app/settings/page.tsx` - User settings

### 3. API Integration Services (Need Creation)
- [ ] `frontend/services/api.ts` - Centralized API client
- [ ] `frontend/hooks/useDashboard.ts` - Dashboard data hook
- [ ] `frontend/hooks/useCandidates.ts` - Candidates data hook
- [ ] `frontend/hooks/useKnowledge.ts` - Knowledge Base hook
- [ ] `frontend/hooks/useMCP.ts` - MCP Tools hook

### 4. Dashboard Integration
- [ ] Replace static KPIs with live data from `/api/analytics/overview`
- [ ] Connect "Start Recruiting" button to /conversation
- [ ] Connect "View Analytics" button to /analytics
- [ ] Add error boundaries for API failures

### 5. Conversation Page
- [ ] Reuse existing ConversationDashboard component
- [ ] Connect to backend conversation APIs
- [ ] Implement voice + text hybrid interaction
- [ ] Show live AI thinking stages
- [ ] Connect WorkflowProgress to live SSE

### 6. Analytics Page (Existing)
- [ ] Already exists at `frontend/app/analytics/page.tsx`
- [ ] Already uses `useAnalytics` hook
- [ ] Verify connection to `/api/analytics/overview`
- [ ] Add error handling for API failures

### 7. Knowledge Base Page
- [ ] Create page with RAG interface
- [ ] Connect to `/api/knowledge/*` endpoints
- [ ] Display knowledge bases and documents
- [ ] Implement query interface

### 8. MCP Tools Page
- [ ] Create page showing available MCP tools
- [ ] Connect to `/api/mcp/*` endpoints
- [ ] Display tool status and usage
- [ ] Implement tool invocation interface

### 9. Candidates Page
- [ ] Create page listing candidates
- [ ] Connect to `/api/recruitment/*` endpoints
- [ ] Use CandidateCard component
- [ ] Implement filtering and search

### 10. Settings Page
- [ ] Create basic settings page
- [ ] User profile section
- [ ] Notification preferences
- [ ] Account settings

### 11. Navigation Fixes
- [ ] Update AppSidebar to use authenticated user
- [ ] Ensure all sidebar links point to valid routes
- [ ] Add active state styling
- [ ] Handle loading states

### 12. Error Handling
- [ ] Create ErrorBoundary component
- [ ] Add fallback UI for API failures
- [ ] Graceful degradation when backend unavailable
- [ ] User-friendly error messages

### 13. Cleanup
- [ ] Remove all placeholder data
- [ ] Remove "Priya Sharma" references
- [ ] Remove fake KPIs
- [ ] Remove demo analytics
- [ ] Remove mock candidates
- [ ] Remove mock workflows

### 14. Build & Verify
- [ ] Run frontend build
- [ ] Verify all routes work
- [ ] Test authentication flow
- [ ] Test API integration
- [ ] Document any remaining issues

## File Modifications Required

### New Files to Create
1. `frontend/contexts/AuthContext.tsx` ✅ Created
2. `frontend/services/api.ts` - API client
3. `frontend/hooks/useDashboard.ts` - Dashboard data
4. `frontend/hooks/useCandidates.ts` - Candidates data
5. `frontend/hooks/useKnowledge.ts` - Knowledge Base
6. `frontend/hooks/useMCP.ts` - MCP Tools
7. `frontend/app/conversation/page.tsx` - Conversation
8. `frontend/app/knowledge/page.tsx` - Knowledge Base
9. `frontend/app/mcp/page.tsx` - MCP Tools
10. `frontend/app/candidates/page.tsx` - Candidates
11. `frontend/app/settings/page.tsx` - Settings
12. `frontend/components/common/ErrorBoundary.tsx` - Error handling

### Files to Modify
1. `frontend/app/layout.tsx` - Add AuthProvider
2. `frontend/app/page.tsx` - Add auth check, redirect to login
3. `frontend/app/login/page.tsx` - Use AuthContext
4. `frontend/components/layout/AppSidebar.tsx` - Use authenticated user
5. `frontend/components/DashboardShell.tsx` - Connect to backend APIs
6. `frontend/components/ConversationDashboard.tsx` - Connect to backend
7. `frontend/components/WorkflowProgress.tsx` - Connect to live SSE

## API Endpoints to Integrate

### Authentication
- `POST /api/auth/login` - Login
- `POST /api/auth/logout` - Logout
- `POST /api/auth/refresh` - Refresh token
- `GET /api/auth/me` - Get current user

### Analytics
- `GET /api/analytics/overview` - Dashboard KPIs and metrics

### Recruitment
- `GET /api/recruitment/candidates` - List candidates
- `GET /api/recruitment/jobs` - List jobs
- `POST /api/recruitment/match` - Match candidates

### Knowledge Base
- `GET /api/knowledge/bases` - List knowledge bases
- `GET /api/knowledge/query` - Query knowledge
- `POST /api/knowledge/documents` - Upload documents

### MCP Tools
- `GET /api/mcp/tools` - List available tools
- `POST /api/mcp/call` - Invoke tool

### Conversation
- `POST /api/conversation/process` - Process message
- `WS /api/conversation/stream` - Streaming responses

## Estimated Effort

- **Auth Setup**: 2-3 hours
- **Missing Pages**: 4-6 hours
- **API Integration**: 4-6 hours
- **Testing & Bug Fixes**: 2-3 hours
- **Total**: 12-18 hours

## Priority Order

1. **High**: Auth setup + protect routes
2. **High**: Dashboard API integration
3. **High**: Create missing pages (conversation, candidates)
4. **Medium**: Analytics verification
5. **Medium**: Knowledge Base page
6. **Medium**: MCP Tools page
7. **Low**: Settings page
8. **Low**: Polish and error handling

## Notes

- Do NOT redesign the UI
- Do NOT modify backend business logic
- Only integrate frontend with existing backend
- Keep existing component structure where possible
- Use existing hooks and services where available
- Maintain backward compatibility with existing code

---

**Created:** 2026-08-05
**Status:** Planning Phase
**Next Steps:** Begin with Auth setup and route protection