import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteStatus

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation, OrganizationSiteAssociation, KitsaCtGovSiteMapping
from common.sqlalchemy_models.sites.metrics import SiteStatistics
from common.sqlalchemy_models.user.org import Organization
from common.sqlalchemy_models.ctgov_clone import Facilities
from common.models.site_models import SiteStatusManager


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SiteSelectionSitesListForm(BaseModel):
    """Request model for retrieving sites for a site selection"""
    user_id         : int                   = Field(..., description="User ID")
    org_id          : int                   = Field(..., description="Organization ID")
    trial_id        : int                   = Field(..., description="Trial ID")
    module_id       : int                   = Field(..., description="Site Selection module ID")
    status          : Optional[List[str]]   = Field(None, description="List of site statuses to filter by")
    tags            : Optional[List[str]]   = Field(None, description="List of tags to filter by")
    notes           : Optional[str]         = Field(None, description="Search notes field")
    city            : Optional[str]         = Field(None, description="Filter by city")
    state           : Optional[str]         = Field(None, description="Filter by state")
    country         : Optional[str]         = Field(None, description="Filter by country")
    conditions      : Optional[List[str]]   = Field(None, description="Filter by medical conditions")
    sponsors        : Optional[List[str]]   = Field(None, description="Filter by sponsors")
    facility_name   : Optional[str]         = Field(None, description="Filter by facility name")
    recruit_status  : Optional[str]         = Field(None, description="Filter by recruitment status (e.g. RECRUITING, COMPLETED)")
    pagination      : PaginationRequest     = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "trial_id": 1,
                "module_id": 2,
                "status": ["shortlisted"],
                "tags": ["oncology"],
                "notes": "research center",
                "city": "New York",
                "state": "New York",
                "country": "United States",
                "conditions": ["Breast Cancer", "Lung Cancer"],
                "sponsors": ["Pfizer", "Johnson & Johnson"],
                "facility_name": "Memorial Hospital",
                "recruit_status": "RECRUITING",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "created_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class SiteLocationResponse(BaseModel):
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    country: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class SiteStatisticsResponse(BaseModel):
    recruiting_trials_count: int = 0
    total_trials_count: int = 0
    unique_sponsors_count: int = 0
    unique_conditions_count: int = 0
    conditions: List[str] = []
    sponsors: List[str] = []


class OrganizationResponse(BaseModel):
    org_id: int
    org_uq_id: str
    org_name: str
    org_type: Optional[str] = None
    profile_id: Optional[str] = None


class SiteResponse(BaseModel):
    id: int
    name: str
    kitsa_id: str
    profile_id: str
    location: SiteLocationResponse
    statistics: SiteStatisticsResponse
    organizations: List[OrganizationResponse] = []


class SiteSelectionSiteResponse(BaseModel):
    id: int
    site_id: int
    site: SiteResponse
    status: Optional[str] = None
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str


class SiteSelectionStatisticsResponse(BaseModel):
    total_sites: int = 0
    inprogress_sites: int = 0
    qualified_sites: int = 0
    disqualified_sites: int = 0
    shortlisted_sites: int = 0
    archived_sites: int = 0


