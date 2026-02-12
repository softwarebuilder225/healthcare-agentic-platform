"""
Team Management Routes

Provides APIs for managing teams and team permissions:
- Create/list/update/delete teams
- Add/remove team members
- Grant/revoke team permissions at all hierarchy levels
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
from typing import List, Optional
from datetime import datetime

from common.db.dependencies import get_db
from common.auth.dependencies import get_current_user
from common.sqlalchemy_models.users.users import User
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.sqlalchemy_models.my_trials._main.my_trial_teams import (
    MyTrialTeam,
    MyTrialTeamMember,
    MyTrialTeamAccess,
    MyTrialTeamModuleAccess,
    MyTrialTeamDeliverableAccess,
    MyTrialTeamSectionAccess,
)
from common.permissions import require_trial_access, PermissionChecker
from common.models.my_trials.permissions import (
    TeamCreate,
    TeamUpdate,
    TeamResponse,
    TeamListResponse,
    TeamMemberAdd,
    TeamMemberResponse,
    TeamPermissionGrant,
    TeamPermissionResponse,
)

router = APIRouter(prefix="/api/my_trials/{trial_id}/teams", tags=["teams"])


# -------------------------------------------------------------------------
# Team CRUD Operations
# -------------------------------------------------------------------------

@router.post("/create", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    trial_id: int,
    team_data: TeamCreate,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new team in the trial
    
    Requires: ADMIN access on trial
    """
    # Check if team name already exists
    existing = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.name == team_data.name,
            MyTrialTeam.is_active == True
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Team '{team_data.name}' already exists in this trial"
        )
    
    # Create team
    team = MyTrialTeam(
        trial_id=trial_id,
        name=team_data.name,
        description=team_data.description,
        created_by_user_id=user.id,
        is_active=True
    )
    
    db.add(team)
    await db.commit()
    await db.refresh(team)
    
    return TeamResponse(
        id=team.id,
        trial_id=team.trial_id,
        name=team.name,
        description=team.description,
        member_count=0,
        created_by_user_id=team.created_by_user_id,
        created_at=team.created_at,
        updated_at=team.updated_at
    )


@router.get("/list", response_model=TeamListResponse)
async def list_teams(
    trial_id: int,
    include_members: bool = Query(False, description="Include member details"),
    user: User = Depends(require_trial_access(AccessLevel.VIEW)),
    db: AsyncSession = Depends(get_db)
):
    """
    List all teams in the trial
    
    Requires: VIEW access on trial
    """
    result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.is_active == True
        ).order_by(MyTrialTeam.name)
    )
    teams = result.scalars().all()
    
    team_responses = []
    for team in teams:
        # Count members
        member_count_result = await db.execute(
            select(MyTrialTeamMember).where(
                MyTrialTeamMember.team_id == team.id,
                MyTrialTeamMember.is_active == True
            )
        )
        members = member_count_result.scalars().all()
        member_count = len(members)
        
        # Check if current user is member
        user_is_member = any(m.user_id == user.id for m in members)
        
        team_resp = TeamResponse(
            id=team.id,
            trial_id=team.trial_id,
            name=team.name,
            description=team.description,
            member_count=member_count,
            user_is_member=user_is_member,
            created_by_user_id=team.created_by_user_id,
            created_at=team.created_at,
            updated_at=team.updated_at
        )
        
        if include_members:
            team_resp.members = [
                TeamMemberResponse(
                    user_id=m.user_id,
                    org_id=m.org_id,
                    added_at=m.added_at
                )
                for m in members
            ]
        
        team_responses.append(team_resp)
    
    return TeamListResponse(teams=team_responses, total=len(team_responses))


@router.get("/{team_id}", response_model=TeamResponse)
async def get_team(
    trial_id: int,
    team_id: int,
    user: User = Depends(require_trial_access(AccessLevel.VIEW)),
    db: AsyncSession = Depends(get_db)
):
    """
    Get team details with members
    
    Requires: VIEW access on trial
    """
    result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.id == team_id,
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.is_active == True
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
    
    # Get members
    member_result = await db.execute(
        select(MyTrialTeamMember).where(
            MyTrialTeamMember.team_id == team_id,
            MyTrialTeamMember.is_active == True
        )
    )
    members = member_result.scalars().all()
    
    return TeamResponse(
        id=team.id,
        trial_id=team.trial_id,
        name=team.name,
        description=team.description,
        member_count=len(members),
        user_is_member=any(m.user_id == user.id for m in members),
        members=[
            TeamMemberResponse(
                user_id=m.user_id,
                org_id=m.org_id,
                added_at=m.added_at
            )
            for m in members
        ],
        created_by_user_id=team.created_by_user_id,
        created_at=team.created_at,
        updated_at=team.updated_at
    )


@router.patch("/{team_id}", response_model=TeamResponse)
async def update_team(
    trial_id: int,
    team_id: int,
    updates: TeamUpdate,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db)
):
    """
    Update team details (name, description)
    
    Requires: ADMIN access on trial
    """
    result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.id == team_id,
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.is_active == True
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
    
    # Update fields
    if updates.name is not None:
        team.name = updates.name
    if updates.description is not None:
        team.description = updates.description
    
    team.updated_at = datetime.utcnow()
    
    await db.commit()
    await db.refresh(team)
    
    # Get member count
    member_result = await db.execute(
        select(MyTrialTeamMember).where(
            MyTrialTeamMember.team_id == team_id,
            MyTrialTeamMember.is_active == True
        )
    )
    member_count = len(member_result.scalars().all())
    
    return TeamResponse(
        id=team.id,
        trial_id=team.trial_id,
        name=team.name,
        description=team.description,
        member_count=member_count,
        created_by_user_id=team.created_by_user_id,
        created_at=team.created_at,
        updated_at=team.updated_at
    )


