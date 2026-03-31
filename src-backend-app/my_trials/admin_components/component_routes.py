from typing import Optional

from fastapi import APIRouter, Query

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Import Dashboard handlers
from my_trials.admin_components.dashboard.handler_my_trials_components_dashboard import handler as trial_components_handler, TrialComponentsForm

# Import Module handlers
from my_trials.admin_components.modules.handler_module_create import handler as create_module_handler, CreateModuleForm
from my_trials.admin_components.modules.handler_module_list import handler as list_modules_handler, ListModulesForm
from my_trials.admin_components.modules.handler_module_detail import handler as get_module_detail_handler, ModuleDetailForm
from my_trials.admin_components.modules.handler_module_update import handler as update_module_handler, UpdateModuleForm
from my_trials.admin_components.modules.handler_module_delete import handler as delete_module_handler, DeleteModuleForm
from my_trials.admin_components.modules.handler_module_available import handler as available_modules_handler, AvailableModulesForm

# Import Deliverable handlers
from my_trials.admin_components.deliverables.handler_deliverable_create import handler as create_deliverable_handler, CreateDeliverableForm
from my_trials.admin_components.deliverables.handler_deliverable_list import handler as list_deliverables_handler, ListDeliverablesForm
from my_trials.admin_components.deliverables.handler_deliverable_detail import handler as get_deliverable_detail_handler, DeliverableDetailForm
from my_trials.admin_components.deliverables.handler_deliverable_update import handler as update_deliverable_handler, UpdateDeliverableForm
from my_trials.admin_components.deliverables.handler_deliverable_delete import handler as delete_deliverable_handler, DeleteDeliverableForm
from my_trials.admin_components.deliverables.handler_deliverable_available import handler as available_deliverables_handler, AvailableDeliverablesForm
from my_trials.admin_components.deliverables.handler_deliverable_reorder import handler as reorder_deliverables_handler, ReorderDeliverablesForm

# Import Section handlers
from my_trials.admin_components.sections.handler_section_create import handler as create_section_handler, CreateSectionForm
from my_trials.admin_components.sections.handler_section_list import handler as list_sections_handler, ListSectionsForm
from my_trials.admin_components.sections.handler_section_detail import handler as get_section_detail_handler, SectionDetailForm
from my_trials.admin_components.sections.handler_section_reorder import handler as reorder_sections_handler, ReorderSectionsForm
from my_trials.admin_components.sections.handler_section_update import handler as update_section_handler, UpdateSectionForm
from my_trials.admin_components.sections.handler_section_delete import handler as delete_section_handler, DeleteSectionForm
from my_trials.admin_components.sections.handler_section_available import handler as available_sections_handler, AvailableSectionsForm

# Import Deliverable Context handlers
from my_trials.admin_components.deliverables.context.handler_deliverable_context_create import handler as create_deliverable_context_handler, CreateDeliverableContextForm
from my_trials.admin_components.deliverables.context.handler_deliverable_context_list import handler as list_deliverable_context_handler, TrialContextListForm
from my_trials.admin_components.deliverables.context.handler_deliverable_context_update import handler as update_deliverable_context_handler, UpdateDeliverableContextForm
from my_trials.admin_components.deliverables.context.handler_deliverable_context_delete import handler as delete_deliverable_context_handler, DeleteDeliverableContextForm

# Import Section Context handlers
from my_trials.admin_components.sections.context.handler_section_context_create import handler as create_section_context_handler, CreateSectionContextForm
from my_trials.admin_components.sections.context.handler_section_context_list import handler as list_section_context_handler, ListSectionContextForm
from my_trials.admin_components.sections.context.handler_section_context_update import handler as update_section_context_handler, UpdateSectionContextForm
from my_trials.admin_components.sections.context.handler_section_context_delete import handler as delete_section_context_handler, DeleteSectionContextForm