async def handler(form: SiteSelectionSitesListForm, db_t: AsyncSession, db_m: AsyncSession):
    try:
        # ── Permission check ──────────────────────────────────────────────
        checker = PermissionChecker(db_t)
        has_access, _ = await checker.check_module_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            required_level=AccessLevel.VIEW,
        )
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied: insufficient permissions to view sites",
                data=None,
            )

        page  = form.pagination.page
        limit = form.pagination.limit

        # ── Phase A: Lightweight ID + stats/sort columns from db_t ───────
        # Only fetch the 4 columns needed for filtering, stats, and sorting.
        # Full rows are fetched later, scoped to the current page only.
        t_query = select(
            MySiteSelectionSites.id,
            MySiteSelectionSites.site_id,
            MySiteSelectionSites.status,
            MySiteSelectionSites.created_at,
            MySiteSelectionSites.updated_at,
        ).where(
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
        )

        if form.status:
            try:
                status_enums = [SiteStatus(s) for s in form.status]
                t_query = t_query.where(MySiteSelectionSites.status.in_(status_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status value: {str(e)}",
                    data=None,
                )

        if form.tags:
            t_query = t_query.where(or_(
                *[func.array_to_string(MySiteSelectionSites.tags, ',').ilike(f'%{tag}%') for tag in form.tags]
            ))

        if form.notes:
            t_query = t_query.where(MySiteSelectionSites.notes.ilike(f'%{form.notes}%'))

        t_result = await db_t.execute(t_query)
        t_rows = t_result.all()  # lightweight named tuples

        if not t_rows:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No sites found",
                data={
                    "sites": [],
                    "statistics": SiteSelectionStatisticsResponse().model_dump(),
                    "pagination": get_pagination_dict(total_count=0, page=page, limit=limit),
                }
            )

        # site_id → lightweight row
        t_meta: dict = {row.site_id: row for row in t_rows}
        all_site_ids: list = list(t_meta.keys())

        # ── Phase B: db_m — filter + full data + orgs (all module sites) ──
        # Runs when any db_m filter or db_m sort is requested.
        # Since we already touch KitsaSiteNameLocation/SiteStatistics for every
        # module site to filter/sort, we add KitsaSite + org outer-joins at no
        # extra round-trip cost — same rows, more columns.
        # Result is cached; Phase D's db_m query is then skipped entirely.
        sort_by = form.pagination.sort_by
        reverse = form.pagination.sort_dir.lower() == "desc"

        _M_SORT_ATTR = {
            "site_name": lambda loc, _stats: (loc.name or '').lower(),
            "city":      lambda loc, _stats: (loc.city or '').lower(),
            "state":     lambda loc, _stats: (loc.state or '').lower(),
            "country":   lambda loc, _stats: (loc.country or '').lower(),
        }
        has_m_sort   = sort_by in _M_SORT_ATTR
        has_m_filters = any([
            form.city, form.state, form.country,
            form.facility_name, form.conditions, form.sponsors,
            form.recruit_status,
        ])

        # Shared dicts populated by whichever db_m query runs
        site_data_by_id: dict = {}   # site_id → (KitsaSite, KitsaSiteNameLocation, SiteStatistics)
        orgs_by_site_id: dict = {}   # site_id → List[OrganizationResponse]

        def _collect_m_rows(rows):
            """Group multi-row results (one row per org association) into dicts."""
            for kitsa_site, location, stats, assoc, org in rows:
                sid = kitsa_site.id
                if sid not in site_data_by_id:
                    site_data_by_id[sid] = (kitsa_site, location, stats)
                    orgs_by_site_id[sid] = []
                if assoc is not None and org is not None:
                    org_type_value = getattr(org.org_type, "value", None) or str(org.org_type) if org.org_type else None
                    orgs_by_site_id[sid].append(OrganizationResponse(
                        org_id=org.id,
                        org_uq_id=org.org_uq_id,
                        org_name=org.name,
                        org_type=org_type_value,
                        profile_id=getattr(org, "profile_id", None),
                    ))

        def _build_m_query(site_ids):
            q = (
                select(KitsaSite, KitsaSiteNameLocation, SiteStatistics,
                       OrganizationSiteAssociation, Organization)
                .join(KitsaSiteNameLocation, KitsaSite.id == KitsaSiteNameLocation.site_id)
                .outerjoin(SiteStatistics, KitsaSite.id == SiteStatistics.site_id)
                .outerjoin(OrganizationSiteAssociation, KitsaSite.id == OrganizationSiteAssociation.site_id)
                .outerjoin(Organization, OrganizationSiteAssociation.org_id == Organization.id)
                .where(KitsaSite.id.in_(site_ids))
            )
            return q

        if has_m_filters or has_m_sort:
            m_query = _build_m_query(all_site_ids)
            m_filters = []
            if form.city:
                m_filters.append(KitsaSiteNameLocation.city.ilike(f'%{form.city}%'))
            if form.state:
                m_filters.append(KitsaSiteNameLocation.state.ilike(f'%{form.state}%'))
            if form.country:
                m_filters.append(KitsaSiteNameLocation.country.ilike(f'%{form.country}%'))
            if form.facility_name:
                m_filters.append(KitsaSiteNameLocation.name.ilike(f'%{form.facility_name}%'))
            if form.conditions:
                m_filters.append(or_(
                    *[func.array_to_string(SiteStatistics.all_conditions, ',').ilike(f'%{c}%') for c in form.conditions]
                ))
            if form.sponsors:
                m_filters.append(or_(
                    *[func.array_to_string(SiteStatistics.all_sponsors, ',').ilike(f'%{s}%') for s in form.sponsors]
                ))
            if m_filters:
                m_query = m_query.where(and_(*m_filters))

            if form.recruit_status:
                recruit_status_upper = form.recruit_status.upper()
                if SiteStatusManager.is_valid_status(recruit_status_upper):
                    recruit_status_subq = (
                        select(KitsaCtGovSiteMapping.site_id)
                        .join(Facilities, KitsaCtGovSiteMapping.ctgov_facility_id == Facilities.id)
                        .where(func.upper(Facilities.status) == recruit_status_upper)
                        .distinct()
                    )
                    m_query = m_query.where(KitsaSite.id.in_(recruit_status_subq))

            _collect_m_rows((await db_m.execute(m_query)).all())
            filtered_site_ids = [sid for sid in all_site_ids if sid in site_data_by_id]
        else:
            filtered_site_ids = all_site_ids

        # ── Phase C: Statistics (pure Python) ────────────────────────────
        status_counts: dict = {}
        for sid in filtered_site_ids:
            st = t_meta[sid].status
            status_counts[st] = status_counts.get(st, 0) + 1

        selection_statistics = SiteSelectionStatisticsResponse(
            total_sites=len(filtered_site_ids),
            inprogress_sites=status_counts.get(SiteStatus.IN_PROGRESS, 0),
            qualified_sites=status_counts.get(SiteStatus.QUALIFIED, 0),
            disqualified_sites=status_counts.get(SiteStatus.DISQUALIFIED, 0),
            shortlisted_sites=status_counts.get(SiteStatus.SHORTLISTED, 0),
            archived_sites=status_counts.get(SiteStatus.ARCHIVED, 0),
        )

        # ── Phase D: Sort + Paginate (pure Python) ────────────────────────
        if has_m_sort:
            sort_fn = _M_SORT_ATTR[sort_by]
            filtered_site_ids.sort(
                key=lambda sid: sort_fn(*site_data_by_id[sid][:2]),
                reverse=reverse,
            )
        elif sort_by == "status":
            filtered_site_ids.sort(key=lambda sid: str(t_meta[sid].status or ''), reverse=reverse)
        elif sort_by == "updated_at":
            filtered_site_ids.sort(key=lambda sid: t_meta[sid].updated_at or '', reverse=reverse)
        elif sort_by == "created_at":
            filtered_site_ids.sort(key=lambda sid: t_meta[sid].created_at or '', reverse=reverse)
        else:  # default: MySiteSelectionSites.id — cheapest, integer sort
            filtered_site_ids.sort(key=lambda sid: t_meta[sid].id, reverse=reverse)

        page_site_ids = filtered_site_ids[page * limit: (page + 1) * limit]

        if not page_site_ids:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No sites found for this page",
                data={
                    "sites": [],
                    "statistics": selection_statistics.model_dump(),
                    "pagination": get_pagination_dict(total_count=selection_statistics.total_sites, page=page, limit=limit),
                }
            )

        # ── Phase E: Full data for the page ──────────────────────────────

        # E1 (db_t): Full MySiteSelectionSites rows for the page
        page_ss_result = await db_t.execute(
            select(MySiteSelectionSites).where(
                MySiteSelectionSites.site_id.in_(page_site_ids),
                MySiteSelectionSites.trial_id == form.trial_id,
                MySiteSelectionSites.module_id == form.module_id,
            )
        )
        ss_by_site_id = {ss.site_id: ss for ss in page_ss_result.scalars().all()}

        # E2 (db_m): Full site details + orgs — only when Phase B didn't already cache them
        if not site_data_by_id:
            _collect_m_rows((await db_m.execute(_build_m_query(page_site_ids))).all())

        # ── Phase F: Build response (preserve sorted order) ──────────────
        site_responses = []
        for site_id in page_site_ids:
            ss = ss_by_site_id.get(site_id)
            site_row = site_data_by_id.get(site_id)
            if not ss or not site_row:
                continue
            kitsa_site, site_location, site_statistics = site_row

            location_response = SiteLocationResponse(
                name=site_location.name,
                address=site_location.address,
                city=site_location.city,
                state=site_location.state,
                zip=site_location.zip,
                country=site_location.country,
                latitude=float(site_location.latitude) if site_location.latitude else None,
                longitude=float(site_location.longitude) if site_location.longitude else None,
            )

            statistics_response = SiteStatisticsResponse()
            if site_statistics:
                statistics_response = SiteStatisticsResponse(
                    recruiting_trials_count=site_statistics.recruiting_trials_count or 0,
                    total_trials_count=site_statistics.total_trials_count or 0,
                    unique_sponsors_count=site_statistics.unique_sponsors_count or 0,
                    unique_conditions_count=site_statistics.unique_conditions_count or 0,
                    conditions=site_statistics.all_conditions or [],
                    sponsors=site_statistics.all_sponsors or [],
                )

            site_response = SiteResponse(
                id=kitsa_site.id,
                name=site_location.name,
                kitsa_id=kitsa_site.kitsa_id,
                profile_id=kitsa_site.profile_id,
                location=location_response,
                statistics=statistics_response,
                organizations=orgs_by_site_id.get(site_id, []),
            )

            site_responses.append(SiteSelectionSiteResponse(
                id=ss.id,
                site_id=ss.site_id,
                site=site_response,
                status=ss.status.value if ss.status else None,
                tags=ss.tags or [],
                notes=ss.notes,
                created_at=ss.created_at.isoformat(),
                updated_at=ss.updated_at.isoformat(),
            ).model_dump())

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Sites retrieved successfully",
            data={
                "sites": site_responses,
                "statistics": selection_statistics.model_dump(),
                "pagination": get_pagination_dict(
                    total_count=selection_statistics.total_sites,
                    page=page,
                    limit=limit,
                ),
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving site selection sites: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection sites: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    import asyncio
    from common.utils.utils_test import run_handler_test

    os.environ["STAGE"] = "dev"

    # ── Test: recruit_status filter ───────────────────────────────────────
    request = SiteSelectionSitesListForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        recruit_status="RECRUITING",
        pagination={
            "page": 0,
            "limit": 10,
            "sort_by": "id",
            "sort_dir": "asc"
        }
    )

    async def main():
        result = await run_handler_test(handler, request, dual_db=True)
        print("recruit_status filter result:", result)

    asyncio.run(main())