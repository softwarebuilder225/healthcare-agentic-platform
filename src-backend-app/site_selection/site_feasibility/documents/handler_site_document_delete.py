import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import SiteSelectionDocument
from common.utils.utils_documents import delete_s3_objects

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)



class DeleteSiteSelectionDocumentForm(BaseModel):
    """Request model for deleting a site selection document"""
    
    document_id                     : int = Field(..., description="Document ID to delete")
    user_id                         : int = Field(None, description="ID of the user requesting the deletion")
    org_id                          : int = Field(None, description="Organization ID")
    trial_id                        : int = Field(None, description="Trial ID")
    module_id                       : int = Field(None, description="Site Selection module ID")
    is_kitsa_admin                  : bool = Field(False, description="Whether the user is a Kitsa admin")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "trial_id": 789,
                "module_id": 101,
                "document_id": 102  
            }
        }
    }


async def handler(form: DeleteSiteSelectionDocumentForm, db: DBSession = None):
    """Main handler for deleting a site selection document"""
    try:
        if not form.org_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Organization ID is required",
                data=None
            )

        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin and form.trial_id and form.module_id:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.MEMBER,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to perform this action",
                    data=None,
                )

        # Verify the site selection module exists
        module_query = (
            select(MyTrialModule)
            .where(MyTrialModule.trial_id == form.trial_id, MyTrialModule.id == form.module_id)
        )

        module_result = await db.execute(module_query)
        module = module_result.scalar_one_or_none()

        if not module:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found",
                data=None
            )
        
        # Find the document by ID and verify it belongs to this site selection
        document_query = select(SiteSelectionDocument).where(
            SiteSelectionDocument.id == form.document_id,
            SiteSelectionDocument.module_id == form.module_id,
            SiteSelectionDocument.trial_id == form.trial_id
        )
        
        document_result = await db.execute(document_query)
        document = document_result.scalar_one_or_none()
        
        if not document:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Document not found or does not belong to the specified site selection",
                data=None
            )
        
        # Store document info for response
        document_title = document.title
        document_file_name = document.file_name
        document_file_path = document.file_path
        
        # Delete file from S3 if file path exists
        if document_file_path:
            logger.info(f"Deleting document '{document_title}' (ID: {form.document_id}) from S3: {document_file_path}")
            
            try:
                # Delete the S3 object
                delete_s3_objects([document_file_path])
                logger.info(f"S3 object deleted successfully: {document_file_path}")
            except Exception as e:
                logger.error(f"Error deleting S3 object: {str(e)}")
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Error deleting document file from storage: {str(e)}",
                    data=None
                )
        else:
            logger.info(f"No S3 file path found for document {form.document_id}")
        
        # Delete the document from database
        delete_stmt = delete(SiteSelectionDocument).where(
            SiteSelectionDocument.id == form.document_id,
            SiteSelectionDocument.module_id == form.module_id,
            SiteSelectionDocument.trial_id == form.trial_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        logger.info(f"Document '{document_title}' (ID: {form.document_id}) deleted successfully")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Document '{document_title}' deleted successfully",
            data={
                "deleted_document_id": form.document_id,
                "deleted_document_title": document_title,
                "deleted_file_name": document_file_name
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting document: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting document: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test 1: Delete a document
    print("\n=== Test 1: Delete Document ===")
    request = DeleteSiteSelectionDocumentForm(
        user_id=33,
        org_id=1,
        trial_id=5,
        module_id=19,
        document_id=1
    )
    
    result1 = test_handler(handler, request, stage='dev', db = 't')
    print(result1)
    
    # # Test 2: Try to delete non-existent document
    # print("\n=== Test 2: Delete Non-existent Document ===")
    # request_nonexistent = DeleteSiteSelectionDocumentForm(
    #     user_id=33,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=19,
    #     document_id=99999
    # )
    
    # result2 = test_handler(handler, request_nonexistent, stage='dev', db='t')
    # print(result2)
    
    # # Test 3: Try to delete document from wrong module
    # print("\n=== Test 3: Delete Document from Wrong Module ===")
    # request_wrong_module = DeleteSiteSelectionDocumentForm(
    #     user_id=33,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=99999,
    #     document_id=1
    # )
    
    # result3 = test_handler(handler, request_wrong_module, stage='dev', db='t')
    # print(result3)
    
    # # Test 4: Try to delete without org_id
    # print("\n=== Test 4: Delete Without Org ID ===")
    # request_no_org = DeleteSiteSelectionDocumentForm(
    #     user_id=55,
    #     site_selection_id=2,
    #     document_id=1
    # )
    
    # result4 = test_handler(handler, request_no_org, stage='dev')
    # print(result4)