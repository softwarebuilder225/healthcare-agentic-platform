from fastapi import APIRouter, Path, Query, Depends
from pydantic import BaseModel
from typing import Dict, Any, List, Optional, Annotated
import json


from common.db.dependencies     import DBSession
from common.auth.dependencies   import get_current_user_id, get_optional_user_active_org_id
from common.models.api_models   import StandardResponse, ResponseStatus
from common.cache.redis_dependencies import RedisSession



# Create router with prefix and tag
protocol_router = APIRouter()

UserID          = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId     = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]
