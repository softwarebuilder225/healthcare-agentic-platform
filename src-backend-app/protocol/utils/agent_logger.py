"""
Simple Agent Logging Utility
Provides configurable logging levels: OFF, BASIC, DETAILED, FULL, DEBUG
"""
import os
import logging
import functools
import time
from typing import Any, Callable, Dict, Optional
from datetime import datetime

# Define log levels
class AgentLogLevel:
    OFF = "OFF"
    BASIC = "BASIC"
    DETAILED = "DETAILED"
    FULL = "FULL"
    DEBUG = "DEBUG"

class AgentLogger:
    def __init__(self):
        self.level = os.environ.get("AGENT_LOG_LEVEL", AgentLogLevel.OFF).upper()
        self.logger = logging.getLogger("agent_tools")
        
        # Set up logger if not already configured
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '[%(asctime)s] %(levelname)s - %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.DEBUG)
    
    def should_log(self) -> bool:
        return self.level != AgentLogLevel.OFF
    
    def log_agent_init(self, agent_type: str, tools: list):
        """Log agent initialization"""
        if not self.should_log():
            return
            
        if self.level in [AgentLogLevel.BASIC, AgentLogLevel.DETAILED, AgentLogLevel.FULL, AgentLogLevel.DEBUG]:
            self.logger.info(f"🤖 AGENT [{agent_type}] initialized with {len(tools)} tools: {', '.join(tools)}")
    
    def log_tool_call(self, agent_type: str, tool_name: str, params: Dict[str, Any] = None):
        """Log tool call start"""
        if not self.should_log():
            return
            
        if self.level == AgentLogLevel.BASIC:
            self.logger.info(f"🔧 TOOL [{agent_type}::{tool_name}] called")
        elif self.level in [AgentLogLevel.DETAILED, AgentLogLevel.FULL, AgentLogLevel.DEBUG]:
            param_str = ""
            if params and self.level in [AgentLogLevel.DETAILED, AgentLogLevel.FULL, AgentLogLevel.DEBUG]:
                # Format parameters for readable logging
                formatted_params = []
                for key, value in params.items():
                    if isinstance(value, str) and len(value) > 50:
                        formatted_params.append(f"{key}='{value[:47]}...'")
                    elif isinstance(value, (list, dict)):
                        formatted_params.append(f"{key}={type(value).__name__}({len(value)})")
                    else:
                        formatted_params.append(f"{key}={value}")
                param_str = f" with params: {', '.join(formatted_params)}"
            
            self.logger.info(f"🔧 TOOL [{agent_type}::{tool_name}] called{param_str}")
    
    def log_tool_result(self, agent_type: str, tool_name: str, result: Any, duration_ms: float, success: bool = True, error: str = None):
        """Log tool call result"""
        if not self.should_log():
            return
            
        status = "✅" if success else "❌"
        
        if self.level == AgentLogLevel.BASIC:
            self.logger.info(f"{status} TOOL [{agent_type}::{tool_name}] completed ({duration_ms:.1f}ms)")
        elif self.level == AgentLogLevel.DETAILED:
            self.logger.info(f"{status} TOOL [{agent_type}::{tool_name}] completed ({duration_ms:.1f}ms)")
            if not success and error:
                self.logger.error(f"❌ ERROR in {tool_name}: {error}")
        elif self.level in [AgentLogLevel.FULL, AgentLogLevel.DEBUG]:
            result_str = ""
            if success and result is not None and self.level in [AgentLogLevel.FULL, AgentLogLevel.DEBUG]:
                if isinstance(result, dict):
                    result_str = f" → dict with keys: {list(result.keys())}"
                elif isinstance(result, (list, tuple)):
                    result_str = f" → {type(result).__name__}({len(result)})"
                elif isinstance(result, str) and len(result) > 100:
                    result_str = f" → '{result[:97]}...'"
                else:
                    result_str = f" → {result}"
            
            self.logger.info(f"{status} TOOL [{agent_type}::{tool_name}] completed ({duration_ms:.1f}ms){result_str}")
            
            if not success and error:
                self.logger.error(f"❌ ERROR in {tool_name}: {error}")
    
    def log_agent_message(self, agent_type: str, message: str, is_user: bool = False):
        """Log agent messages"""
        if not self.should_log():
            return
            
        if self.level in [AgentLogLevel.DEBUG]:
            role = "👤 USER" if is_user else "🤖 AGENT"
            msg_preview = message[:100] + "..." if len(message) > 100 else message
            self.logger.debug(f"{role} [{agent_type}]: {msg_preview}")

# Global logger instance
_agent_logger = AgentLogger()

def get_agent_logger() -> AgentLogger:
    """Get the global agent logger"""
    return _agent_logger

def set_agent_log_level(level: str):
    """Set the agent log level"""
    _agent_logger.level = level.upper()
    if level != AgentLogLevel.OFF:
        _agent_logger.logger.info(f"🔧 Agent logging level set to: {level}")

def tool_logger(agent_type: str):
    """Decorator for logging tool calls"""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            logger = get_agent_logger()
            
            if not logger.should_log():
                return await func(*args, **kwargs)
            
            tool_name = func.__name__
            
            # Extract parameters (skip ctx parameter)
            params = {}
            if kwargs:
                params = {k: v for k, v in kwargs.items() if k != 'ctx'}
            
            # Log tool call
            logger.log_tool_call(agent_type, tool_name, params)
            
            # Execute tool and measure time
            start_time = time.time()
            try:
                result = await func(*args, **kwargs)
                duration_ms = (time.time() - start_time) * 1000
                logger.log_tool_result(agent_type, tool_name, result, duration_ms, success=True)
                return result
            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                logger.log_tool_result(agent_type, tool_name, None, duration_ms, success=False, error=str(e))
                raise
        
        return wrapper
    return decorator