# Import Workflow Stage handlers
from my_trials.admin_components.stages.handler_workflow_stage_create import handler as create_workflow_stage_handler, CreateWorkflowStageForm
from my_trials.admin_components.stages.handler_workflow_stage_detail import handler as get_workflow_stage_detail_handler, WorkflowStageDetailForm
from my_trials.admin_components.stages.handler_workflow_stage_update import handler as update_workflow_stage_handler, UpdateWorkflowStageForm
from my_trials.admin_components.stages.handler_workflow_stage_delete import handler as delete_workflow_stage_handler, DeleteWorkflowStageForm
from my_trials.admin_components.stages.handler_workflow_stage_available import handler as available_workflow_stages_handler, AvailableWorkflowsForm


component_router = APIRouter()


# ================================================
# DASHBOARD ROUTES
# ================================================

@component_router.get("/dashboard")
async def get_trial_components(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to get components for")
):
    """
    Get complete hierarchical structure of trial components
    Returns modules with nested deliverables, sections, and stages
    
    - **trial_id**: Trial ID to get components for
    """
    form = TrialComponentsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id
    )
    return await trial_components_handler(form, db_t)


# ================================================
# MODULE ROUTES
# ================================================

@component_router.post("/modules/create")
async def create_module(
    module_data: CreateModuleForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Create a new module for a trial
    
    - **trial_id**: ID of the trial to add the module to
    - **name**: Name of the module
    - **description**: Optional description
    - **sequence_order**: Optional display order
    """
    module_data.user_id = user_context['user_id']
    module_data.org_id = user_context['active_org_id']
    return await create_module_handler(module_data, db_t)


@component_router.get("/modules/list")
async def list_modules(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to list modules for")
):
    """
    List all modules for a trial
    
    - **trial_id**: Trial ID to filter modules
    """
    form = ListModulesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id
    )
    return await list_modules_handler(form, db_t)


@component_router.get("/modules/available")
async def list_available_modules(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: Optional[int] = Query(None, description="Optional trial ID to check which modules are already added")
):
    """
    List all available modules from reference catalog with indication of which are added
    
    - **trial_id**: Optional trial ID to check which modules are already added
    """
    form = AvailableModulesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id
    )
    return await available_modules_handler(form, db_t)


@component_router.get("/modules/{module_id}")
async def get_module_detail(
    module_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get detailed information for a specific module
    
    - **module_id**: Module ID to retrieve details for
    """
    form = ModuleDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        module_id=module_id
    )
    return await get_module_detail_handler(form, db_t)


@component_router.put("/modules/{module_id}")
async def update_module(
    module_id: int,
    module_data: UpdateModuleForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update a module
    
    - **module_id**: Module ID to update
    - **module_data**: Updated module data
    """
    module_data.module_id = module_id
    module_data.user_id = user_context['user_id']
    module_data.org_id = user_context['active_org_id']
    return await update_module_handler(module_data, db_t)


@component_router.delete("/modules/{module_id}")
async def delete_module(
    module_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a module
    
    - **module_id**: Module ID to delete
    """
    form = DeleteModuleForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        module_id=module_id
    )
    return await delete_module_handler(form, db_t)


# ================================================
# DELIVERABLE ROUTES
# ================================================

