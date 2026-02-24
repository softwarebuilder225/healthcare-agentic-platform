# Permission System — LLM Programming Guide

> **Purpose:** Concise reference for writing new permission-aware code. Covers all patterns, import paths, class names, and decisions already established in this codebase. Read this before writing any route or handler that touches trial data.

---

## 1. Access Levels

```python
# common.sqlalchemy_models.my_trials._main.enum.AccessLevel
DENY    # Explicit block — overrides everything, including trial ownership
NONE    # No access (default)
VIEW    # Read-only (GET APIs)
MEMBER  # Read + Write (GET + POST/PUT/PATCH/DELETE)
ADMIN   # Read + Write + grant/revoke permissions to other users

# Ordered:  DENY < NONE < VIEW < MEMBER < ADMIN
# Comparison operators are implemented: level >= AccessLevel.VIEW
```

---

## 2. Resource Hierarchy

```
Trial
  └── Module          (ModuleType: kscribe | site_selection | pre_screening)
        └── Deliverable
              └── Section
                    └── Stage       ← NOT a permission level; workflow only
```

**Stages are NOT part of the permission hierarchy.** They are controlled by the workflow system (`my_trial_workflow_stages`, `my_trial_workflow_stage_members`) and are orthogonal to permissions.

---

## 3. Resolution Rules (hard decisions — do not change)

| Rule | Description |
|------|-------------|
| **DENY wins absolutely** | Any DENY (user direct or team) blocks everything, including trial owner |
| **Kitsa admin bypasses all** | `org_type == "kitsa"` + `role in ["admin","superadmin"]` → auto ADMIN everywhere, cannot be denied |
| **Trial owner bypasses DENY** | `MyTrialUser.is_owner == True` → auto ADMIN on entire trial, DENY does NOT apply |
| **Highest permission wins** | `final = max(user_direct, team_1, team_2, …)` — user gets the best of all sources |
| **Specific beats general** | Section permission overrides inherited deliverable/module/trial permission |
| **Parent inherits down** | No explicit child permission → inherits from parent (section → deliverable → module → trial) |
| **Team DENY also blocks** | A team can be given DENY; all team members are blocked regardless of their direct permissions |

---

## 4. Database Tables

### User permission tables (schema: `my_trials`)

| Table | SQLAlchemy Class | Unique key |
|-------|-----------------|------------|
| `my_trial_users` | `MyTrialUser` | `(trial_id, user_id, org_id)` |
| `my_trial_user_trial_access` | `MyTrialUserTrialAccess` | `(trial_id, org_id, user_id)` |
| `my_trial_user_module_access` | `MyTrialUserModuleAccess` | `(module_id, org_id, user_id)` |
| `my_trial_user_deliverable_access` | `MyTrialUserDeliverableAccess` | `(deliverable_id, org_id, user_id)` |
| `my_trial_user_section_access` | `MyTrialUserSectionAccess` | `(section_id, org_id, user_id)` |

### Team tables (schema: `my_trials`)

| Table | SQLAlchemy Class | Notes |
|-------|-----------------|-------|
| `my_trial_teams` | `MyTrialTeam` | Trial-scoped, no `org_id` (enables cross-org teams) |
| `my_trial_team_members` | `MyTrialTeamMember` | `(team_id, user_id, org_id)` |
| `my_trial_team_trial_access` | `MyTrialTeamTrialAccess` | `(trial_id, team_id)` |
| `my_trial_team_module_access` | `MyTrialTeamModuleAccess` | `(module_id, team_id)` |
| `my_trial_team_deliverable_access` | `MyTrialTeamDeliverableAccess` | `(deliverable_id, team_id)` |
| `my_trial_team_section_access` | `MyTrialTeamSectionAccess` | `(section_id, team_id)` |

### Core trial hierarchy tables (schema: `my_trials`)

| Table | SQLAlchemy Class | Key columns |
|-------|-----------------|-------------|
| `my_trials` | `MyTrial` | `id, trial_uq_id, trial_display_id, trial_title, status, phase, org_id, conditions, tags` |
| `my_trial_modules` | `MyTrialModule` | `id, trial_id, module_type (enum), status, is_active` |
| `my_trial_deliverables` | `MyTrialDeliverable` | `id, trial_id, module_id, is_active` |
| `my_trial_sections` | `MyTrialSection` | `id, trial_id, module_id, deliverable_id, is_active` |

