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

# Get all trial IDs user has access to (for dashboard lists)
trial_ids: List[int] = await checker.get_accessible_trial_ids(
    user_id=user_id,
    org_id=org_id,
    is_kitsa_admin=False,
)

# Get permission summary for a specific trial (for handler optimization)
summary: Dict = await checker.get_trial_access_summary(user_id, org_id, trial_id)
# Returns: {"broad_access": True}  OR  {"broad_access": False, "accessible_modules": [...], "accessible_deliverables": [...]}

# Cache invalidation (call after any permission grant/revoke)
await checker.invalidate_user_cache(user_id, org_id, trial_id=None)  # trial_id=None clears all
await checker.invalidate_user_cache(user_id, org_id, trial_id=123)    # Granular: clear single trial
await checker.invalidate_team_cache(team_id, trial_id=None)           # Clear for all team members
```

### How `_load_trial()` works — per-trial on-demand loading

Each trial's permissions are loaded independently on first access. The method runs **exactly 5 DB queries per trial** (or 0 if Redis cache hit):

### How `_load_trial()` works — per-trial on-demand loading

Each trial's permissions are loaded independently on first access. The method runs **exactly 5 DB queries per trial** (or 0 if Redis cache hit):

| # | Query | What it fetches |
|---|-------|-----------------|
| 1 | `MyTrialUser WHERE user_id + trial_id + is_owner=True` | Check if user is owner of this specific trial |
| 2 | `UNION ALL MyTrialUserTrialAccess ∪ MyTrialTeamTrialAccess` (filtered by trial_id) | Trial-level explicit access rows for this trial |
| 3 | `UNION ALL MyTrialUserModuleAccess ∪ MyTrialTeamModuleAccess` (JOIN to modules filtered by trial_id) | Module-level explicit access rows for modules in this trial |
| 4 | `UNION ALL MyTrialUserDeliverableAccess ∪ MyTrialTeamDeliverableAccess` (JOIN to deliverables filtered by trial_id) | Deliverable-level explicit access rows for deliverables in this trial |
| 5 | `UNION ALL MyTrialUserSectionAccess ∪ MyTrialTeamSectionAccess` (JOIN to sections filtered by trial_id) | Section-level explicit access rows for sections in this trial |

Additional metadata queries (run once per trial after the 5 permission queries):
- If any module grants exist: fetch module metadata (trial_id, module_type)
- If any deliverable grants exist: fetch deliverable metadata (trial_id, module_id, module_type)
- If any section grants exist: fetch section metadata (trial_id, deliverable_id, module_id, module_type)

Results stored in a `TrialPermissions` dataclass:

```python
@dataclass
class TrialPermissions:
    is_owner: bool                          # Owner of this trial?
    explicit: Dict[str, int]                # "trial:X" / "module:Y" / "deliv:Z" / "section:W" → AccessLevel.value
    module_meta: Dict[int, Dict]            # module_id → {trial_id, module_type}
    deliv_meta: Dict[int, Dict]             # deliv_id → {trial_id, module_id, module_type}
    section_meta: Dict[int, Dict]           # section_id → {trial_id, deliverable_id, module_id, module_type}
```

This structure is cached in Redis at `access:{org_id}:{user_id}:{trial_id}` for 7 days.

All subsequent `check_*()` calls for the same trial read from Redis — zero additional DB queries.

### Resolution (`_resolve_effective`) — pure Python

```
check_section_access(trial_id, module_id, deliverable_id, section_id)

1. trial permissions loaded? → await _load_trial(user_id, org_id, trial_id)
2. is_owner == True?  → ADMIN immediately
3. Walk chain from most-specific to least-specific:
     section → deliverable → module → trial
4. First DENY encountered anywhere in the chain → DENY (blocks everything)
5. Most specific explicit non-DENY grant wins
6. No explicit grant at any level → NONE
```

### Cache layers (multi-container safe)

| Layer | Scope | Lifetime | Notes |
|-------|-------|----------|-------|
| Redis per-trial | `access:{org_id}:{user_id}:{trial_id}` | 7-day TTL | Shared across ALL containers - granular invalidation |
| Redis trial list | `access:trials:{org_id}:{user_id}` | 7-day TTL | List of accessible trial IDs for dashboard |
| Redis admin trial list | `access:trials:admin:{org_id}` | 7-day TTL | All trials in org (kitsa admin fast path) |

**No in-memory cache** — Redis only for multi-container consistency. Each container reads from shared Redis, ensuring instant propagation of permission changes.

**Redis key patterns (hybrid per-trial caching):**
```
# Per-trial permission data (granular)
access:{org_id}:{user_id}:{trial_id}  → {is_owner, explicit, module_meta, deliv_meta, section_meta}