@component_router.post("/deliverables/create")
async def create_deliverable(
    deliverable_data: CreateDeliverableForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Create a new deliverable for a trial/module
    
    - **trial_id**: ID of the trial
    - **module_id**: Optional ID of the module
    - **name**: Name of the deliverable
    - **description**: Optional description
    - **sequence_order**: Optional display order
    """
    deliverable_data.user_id = user_context['user_id']
    deliverable_data.org_id = user_context['active_org_id']
    return await create_deliverable_handler(deliverable_data, db_t)


@component_router.get("/deliverables/list")
async def list_deliverables(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to list deliverables for"),
    module_id: Optional[int] = Query(None, description="Optional module ID to filter deliverables")
):
    """
    List all deliverables for a trial (optionally filtered by module)
    
    - **trial_id**: Trial ID to filter deliverables
    - **module_id**: Optional module ID to filter deliverables
    """
    form = ListDeliverablesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id
    )
    return await list_deliverables_handler(form, db_t)


@component_router.get("/deliverables/available")
async def list_available_deliverables(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    module_uq_id: Optional[str] = Query(None, description="Optional module type filter"),
    module_id: Optional[int] = Query(None, description="Optional module ID to check which deliverables are already added")
):
    """
    List all available deliverables from reference catalog with indication of which are added
    
    - **module_uq_id**: Optional module type filter
    - **module_id**: Optional module ID to check which deliverables are already added
    """
    form = AvailableDeliverablesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        module_uq_id=module_uq_id,
        module_id=module_id
    )
    return await available_deliverables_handler(form, db_t)


@component_router.put("/deliverables/{trial_id}/reorder")
async def reorder_deliverables(
    trial_id: int,
    reorder_data: ReorderDeliverablesForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Reorder deliverables for a trial
    
    - **trial_id**: Trial ID to reorder deliverables for
    - **deliverable_ids**: List of deliverable IDs in desired order
    """
    reorder_data.trial_id = trial_id
    reorder_data.user_id = user_context['user_id']
    reorder_data.org_id = user_context['active_org_id']
    return await reorder_deliverables_handler(reorder_data, db_t)


@component_router.get("/deliverables/{deliverable_id}")
async def get_deliverable_detail(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get detailed information for a specific deliverable
    
    - **deliverable_id**: Deliverable ID to retrieve details for
    """
    form = DeliverableDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id
    )
    return await get_deliverable_detail_handler(form, db_t)


@component_router.put("/deliverables/{deliverable_id}")
async def update_deliverable(
    deliverable_id: int,
    deliverable_data: UpdateDeliverableForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update a deliverable
    
    - **deliverable_id**: Deliverable ID to update
    - **deliverable_data**: Updated deliverable data
    """
    deliverable_data.deliverable_id = deliverable_id
    deliverable_data.user_id = user_context['user_id']
    deliverable_data.org_id = user_context['active_org_id']
    return await update_deliverable_handler(deliverable_data, db_t)


@component_router.delete("/deliverables/{deliverable_id}")
async def delete_deliverable(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a deliverable
    
    - **deliverable_id**: Deliverable ID to delete
    """
    form = DeleteDeliverableForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id
    )
    return await delete_deliverable_handler(form, db_t)


# ================================================
# SECTION ROUTES
# ================================================

@component_router.post("/sections/create")
async def create_section(
    section_data: CreateSectionForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Create a new section for a deliverable
    
    - **trial_id**: ID of the trial
    - **deliverable_id**: ID of the deliverable
    - **name**: Name of the section
    - **description**: Optional description
    - **sequence_order**: Optional display order
    """
    section_data.user_id = user_context['user_id']
    section_data.org_id = user_context['active_org_id']
    return await create_section_handler(section_data, db_t)


@component_router.get("/sections/list")
async def list_sections(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to list sections for"),
    deliverable_id: int = Query(..., description="Deliverable ID to filter sections")
):
    """
    List all sections for a deliverable
    
    - **trial_id**: Trial ID
    - **deliverable_id**: Deliverable ID to filter sections
    """
    form = ListSectionsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        deliverable_id=deliverable_id
    )
    return await list_sections_handler(form, db_t)


@component_router.get("/sections/available")
async def list_available_sections(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    deliverable_uq_id: str = Query(..., description="Deliverable type to list available sections for"),
    deliverable_id: Optional[int] = Query(None, description="Optional deliverable ID to check which sections are already added")
):
    """
    List all available sections from reference catalog for a deliverable type
    
    - **deliverable_uq_id**: Deliverable type to list available sections for
    - **deliverable_id**: Optional deliverable ID to check which sections are already added
    """
    form = AvailableSectionsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_uq_id=deliverable_uq_id,
        deliverable_id=deliverable_id
    )
    return await available_sections_handler(form, db_t)


@component_router.put("/sections/{deliverable_id}/reorder")
async def reorder_sections(
    deliverable_id: int,
    reorder_data: ReorderSectionsForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID")
):
    """
    Reorder sections for a deliverable
    
    - **deliverable_id**: Deliverable ID to reorder sections for
    - **section_ids**: List of section IDs in desired order
    """
    reorder_data.deliverable_id = deliverable_id
    reorder_data.trial_id = trial_id
    reorder_data.user_id = user_context['user_id']
    reorder_data.org_id = user_context['active_org_id']
    return await reorder_sections_handler(reorder_data, db_t)


@component_router.get("/sections/{section_id}")
async def get_section_detail(
    section_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get detailed information for a specific section
    
    - **section_id**: Section ID to retrieve details for
    """
    form = SectionDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id
    )
    return await get_section_detail_handler(form, db_t)


@component_router.put("/sections/{section_id}")
async def update_section(
    section_id: int,
    section_data: UpdateSectionForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update a section
    
    - **section_id**: Section ID to update
    - **section_data**: Updated section data
    """
    section_data.section_id = section_id
    section_data.user_id = user_context['user_id']
    section_data.org_id = user_context['active_org_id']
    return await update_section_handler(section_data, db_t)


@component_router.delete("/sections/{section_id}")
async def delete_section(
    section_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a section
    
    - **section_id**: Section ID to delete
    """
    form = DeleteSectionForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id
    )
    return await delete_section_handler(form, db_t)


# ================================================
# DELIVERABLE CONTEXT ROUTES
# ================================================

@component_router.post("/deliverables/context/create")
async def create_deliverable_context(
    context_data: CreateDeliverableContextForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Create a new context item for a deliverable

    - **trial_id**: Trial ID
    - **module_id**: Module ID
    - **deliverable_id**: Deliverable ID to add context to
    - **info_type**: Type of context (e.g. 'background', 'rationale', 'documentation')
    - **info_content**: Context content
    - **info_metadata**: Additional metadata as JSON
    """
    context_data.user_id = user_context['user_id']
    context_data.org_id = user_context['active_org_id']
    return await create_deliverable_context_handler(context_data, db_t)


@component_router.get("/deliverables/{deliverable_id}/context")
async def list_deliverable_context(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Module ID")
):
    """
    List all context items for a deliverable

    - **deliverable_id**: Deliverable ID to retrieve context for
    - **trial_id**: Trial ID
    - **module_id**: Module ID
    """
    form = TrialContextListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id
    )
    return await list_deliverable_context_handler(form, db_t)


@component_router.put("/deliverables/context/{context_id}")
async def update_deliverable_context(
    context_id: int,
    context_data: UpdateDeliverableContextForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update a single deliverable context item

    - **context_id**: Context item ID to update
    - **info_type**: Type of context
    - **info_content**: Context content
    - **info_metadata**: Additional metadata as JSON
    - **notes**: Additional notes
    - **tags**: Tags for categorization
    """
    context_data.context_id = context_id
    context_data.user_id = user_context['user_id']
    context_data.org_id = user_context['active_org_id']
    return await update_deliverable_context_handler(context_data, db_t)


@component_router.delete("/deliverables/context/{context_id}")
async def delete_deliverable_context(
    context_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a single deliverable context item

    - **context_id**: Context item ID to delete
    """
    form = DeleteDeliverableContextForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        context_id=context_id
    )
    return await delete_deliverable_context_handler(form, db_t)


# ================================================
# SECTION CONTEXT ROUTES
# ================================================

@component_router.post("/sections/context/create")
async def create_section_context(
    context_data: CreateSectionContextForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Create a new context item for a section

    - **trial_id**: Trial ID
    - **module_id**: Module ID
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID to add context to
    - **info_type**: Type of context (e.g. 'background', 'rationale', 'documentation')
    - **info_content**: Context content
    - **info_metadata**: Additional metadata as JSON
    """
    context_data.user_id = user_context['user_id']
    context_data.org_id = user_context['active_org_id']
    return await create_section_context_handler(context_data, db_t)


@component_router.get("/sections/{section_id}/context")
async def list_section_context(
    section_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    List all context items for a section

    - **section_id**: Section ID to retrieve context for
    """
    form = ListSectionContextForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id
    )
    return await list_section_context_handler(form, db_t)


@component_router.put("/sections/context/{context_id}")
async def update_section_context(
    context_id: int,
    context_data: UpdateSectionContextForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update a section context item

    - **context_id**: Context item ID to update
    - **context_data**: Updated context data
    """
    context_data.context_id = context_id
    context_data.user_id = user_context['user_id']
    context_data.org_id = user_context['active_org_id']
    return await update_section_context_handler(context_data, db_t)


@component_router.delete("/sections/context/{context_id}")
async def delete_section_context(
    context_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a section context item

    - **context_id**: Context item ID to delete
    """
    form = DeleteSectionContextForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        context_id=context_id
    )
    return await delete_section_context_handler(form, db_t)


# ================================================
# WORKFLOW STAGE ROUTES
# ================================================

@component_router.post("/workflow-stages/create")
async def create_workflow_stage(
    stage_data: CreateWorkflowStageForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Add all stages for a workflow to a section.
    Selecting a workflow_id creates all its ref_stages at once.

    - **section_id**: Section to assign the workflow to
    - **trial_id / module_id / deliverable_id**: Hierarchy IDs
    - **workflow_id**: Workflow to add — creates all stages for that workflow
    """
    stage_data.user_id = user_context['user_id']
    stage_data.org_id = user_context['active_org_id']
    return await create_workflow_stage_handler(stage_data, db_t)



@component_router.get("/workflow-stages/available")
async def list_available_workflow_stages(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    section_id: Optional[int] = Query(None, description="Optional section ID to check which workflows are already assigned")
):
    """
    List all available workflows from ref_stages with is_added flag.

    - **section_id**: Optional section ID to check which workflows are already assigned
    """
    form = AvailableWorkflowsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id
    )
    return await available_workflow_stages_handler(form, db_t)


@component_router.get("/workflow-stages/detail")
async def get_workflow_stage_detail(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    section_id: int = Query(..., description="Section ID"),
    workflow_id: int = Query(..., description="Workflow ID to retrieve stages for")
):
    """
    Get all stages for a specific workflow assigned to a section.

    - **section_id**: Section ID
    - **workflow_id**: Workflow ID to retrieve
    """
    form = WorkflowStageDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id,
        workflow_id=workflow_id
    )
    return await get_workflow_stage_detail_handler(form, db_t)


@component_router.put("/workflow-stages/{stage_id}")
async def update_workflow_stage(
    stage_id: int,
    stage_data: UpdateWorkflowStageForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update an individual workflow stage.

    - **stage_id**: Stage ID to update
    """
    stage_data.stage_id = stage_id
    stage_data.user_id = user_context['user_id']
    stage_data.org_id = user_context['active_org_id']
    return await update_workflow_stage_handler(stage_data, db_t)


@component_router.delete("/workflow-stages/delete")
async def delete_workflow_stage(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    section_id: int = Query(..., description="Section ID"),
    workflow_id: int = Query(..., description="Workflow ID — all stages for this workflow will be deleted")
):
    """
    Delete all stages for a workflow from a section.

    - **section_id**: Section ID
    - **workflow_id**: Workflow ID — deletes the entire workflow group
    """
    form = DeleteWorkflowStageForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        section_id=section_id,
        workflow_id=workflow_id
    )
    return await delete_workflow_stage_handler(form, db_t)
