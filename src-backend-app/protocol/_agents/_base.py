"""
Base classes and utilities for section agents
"""
import logging
import hashlib
import time
import os
from abc                                    import ABC, abstractmethod
from typing                                 import Dict, List, Any, Callable, Optional
from functools                              import wraps
from pydantic_ai                            import Agent, RunContext
from pydantic                               import BaseModel, Field, ConfigDict
from sqlalchemy.ext.asyncio                 import AsyncSession
from sqlalchemy                             import select, desc

from common.models.protocol.section_models  import CompletenessAssessment, GatheredInformation
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage, ConversationSummary
from protocol._agents._agent_config         import (AgentConfigManager, AgentRuntimeConfig)
from protocol.utils.utils_knowledge_base    import KnowledgeBaseService

logger = logging.getLogger(__name__)

class SectionAgentDeps(BaseModel):
    """Dependencies for all section agents"""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # Services and configuration
    config: 'AgentRuntimeConfig'
    knowledge_base_service: 'KnowledgeBaseService'

    # conversation context for agent
    conversation_id: Optional[int] = None # ID of the conversation for context
    conversation_history: Optional[str] = None  # Context for agent to use in responses

    # Database session
    db_session: AsyncSession
    

class AgentConfigurationError(Exception):
    """Custom exception for agent configuration errors"""
    pass

class AgentLoopDetectionError(Exception):
    """Custom exception for infinite loop detection in agent tool calls"""
    pass

class LoopDetector:
    """Core loop detection system for agent tools - always enabled"""
    
    def __init__(self):
        self.call_history = {}  # {tool_name: [call_records]}
        self.max_identical_calls = int(os.environ.get('AGENT_MAX_IDENTICAL_CALLS', '3'))
        self.time_window_seconds = int(os.environ.get('AGENT_LOOP_TIME_WINDOW', '300'))  # 5 minutes
        self.enabled = True  # Always enabled - core safety feature
        
    def _create_call_signature(self, tool_name: str, args: tuple, kwargs: dict) -> str:
        """Create a unique signature for a tool call"""
        # Create a deterministic hash of the parameters
        content = f"{tool_name}:{str(args)}:{str(sorted(kwargs.items()))}"
        return hashlib.md5(content.encode()).hexdigest()
    
    def _cleanup_old_calls(self, tool_name: str):
        """Remove calls outside the time window"""
        if tool_name not in self.call_history:
            return
            
        current_time = time.time()
        cutoff_time = current_time - self.time_window_seconds
        
        self.call_history[tool_name] = [
            record for record in self.call_history[tool_name]
            if record['timestamp'] > cutoff_time
        ]
    
    def check_and_record_call(self, tool_name: str, args: tuple, kwargs: dict) -> None:
        """Check for loops and record the call - raises exception if loop detected"""
        if not self.enabled:
            return
            
        # Clean up old calls first
        self._cleanup_old_calls(tool_name)
        
        # Create signature for this call
        signature = self._create_call_signature(tool_name, args, kwargs)
        current_time = time.time()
        
        # Initialize tool history if needed
        if tool_name not in self.call_history:
            self.call_history[tool_name] = []
        
        # Count identical calls in the time window
        identical_calls = [
            record for record in self.call_history[tool_name]
            if record['signature'] == signature
        ]
        
        # Check for loop condition
        if len(identical_calls) >= self.max_identical_calls:
            error_msg = (
                f"INFINITE LOOP DETECTED: Tool '{tool_name}' called {len(identical_calls)} times "
                f"with identical parameters within {self.time_window_seconds} seconds. "
                f"Last call signatures: {[r['signature'][:8] for r in identical_calls[-3:]]}"
            )
            logger.error(error_msg)
            raise AgentLoopDetectionError(error_msg)
        
        # Log warning at threshold
        if len(identical_calls) >= self.max_identical_calls - 1:
            logger.warning(
                f"Loop warning: Tool '{tool_name}' called {len(identical_calls)} times "
                f"with identical parameters. One more call will trigger loop protection."
            )
        
        # Record this call
        self.call_history[tool_name].append({
            'signature': signature,
            'timestamp': current_time,
            'args': str(args)[:100],  # Truncate for logging
            'kwargs': str(kwargs)[:100]  # Truncate for logging
        })
    
    def reset_history(self, tool_name: str = None):
        """Reset call history for a specific tool or all tools"""
        if tool_name:
            self.call_history.pop(tool_name, None)
        else:
            self.call_history.clear()
    
    def get_stats(self) -> Dict[str, Any]:
        """Get loop detection statistics"""
        stats = {
            'enabled': self.enabled,
            'max_identical_calls': self.max_identical_calls,
            'time_window_seconds': self.time_window_seconds,
            'tools_tracked': len(self.call_history),
            'total_calls': sum(len(calls) for calls in self.call_history.values()),
            'tool_call_counts': {
                tool: len(calls) for tool, calls in self.call_history.items()
            }
        }
        return stats