---

## 5. Import Paths

```python
# Enums
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel, ModuleType, TrialStatus

# User access models
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
    MyTrialUser,
    MyTrialUserTrialAccess, MyTrialUserModuleAccess,
    MyTrialUserDeliverableAccess, MyTrialUserSectionAccess,
)

# Team models
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import (
    MyTrialTeam, MyTrialTeamMember,
    MyTrialTeamTrialAccess, MyTrialTeamModuleAccess,
    MyTrialTeamDeliverableAccess, MyTrialTeamSectionAccess,
)

# Core trial models
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrial, MyTrialModule, MyTrialDeliverable, MyTrialSection,
)

# Permission checker (main service)
from common.permissions.permission_checker import PermissionChecker

# FastAPI dependencies (route protection)
from common.permissions.dependencies import (
    require_trial_access,
    require_module_access,
    require_deliverable_access,
    require_section_access,
    get_permission_checker,
    get_current_user_permissions,
)

# Shared utilities
from common.permissions.utils_permissions import fetch_trial_module_map

# Auth
from common.auth.dependencies import CurrentUserContext, get_current_user_context

# DB
from common.db.multi_db_dependencies import PortalDB      # AsyncSession for portal DB
from common.db.session import get_async_db
```

---

## 6. PermissionChecker — Core Service

```python
# Location: _common/common/permissions/permission_checker.py
# Instantiated fresh per HTTP request via Depends() — do NOT make it a singleton

checker = PermissionChecker(db)   # db is AsyncSession

# Single resource checks → (has_access: bool, actual_level: AccessLevel)
has, level = await checker.check_trial_access(user_id, org_id, trial_id, AccessLevel.VIEW)
has, level = await checker.check_module_access(user_id, org_id, trial_id, module_id, AccessLevel.MEMBER)
has, level = await checker.check_deliverable_access(user_id, org_id, trial_id, module_id, deliverable_id, AccessLevel.VIEW)
has, level = await checker.check_section_access(user_id, org_id, trial_id, module_id, deliverable_id, section_id, AccessLevel.VIEW)

# Bulk: get all trial IDs accessible via a module type (for dashboard lists)
trial_ids: List[int] = await checker.get_accessible_trial_ids_for_module(
    user_id=user_id,
    org_id=org_id,
    module_type=ModuleType.KSCRIBE.value,   # pass .value (string), not the enum
    is_kitsa_admin=False,
)

# Cache invalidation (call after any permission grant/revoke)
await checker.invalidate_user_cache(user_id, org_id)
await checker.invalidate_team_cache(team_id)
```

### How `_load()` works — what is fetched and stored

The first `check_*()` call on a fresh instance triggers `_load(user_id, org_id)`. It runs **exactly 5 DB queries**, regardless of how many trials exist or whether the user belongs to any teams:

| # | Query | What it fetches |
|---|-------|-----------------|
| 1 | `MyTrialUser WHERE user_id + is_owner=True` | All trial IDs where the user is an owner (bypasses DENY) |
| 2 | `UNION ALL MyTrialUserTrialAccess ∪ MyTrialTeamTrialAccess JOIN team members` | All trial-level explicit access rows for user + their teams |
| 3 | `UNION ALL MyTrialUserModuleAccess ∪ MyTrialTeamModuleAccess JOIN team members` | All module-level explicit access rows for user + their teams |
| 4 | `UNION ALL MyTrialUserDeliverableAccess ∪ MyTrialTeamDeliverableAccess JOIN team members` | All deliverable-level explicit access rows for user + their teams |
| 5 | `UNION ALL MyTrialUserSectionAccess ∪ MyTrialTeamSectionAccess JOIN team members` | All section-level explicit access rows for user + their teams |

The UNION queries join through `MyTrialTeamMember` inline — there is no separate "fetch team IDs first" step.

Results are merged in Python (DENY-wins + max-grant across all rows for the same component) and stored as:

```python
# _owner_trial_ids: Set[int]
{1, 7, 42}   # trial IDs where user is owner → always ADMIN, DENY doesn't apply

# _explicit: Dict[str, AccessLevel]
{
    "trial:3":    AccessLevel.VIEW,
    "module:11":  AccessLevel.MEMBER,
    "deliv:55":   AccessLevel.DENY,
    "section:99": AccessLevel.ADMIN,
    # ...one entry per component that has a non-NONE resolved level
}
```

All subsequent `check_*()` calls use only these two Python dicts — zero additional DB queries.

### Resolution (`_resolve_effective`) — pure Python

```
check_section_access(trial_id, module_id, deliverable_id, section_id)

1. trial_id in _owner_trial_ids?  → ADMIN immediately
2. Walk chain from most-specific to least-specific:
     section → deliverable → module → trial
3. First DENY encountered anywhere in the chain → DENY (blocks everything)
4. Most specific explicit non-DENY grant wins
5. No explicit grant at any level → NONE
```

### Cache layers

| Layer | Scope | Lifetime |
|-------|-------|----------|
| In-memory `_explicit` / `_owner_trial_ids` | Per-request on `PermissionChecker` instance | One HTTP request (GC'd after response) |
| Redis `access:{org_id}:{user_id}` | Shared Redis cluster (all containers) | 7-day TTL; deleted immediately by `invalidate_user_cache` |
| Redis `access:trials_for_module:{user_id}:{org_id}:{module_type}` | Shared Redis | 7-day TTL; deleted by `invalidate_user_cache` (wildcard) |

**Redis key patterns:**
```
access:{org_id}:{user_id}                                    ← full permission snapshot (all trials, all levels)
access:trials_for_module:{user_id}:{org_id}:{module_type}    ← cached result of get_accessible_trial_ids_for_module
```

**What is stored under `access:{org_id}:{user_id}`:**
```json
{
  "owner_trial_ids": [1, 7, 42],
  "explicit": {
    "trial:3":    "view",
    "module:11":  "member",
    "deliv:55":   "deny",
    "section:99": "admin"
  }
}
```

**Invalidation:** one `DEL access:{org_id}:{user_id}` wipes the entire snapshot. The next request re-runs 5 queries and rebuilds it. No per-trial or per-resource key management needed.

---

## 7. Route Protection Patterns

### Pattern A — Dependency guard (recommended for single-resource routes)

```python
from fastapi import APIRouter, Depends
from common.permissions.dependencies import require_trial_access
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

router = APIRouter()

@router.get("/trials/{trial_id}/something")
async def get_something(
    trial_id: int,
    user_context: dict = Depends(require_trial_access(AccessLevel.VIEW)),
):
    # user_context dict is enriched with "trial_access_level"
    actual_level = user_context["trial_access_level"]
    ...
```

Available factories: `require_trial_access`, `require_module_access`, `require_deliverable_access`, `require_section_access`

All raise `HTTP 403` automatically if the level is insufficient.

### Pattern B — Kitsa admin check in route (for dashboard/list endpoints)

```python
from common.auth.dependencies import CurrentUserContext
from common.db.multi_db_dependencies import PortalDB

def _is_kitsa_admin(user_context: dict) -> bool:
    return (
        user_context.get("org_type") == "kitsa"
        and user_context.get("role") in ("admin", "superadmin")
    )

@router.get("/dashboard/trials")
async def get_trials(user_context: CurrentUserContext, db: PortalDB):
    checker = PermissionChecker(db)
    trial_ids = await checker.get_accessible_trial_ids_for_module(
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        module_type=ModuleType.KSCRIBE.value,
        is_kitsa_admin=_is_kitsa_admin(user_context),
    )
    ...
```

### CurrentUserContext shape

```python
# Returns dict from JWT:
{
    "user_id": int,
    "active_org_id": int,
    "role": str,           # e.g., "admin", "superadmin", "member"
    "org_type": str,       # "kitsa" for internal admins
    "jti": str,
}
```

---

## 8. Shared Utility: `fetch_trial_module_map`

Use this in any module dashboard handler to get module metadata for a page of trials without N+1 queries:

```python
from common.permissions.utils_permissions import fetch_trial_module_map
from common.sqlalchemy_models.my_trials._main.enum import ModuleType

module_map = await fetch_trial_module_map(db, trial_ids_on_page, ModuleType.KSCRIBE)
# Returns: {trial_id: {"module_id": int, "status": str | None}}

# Usage in response:
kscribe_module = module_map.get(trial.id, {})
```

---

## 9. Established Pattern: Module Dashboard Handler

Every module dashboard (`kscribe`, `site_selection`, `pre_screening`) follows the same 4-step handler structure:

```
Step 1: PermissionChecker.get_accessible_trial_ids_for_module(...)
Step 2: SELECT MyTrial WHERE id IN (accessible_ids) + optional filters (search/status/tags)
Step 3: COUNT(*) for pagination + ORDER BY + OFFSET/LIMIT
Step 4: fetch_trial_module_map(db, page_trial_ids, ModuleType.X)  → attach to response
```

**Reference implementation:** [src-backend-app/kscribe/dashboard/handler_kscribe_trials_list.py](../src-backend-app/kscribe/dashboard/handler_kscribe_trials_list.py)

**Routing convention:**
```
GET /{module}/dashboard/trials
    → src-backend-app/{module}/dashboard/handler_{module}_trials_list.py  (handler)
    → src-backend-app/{module}/dashboard/{module}_dashboard_routes.py     (router)
    → src-backend-app/{module}/{module}_routes.py                         (top-level router)
    → src-backend-app/main.py  app.include_router(…, prefix="/{module}")
```

---

## 10. `get_accessible_trial_ids_for_module` — Resolution Logic

For a normal user (not Kitsa admin), the method now uses the full permission snapshot
(`_load()`) and resolves trial IDs with 1–2 targeted queries, rather than its own independent
multi-query approach. This means `_load()` is always called, so the `access:{org_id}:{user_id}`
Redis key is always warmed — any `check_*()` call in the same request costs zero DB queries.

```
1. _load(user_id, org_id)
   → 5 DB queries (or 0 if Redis hit on access:{org_id}:{user_id})
   → populates _explicit and _owner_trial_ids

2. One DB query: SELECT module_id, trial_id FROM my_trial_modules
                  WHERE module_type = X AND is_active = True
   → builds trial_module_map {trial_id → module_id}
   → builds module_to_trial {module_id → trial_id}

3. Collect candidate trial IDs from _explicit:
   a. _owner_trial_ids ∩ all_type_trial_ids
   b. trial:{id} keys → trial_id in all_type_trial_ids
   c. module:{id} keys → module_id in module_to_trial

4. Optional second query (only when user has deliverable-level grants):
   SELECT d.id, d.module_id, m.trial_id
   FROM my_trial_deliverables d JOIN my_trial_modules m
   WHERE d.id IN (deliv_ids_from_explicit) AND m.module_type = X
   → resolves deliv_id → (trial_id, module_id)

5. For each non-owner candidate trial_id:
   level = _resolve_effective(trial_id, module_id[, deliverable_id])
   → pure Python; DENY at trial or module level blocks access
   → if level >= VIEW: include in result

6. owners always included (no DENY check)
```

**Total DB queries: 6 (or 1 on Redis hit), down from the previous 8–12 independent queries.**
The access:{org_id}:{user_id} snapshot is always populated as a side effect.

---

## 11. List Endpoint Filtering Rule

**Every list endpoint must only return resources the user has VIEW+ access to.** The backend always pre-filters; the frontend never needs to hide anything.

```
GET /trials                  → only trials where user has VIEW+ at trial level
GET /trials/{id}/modules     → only modules where user has VIEW+ (direct or inherited)
GET /trials/{id}/deliverables → only deliverables where user has VIEW+ (direct, team, or inherited)
GET /trials/{id}/sections    → only sections where user has VIEW+ (direct, team, or inherited)
```

**Implementation pattern for list handlers:**
1. Resolve accessible IDs via `PermissionChecker` (or `get_accessible_trial_ids_for_module` for module dashboards)
2. `SELECT … WHERE id IN (accessible_ids)` + apply optional filters (search, status, tags)
3. Return only the filtered set — never return all and let the client filter

If a user has no access to a trial at all, that trial is **invisible** — it does not appear in any list, and direct URL access returns HTTP 403.

---

## 12. Permissions vs Workflow (Two Independent Gates)

Editing content requires **both** to be true simultaneously:

```
can_edit_content = (
    user_permission >= AccessLevel.MEMBER        # Permission gate
    AND user is in current workflow stage members # Workflow gate
    AND current stage has editable = True         # Workflow gate
)
```

**Permissions control resource access (read/write authorization):**
- `VIEW` → GET APIs only
- `MEMBER` → GET + POST/PUT/PATCH/DELETE APIs; but workflow may still block editing
- `ADMIN` → all MEMBER + grant/revoke permissions to others

**Workflow controls process flow (who can edit when):**
- Managed via `my_trial_workflow_stages` + `my_trial_workflow_stage_members` tables
- A user with `MEMBER` permission who is NOT assigned to the current workflow stage can VIEW but NOT edit
- Even `ADMIN` users must be assigned to the stage to edit content at that stage
- `Stage Editable = OFF` (e.g. during Review) locks content for everyone regardless of permission

**Workflow assignment UX note:** The dropdown to add a user to a workflow stage should only show users who have at least VIEW+ permission on that section (can't assign someone who can't even see the resource).

**Kitsa admins and trial owners** bypass both the permission gate AND the workflow gate.

---

## 13. Permission Management API — Planned Endpoint Patterns

These routes are to be implemented under `/my_trials/{trial_id}/permissions/` and `/my_trials/{trial_id}/teams/`. The patterns below are the agreed design.

### Team management (`/my_trials/{trial_id}/teams/`)

| Method | Path | Description | Required permission |
|--------|------|-------------|-------------------|
| `POST` | `create` | Create a team | ADMIN at trial level |
| `GET` | `list` | List teams (admins see all; others see own teams) | VIEW |
| `GET` | `{team_id}/detail` | Team details + members + permissions | Team member / ADMIN |
| `POST` | `{team_id}/members/add` | Add users to team | Team manager / ADMIN |
| `DELETE` | `{team_id}/members/{user_id}` | Remove user from team | Team manager / ADMIN |
| `POST` | `{team_id}/managers/add` | Promote user to team manager | Trial owner / Kitsa admin |

### Permission grants/revokes (`/my_trials/{trial_id}/permissions/`)

| Method | Path | Body | Required permission |
|--------|------|------|-------------------|
| `GET` | `overview` | — | Trial owner / ADMIN / Kitsa admin |
| `GET` | `user/{user_id}` | — | Trial owner / ADMIN / self |
| `POST` | `grant/user` | `{user_id, org_id, resource_type, resource_id, access_level, notes?}` | ADMIN at that resource |
| `POST` | `grant/team` | `{team_id, resource_type, resource_id, access_level, notes?}` | ADMIN at that resource |
| `DELETE` | `revoke/user` | `{user_id, org_id, resource_type, resource_id}` | ADMIN at that resource |
| `DELETE` | `revoke/team` | `{team_id, resource_type, resource_id}` | ADMIN at that resource |
| `GET` | `{resource_type}/{resource_id}/list` | — | ADMIN / Trial owner |
| `GET` | `audit/logs` | query params: user_id, team_id, resource_type, action, date range, page | Trial owner / Kitsa admin |

**`resource_type` values:** `"trial"` | `"module"` | `"deliverable"` | `"section"`

**After any grant or revoke, always call:**
```python
await checker.invalidate_user_cache(user_id, org_id)
# or for team permission changes:
await checker.invalidate_team_cache(team_id)
```

---

## 14. Key Decisions to Preserve

- **Stages are workflow, not permissions.** Never add stage-level access to `PermissionChecker`.
- **`MyTrialUserStageAccess` exists** but is for legacy/workflow membership, not the permission hierarchy.
- **`MyTrialUser.is_owner`** is the source of truth for owner bypass — not `MyTrialUserTrialAccess.is_owner` (both columns exist; use `MyTrialUser`).
- **All permission tables use `is_active` soft-delete.** Always filter `is_active == True`.
- **`org_id` is always required** for user permission lookups (users from different orgs can collaborate on the same trial).
- **Teams have no `org_id`** — the team itself is trial-scoped and cross-org; `MyTrialTeamMember.org_id` tracks which org each member represents.
- **Redis key invalidation uses `keys()` glob patterns** — acceptable because permission cache keys are structured and bounded.
- **L1 cache is per-request-safe.** `PermissionChecker` is created via `Depends(get_permission_checker)` (no `use_cache=False`) so FastAPI reuses it within one request graph but never across requests.