@router.delete("/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    trial_id: int,
    team_id: int,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db),
    checker: PermissionChecker = Depends(PermissionChecker)
):
    """
    Delete a team (soft delete)
    
    Requires: ADMIN access on trial
    """
    result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.id == team_id,
            MyTrialTeam.trial_id == trial_id
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
    
    # Soft delete
    team.is_active = False
    await db.commit()
    
    # Invalidate cache for all team members
    await checker.invalidate_team_cache(team_id, trial_id)
    
    return None


# -------------------------------------------------------------------------
# Team Member Management
# -------------------------------------------------------------------------

@router.post("/{team_id}/members/add", response_model=TeamMemberResponse)
async def add_team_member(
    trial_id: int,
    team_id: int,
    member_data: TeamMemberAdd,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db),
    checker: PermissionChecker = Depends(PermissionChecker)
):
    """
    Add a user to the team
    
    Requires: ADMIN access on trial
    """
    # Verify team exists
    team_result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.id == team_id,
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.is_active == True
        )
    )
    if not team_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
    
    # Check if already a member
    existing = await db.execute(
        select(MyTrialTeamMember).where(
            MyTrialTeamMember.team_id == team_id,
            MyTrialTeamMember.user_id == member_data.user_id,
            MyTrialTeamMember.org_id == member_data.org_id,
            MyTrialTeamMember.is_active == True
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is already a member of this team"
        )
    
    # Add member
    member = MyTrialTeamMember(
        team_id=team_id,
        user_id=member_data.user_id,
        org_id=member_data.org_id,
        added_by_user_id=user.id,
        is_active=True
    )
    
    db.add(member)
    await db.commit()
    await db.refresh(member)
    
    # Invalidate user's permission cache
    await checker.invalidate_user_cache(member_data.user_id, member_data.org_id, trial_id)
    
    return TeamMemberResponse(
        user_id=member.user_id,
        org_id=member.org_id,
        added_at=member.added_at
    )


@router.delete("/{team_id}/members/{user_id}/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_team_member(
    trial_id: int,
    team_id: int,
    user_id: int,
    org_id: int,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db),
    checker: PermissionChecker = Depends(PermissionChecker)
):
    """
    Remove a user from the team
    
    Requires: ADMIN access on trial
    """
    result = await db.execute(
        select(MyTrialTeamMember).where(
            MyTrialTeamMember.team_id == team_id,
            MyTrialTeamMember.user_id == user_id,
            MyTrialTeamMember.org_id == org_id
        )
    )
    member = result.scalar_one_or_none()
    
    if not member:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team member not found"
        )
    
    # Soft delete
    member.is_active = False
    await db.commit()
    
    # Invalidate user's permission cache
    await checker.invalidate_user_cache(user_id, org_id, trial_id)
    
    return None


# -------------------------------------------------------------------------
# Team Permissions
# -------------------------------------------------------------------------

@router.post("/{team_id}/permissions/grant", response_model=TeamPermissionResponse)
async def grant_team_permission(
    trial_id: int,
    team_id: int,
    permission: TeamPermissionGrant,
    user: User = Depends(require_trial_access(AccessLevel.ADMIN)),
    db: AsyncSession = Depends(get_db),
    checker: PermissionChecker = Depends(PermissionChecker)
):
    """
    Grant permissions to a team at any hierarchy level
    
    Requires: ADMIN access on trial
    
    Permission can be granted at:
    - Trial level (resource_type='trial')
    - Module level (resource_type='module', resource_id=module_id)
    - Deliverable level (resource_type='deliverable', resource_id=deliverable_id)
    - Section level (resource_type='section', resource_id=section_id)
    """
    # Verify team exists
    team_result = await db.execute(
        select(MyTrialTeam).where(
            MyTrialTeam.id == team_id,
            MyTrialTeam.trial_id == trial_id,
            MyTrialTeam.is_active == True
        )
    )
    if not team_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
    
    # Grant permission based on resource type
    if permission.resource_type == "trial":
        perm_obj = MyTrialTeamAccess(
            trial_id=trial_id,
            team_id=team_id,
            access_level=permission.access_level.value,
            granted_by_user_id=user.id,
            notes=permission.notes
        )
    elif permission.resource_type == "module":
        perm_obj = MyTrialTeamModuleAccess(
            trial_id=trial_id,
            module_id=permission.resource_id,
            team_id=team_id,
            access_level=permission.access_level.value,
            granted_by_user_id=user.id,
            notes=permission.notes
        )
    elif permission.resource_type == "deliverable":
        perm_obj = MyTrialTeamDeliverableAccess(
            trial_id=trial_id,
            module_id=permission.module_id,
            deliverable_id=permission.resource_id,
            team_id=team_id,
            access_level=permission.access_level.value,
            granted_by_user_id=user.id,
            notes=permission.notes
        )
    elif permission.resource_type == "section":
        perm_obj = MyTrialTeamSectionAccess(
            trial_id=trial_id,
            module_id=permission.module_id,
            deliverable_id=permission.deliverable_id,
            section_id=permission.resource_id,
            team_id=team_id,
            access_level=permission.access_level.value,
            granted_by_user_id=user.id,
            notes=permission.notes
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid resource_type: {permission.resource_type}"
        )
    
    db.add(perm_obj)
    await db.commit()
    
    # Invalidate cache for all team members
    await checker.invalidate_team_cache(team_id, trial_id)
    
    return TeamPermissionResponse(
        team_id=team_id,
        resource_type=permission.resource_type,
        resource_id=permission.resource_id,
        access_level=permission.access_level,
        granted_at=datetime.utcnow()
    )