# Global loop detector instance
_loop_detector = LoopDetector()

def with_loop_detection(func: Callable) -> Callable:
    """Decorator to add loop detection to any function - core safety feature"""
    @wraps(func)
    async def async_wrapper(*args, **kwargs):
        tool_name = f"{func.__module__}.{func.__name__}"
        _loop_detector.check_and_record_call(tool_name, args, kwargs)
        return await func(*args, **kwargs)
    
    @wraps(func)
    def sync_wrapper(*args, **kwargs):
        tool_name = f"{func.__module__}.{func.__name__}"
        _loop_detector.check_and_record_call(tool_name, args, kwargs)
        return func(*args, **kwargs)
    
    # Return appropriate wrapper based on function type
    import asyncio
    if asyncio.iscoroutinefunction(func):
        return async_wrapper
    else:
        return sync_wrapper

class BaseSectionAgent(ABC):
    """Base class for all section agents with strict database configuration"""
    
    def __init__(self, agent_type: str, output_type: type):
        self.agent_type = agent_type
        self.output_type = output_type
        self._agent_instance = None
        self._registered_tools = []  # Track registered tools

    async def _get_latest_summary(self, conversation_id: int, db_session: AsyncSession) -> Optional[ConversationSummary]:
        """Get the latest summary for a conversation"""
        query = select(ConversationSummary).where(
            ConversationSummary.conversation_id == conversation_id
        ).order_by(desc(ConversationSummary.version)).limit(1)

        result = await db_session.execute(query)
        return result.scalar_one_or_none()
        
    # Prepare conversation history for context for the agent
    async def prepare_conversation_history_context(self, conversation_id: int, db_session: AsyncSession) -> tuple[str, Dict[str, Any]]:
        """Fetch and format conversation history for context"""
        try:
            # Get latest summary
            latest_summary = await self._get_latest_summary(conversation_id, db_session)

            # summary version
            summary_version = latest_summary.version if latest_summary else 0
            
            if latest_summary:
                # Get the timestamp of the last summarized message
                last_message_query = select(ConversationMessage.created_at).where(
                    ConversationMessage.id == latest_summary.end_message_id
                )
                last_message_result = await db_session.execute(last_message_query)
                last_message_timestamp = last_message_result.scalar()
                
                # Get messages after last summary
                messages_query = select(ConversationMessage).where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.created_at > last_message_timestamp
                ).order_by(
                    desc(ConversationMessage.created_at),
                    desc(ConversationMessage.id)
                )

            else:
                # If no summary, get all messages in reverse order
                messages_query = select(ConversationMessage).where(
                    ConversationMessage.conversation_id == conversation_id
                ).order_by(
                    desc(ConversationMessage.created_at),
                    desc(ConversationMessage.id)
                )

            result = await db_session.execute(messages_query)
            messages = list(reversed(result.scalars().all()))
            
            # last message index
            start_message_index = messages[0].id if messages else 0
            last_message_index = messages[-1].id if messages else 0

            # summary metadata details
            summary_metadata = {
                "start_message_index": start_message_index,
                "last_message_index": last_message_index,
                "summary_version": summary_version,
                "message_count": len(messages)
            }

            # Build context parts
            context_parts = []

            if latest_summary and messages:
                context_parts.extend([
                    "=" * 50,
                    "CONVERSATION SUMMARY",
                    "=" * 50,
                    "SUMMARY CONTENT:",
                    latest_summary.content,
                    "",
                    "=" * 50,
                    "RECENT MESSAGES SINCE SUMMARY",
                    "=" * 50
                ])
            elif latest_summary:
                context_parts.extend([
                    "=" * 50,
                    "CONVERSATION SUMMARY",
                    "=" * 50,
                    "SUMMARY CONTENT:",
                    latest_summary.content,
                    ""
                ])
            else:
                context_parts.extend([
                    "=" * 50,
                    "CONVERSATION HISTORY",
                    "=" * 50
                ])

            # Add messages to context
            for message in messages:
                context_parts.append(f"{message.role.upper()}: {message.content}")

            return "\n".join(context_parts), summary_metadata

        except Exception as e:
            logger.error(f"Error preparing conversation history context: {e}")
            return "", {}

    def enhance_system_prompt_with_conversation_context(
        self, 
        base_prompt: str, 
        conversation_history: str
    ) -> str:
        """Enhance system prompt with conversation history context"""
        if not conversation_history.strip():
            return base_prompt
        
        # Insert conversation history before the main instructions
        enhanced_prompt = f"""{base_prompt}

{conversation_history}

## Current Response Guidelines
Based on the conversation history above, provide responses that:
1. Reference and build upon previous discussions
2. Maintain continuity with earlier exchanges
3. Avoid repeating information already covered
4. Progress the conversation toward completion of the protocol section
5. Address any unresolved questions from previous messages
"""

        return enhanced_prompt.strip()


    async def get_configured_agent(self, deps: SectionAgentDeps) -> tuple[Agent, Dict[str, Any]]:
        """Get a configured agent instance using database configuration"""
        if self._agent_instance is None:
                        
            conversation_history_text = ""
            summary_metadata = {}
            if deps.conversation_id and deps.db_session:
                conversation_history_text, summary_metadata = await self.prepare_conversation_history_context(
                    deps.conversation_id, 
                    deps.db_session
                )
                
                # Store conversation history in deps for tool access
                deps.conversation_history = conversation_history_text
            
            if conversation_history_text:
                # Enhance system prompt with conversation history
                enhanced_system_prompt = self.enhance_system_prompt_with_conversation_context(
                    deps.config.system_prompt,
                    conversation_history_text
                )
            else:
                enhanced_system_prompt = deps.config.system_prompt

            # Create Agent with correct PydanticAI parameters
            self._agent_instance = Agent(
                model=deps.config.model_path,
                output_type=self.output_type,
                system_prompt=enhanced_system_prompt,
                deps_type=SectionAgentDeps
            )
            
            # Register common and section-specific tools
            await self.register_tools()
            
            # Log agent initialization (if logging is enabled)
            try:
                from protocol.utils.agent_logger import get_agent_logger
                agent_logger = get_agent_logger()
                agent_logger.log_agent_init(self.agent_type, self._registered_tools)
            except ImportError:
                # Logging is optional - continue without it
                pass

        return self._agent_instance, summary_metadata

    def _register_tool_with_loop_protection(self, tool_func, tool_name: str = None):
        """Register a tool with automatic loop detection and optional logging"""
        actual_tool_name = tool_name or tool_func.__name__
        
        # Always apply loop detection (core safety feature)
        protected_func = with_loop_detection(tool_func)
        
        # Apply logging if available (optional feature)
        try:
            from protocol.utils.agent_logger import tool_logger
            decorated_func = tool_logger(self.agent_type)(protected_func)
        except ImportError:
            # Logging is optional - use tool with just loop protection
            decorated_func = protected_func
        
        # Register with the agent
        self._agent_instance.tool(decorated_func)
        
        # Track registered tool
        self._registered_tools.append(actual_tool_name)
        
        return decorated_func

    # Backward compatibility - keep old method name
    def _register_tool_with_logging(self, tool_func, tool_name: str = None):
        """Legacy method name for backward compatibility"""
        return self._register_tool_with_loop_protection(tool_func, tool_name)

    @abstractmethod
    async def register_tools(self):
        """Register tools specific to this agent"""
        pass

    @abstractmethod
    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of section content"""
        pass

    @abstractmethod 
    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from content"""
        pass

    @abstractmethod
    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to content"""
        pass

    @abstractmethod
    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate content against requirements"""
        pass

    async def get_knowledge_context(self, query: str, deps: SectionAgentDeps) -> str:
        """Get relevant knowledge base context"""
        try:
            context = await deps.knowledge_base_service.get_knowledge_context(
                query=query,
                max_results=5
            )
            return context
        except Exception as e:
            logger.error(f"Error getting knowledge context: {str(e)}")
            return ""

    # Loop detection management methods
    def reset_loop_detection(self, tool_name: str = None):
        """Reset loop detection history for this agent's tools"""
        global _loop_detector
        if tool_name:
            _loop_detector.reset_history(tool_name)
        else:
            # Reset for all tools from this agent
            for registered_tool in self._registered_tools:
                _loop_detector.reset_history(registered_tool)

    def get_loop_detection_stats(self) -> Dict[str, Any]:
        """Get loop detection statistics"""
        global _loop_detector
        return _loop_detector.get_stats()

