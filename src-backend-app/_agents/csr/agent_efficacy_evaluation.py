"""
Efficacy Evaluation Agent - Creates efficacy evaluation section for Clinical Study Report
"""
import logging
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext, UsageLimits
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from _agents._base import SectionAgentDeps, BaseSectionAgent
from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)


class EfficacyEvaluationAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("csr_efficacy_evaluation", str)
    
    
    async def register_tools(self):
        """Register agent tools - inheriting from base class"""
        pass