# Trial list for dashboard
access:trials:{org_id}:{user_id}      → [1, 2, 3, 5, 8]

# Kitsa admin trial list (separate cache)
access:trials:admin:{org_id}          → [all trial IDs in org]
```

**What is stored under `access:{org_id}:{user_id}:{trial_id}`:**
```json
{
  "is_owner": true,
  "explicit": {
    "trial:3":    1,     // AccessLevel.VIEW = 1
    "module:11":  2,     // AccessLevel.MEMBER = 2
    "deliv:55":   -1,    // AccessLevel.DENY = -1
    "section:99": 3      // AccessLevel.ADMIN = 3
  },
  "module_meta": {
    "11": {"trial_id": 3, "module_type": "kscribe"}
  },
  "deliv_meta": {
    "55": {"trial_id": 3, "module_id": 11, "module_type": "kscribe"}
  },
  "section_meta": {
    "99": {"trial_id": 3, "deliverable_id": 55, "module_id": 11, "module_type": "kscribe"}
  }
}
```

**Invalidation strategies:**
- **Granular:** `invalidate_user_cache(user_id, org_id, trial_id=123)` deletes only `access:{org_id}:{user_id}:{trial_id}` + trial list
- **Global:** `invalidate_user_cache(user_id, org_id, trial_id=None)` deletes trial list + all per-trial keys via `keys()` pattern match
- **Team:** `invalidate_team_cache(team_id, trial_id=...)` applies to all team members

Benefits of per-trial caching:
- **Lazy loading:** Only cache trials the user actually accesses
- **Granular invalidation:** Permission change on Trial A doesn't invalidate Trial B, C, D...
- **Smaller cache keys:** ~1-5KB per trial vs. potentially 100KB+ for all trials
- **Multi-container safe:** No in-memory state; all containers share Redis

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

Every module dashboard (`kscribe`, `site_selection`, `pre_screening`) follows the same structure:

```python
# Step 1: Get all trials user has access to
checker = PermissionChecker(db)
all_accessible_trial_ids = await checker.get_accessible_trial_ids(
    user_id=form.user_id,
    org_id=form.org_id,
    is_kitsa_admin=form.is_kitsa_admin,
)

# Step 2: Filter to trials that have this module type
module_map = await fetch_trial_module_map(db, all_accessible_trial_ids, ModuleType.KSCRIBE)
accessible_trial_ids = list(module_map.keys())

# Step 3: Apply additional filters (search, status, tags)
query = select(MyTrial).where(MyTrial.id.in_(accessible_trial_ids))
if form.search:
    query = query.where(or_(
        MyTrial.trial_title.ilike(f"%{form.search}%"),
        MyTrial.trial_display_id.ilike(f"%{form.search}%"),
    ))
# ... apply other filters

# Step 4: Count, paginate, and return
total = await db.scalar(select(func.count()).select_from(query.subquery()))
query = query.order_by(...).offset(...).limit(...)
trials = (await db.execute(query)).scalars().all()

# Step 5: Attach module metadata from module_map
for trial in trials:
    trial.kscribe_module = module_map.get(trial.id, {})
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

## 10. Core Permission Methods — Implementation Details

### `get_accessible_trial_ids(user_id, org_id, is_kitsa_admin)`

Returns flat list of all trial IDs the user has VIEW+ access to. Used for dashboards and trial lists.

**For Kitsa admins:**
1. Check admin cache: `access:trials:admin:{org_id}`
2. If miss: `SELECT id FROM my_trials WHERE org_id = X`
3. Cache result and return