async def create_agent_with_config(
    agent_instance: BaseSectionAgent,
    db_session: AsyncSession,
    protocol_id: int,
    section_id: int = None,
    conversation_id: int = None,
    knowledge_base_service: 'KnowledgeBaseService' = None  # Added optional knowledge_base_service parameter
) -> tuple[Agent, SectionAgentDeps, Dict[str, Any]]:
    """Create a section agent with database configuration - strict mode only"""
    try:
        # Get configuration from database using the ConfigManager
        config_manager = AgentConfigManager(db_session)
        runtime_config = await config_manager.get_agent_config(
            protocol_id=protocol_id,
            section_id=section_id,
            agent_type=agent_instance.agent_type
        )
        
        # Initialize knowledge base service if provided
        if knowledge_base_service is None:
            print("knowledge base_service is None, initializing default KnowledgeBaseService")
            knowledge_base_service = KnowledgeBaseService()
        
        # Create dependencies
        deps = SectionAgentDeps(
            config=runtime_config,
            knowledge_base_service=knowledge_base_service,
            conversation_id=conversation_id,
            db_session=db_session
        )
        
        # Get configured agent instance
        agent, summary_metadata = await agent_instance.get_configured_agent(deps)

        logger.info(f"Successfully created {agent_instance.agent_type} agent with database configuration")
        return agent, deps, summary_metadata

    except Exception as e:
        logger.error(f"Failed to create agent with config: {str(e)}")
        raise AgentConfigurationError(f"Failed to create agent: {str(e)}")

# Utility functions for loop detection management
def reset_global_loop_detection():
    """Reset all loop detection history globally"""
    global _loop_detector
    _loop_detector.reset_history()

def get_global_loop_detection_stats() -> Dict[str, Any]:
    """Get global loop detection statistics"""
    global _loop_detector
    return _loop_detector.get_stats()

def configure_loop_detection(max_calls: int = 3, time_window: int = 300):
    """Configure global loop detection parameters"""
    global _loop_detector
    _loop_detector.max_identical_calls = max_calls
    _loop_detector.time_window_seconds = time_window
    logger.info(f"Loop detection configured: max_calls={max_calls}, time_window={time_window}s")