**For normal users:**
1. Check cache: `access:trials:{org_id}:{user_id}`
2. If miss: Discover trials from all grant tables:
   - Owner trials: `SELECT trial_id FROM my_trial_users WHERE user_id + is_owner=True`
   - Trial-level grants: UNION user direct + team grants (WHERE access_level >= VIEW)
   - Module-level grants: JOIN to `my_trial_modules`, get distinct trial_ids
   - Deliverable-level grants: JOIN to `my_trial_deliverables`, get distinct trial_ids
   - Section-level grants: JOIN to `my_trial_sections`, get distinct trial_ids
3. Combine all, cache at `access:trials:{org_id}:{user_id}`, and return

**Query count:** 1 (admin) or 5 UNION queries (normal user) on cold load, 0 on cache hit.

### `get_trial_access_summary(user_id, org_id, trial_id)`

Returns permission summary for one trial. Optimized for handlers that need to filter resources within a trial.

**Returns:**
```python
# If user has trial-level or owner access:
{"broad_access": True}

# If user has only granular (module/deliverable) access:
{
    "broad_access": False,
    "accessible_modules": [10, 20, 30],
    "accessible_deliverables": [100, 200, 300]
}
```

**Implementation:**
1. Check cache: `access:{org_id}:{user_id}:{trial_id}`
2. If miss: Call `_load_trial()` (5 queries)
3. Compute summary:
   - If `is_owner` or `explicit["trial:{trial_id}"] >= VIEW` → `broad_access: True`
   - Else: collect module_ids and deliv_ids from `explicit` dict where level >= VIEW
4. Cache summary and return

**Use case:** Data hub list handler uses this to pre-filter documents by accessible modules/deliverables.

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
- **Redis-only caching (no in-memory).** Multi-container deployment requires shared cache. All containers read from Redis to ensure consistency.
- **Per-trial caching.** Each trial cached independently at `access:{org_id}:{user_id}:{trial_id}` for granular invalidation.
- **Trial list cached separately** at `access:trials:{org_id}:{user_id}` for efficient dashboard queries.
- **PermissionChecker is per-request.** Created via `Depends(get_permission_checker)` — FastAPI reuses it within one request but never across requests.

---

## 15. Architecture: Multi-Container Design

### Why Redis-Only Caching?

In production, multiple FastAPI containers run behind a load balancer. Each container is a separate Python process with isolated memory.

**Problem with in-memory caching:**
- ❌ Cache invalidation in Container A doesn't affect Containers B, C, D
- ❌ Containers serve stale permission data indefinitely
- ❌ User granted access in one request might be denied in the next (different container)
- ❌ Unpredictable behavior, hard to debug

**Solution: Redis-only caching**
- ✅ Single source of truth shared by all containers
- ✅ Permission change propagates instantly to all containers
- ✅ Predictable, consistent behavior
- ✅ Horizontal scaling without state synchronization issues

### Performance Characteristics

| Operation | Cold (no cache) | Warm (Redis hit) | Notes |
|-----------|----------------|------------------|-------|
| `check_trial_access()` | ~50-100ms (5 queries) | ~1-2ms | First check loads trial, subsequent checks use Redis |
| `check_deliverable_access()` | ~50-100ms | ~1-2ms | Loads entire trial permission structure |
| `get_accessible_trial_ids()` | ~100-200ms (5 UNIONs) | ~1-2ms | Discovers all accessible trials |
| `get_trial_access_summary()` | ~50-100ms | ~1-2ms | Optimized for filtering within a trial |

**Cache hit rate:** Typically >95% in production (7-day TTL, only missed after permission changes or cold start)

**Multi-container overhead:** Negligible (~0.5-1ms network latency to Redis vs. local memory access)

### Invalidation Strategy

**Granular (recommended for most permission changes):**
```python
# Only clears one trial + trial list
await checker.invalidate_user_cache(user_id, org_id, trial_id=123)
```

**Global (use when user joins/leaves a team):**
```python
# Clears all trials + trial list for the user
await checker.invalidate_user_cache(user_id, org_id, trial_id=None)
```

**Team invalidation (automatically handles all members):**
```python
# Clears for all active team members
await checker.invalidate_team_cache(team_id, trial_id=123)  # or trial_id=None for all
```

### Scalability

- **Horizontal:** Add containers without state synchronization concerns
- **Cache size:** ~1-5KB per trial per user (efficient even with 1000s of trials)
- **Database load:** Reduced by 95%+ due to high cache hit rate
- **Invalidation cost:** O(team_size) for team changes, O(1) for user changes
