import json
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._agent.agent import (
    AgentMaster, AgentMasterTool, AgentAvailableTools,
    AgentModelList,
)
from sqlalchemy import select, delete
from sqlalchemy.dialects.postgresql import insert

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeAgentMasterForm(BaseModel):
    """Request model for initializing agent masters"""
    pass


class AgentMasterInitResponse(BaseModel):
    """Response model for agent master initialization"""
    agents_initialized: int
    tools_initialized: int
    tool_assignments_initialized: int
    message: str
    details: List[Dict[str, Any]]


def load_prompt_from_file(name: str, base_dir: Path) -> Optional[str]:
    """Search all subdirectories of base_dir for a file named {name}.txt"""
    for txt_file in base_dir.rglob(f"{name}.txt"):
        try:
            text = txt_file.read_text(encoding="utf-8")
            logger.info(f"Loaded prompt for '{name}' from {txt_file}")
            return text
        except Exception as e:
            logger.warning(f"Failed to read {txt_file}: {e}")
    logger.debug(f"No prompt file found for '{name}'")
    return None


async def get_model_id_lookup(db: DBSession) -> set:
    """Return set of valid model_id strings — model_id is now the PK"""
    result = await db.execute(select(AgentModelList.model_id))
    valid_ids = {row[0] for row in result.all() if row[0]}
    logger.info(f"Loaded {len(valid_ids)} model entries into lookup set")
    return valid_ids


async def initialize_agent_masters(
    db: DBSession,
    config: List[Dict[str, Any]],
    model_lookup: set,
    base_dir: Path,
) -> List[Dict[str, Any]]:
    """Upsert AgentMaster rows from agent_master_init.json"""
    results = []
    for entry in config:
        agent_id = entry["agent_id"]
        model_id_key = entry.get("default_model_id")
        if model_id_key and model_id_key not in model_lookup:
            raise ValueError(
                f"AgentMaster '{agent_id}': model_id '{model_id_key}' not found in AgentModelList. "
                "Ensure agent_models_init.json has been loaded first."
            )
        default_model_id = model_id_key  # model_id is now the PK

        system_prompt = load_prompt_from_file(agent_id, base_dir)

        row = {
            "agent_id": agent_id,
            "agent_name": entry["agent_name"],
            "agent_description": entry.get("agent_description"),
            "agent_category": entry["agent_category"],
            "default_system_prompt": system_prompt,
            "default_model_id": default_model_id,
            "default_temperature": entry.get("default_temperature", 0.0),
        }

        stmt = insert(AgentMaster).values(row).on_conflict_do_update(
            index_elements=["agent_id"],
            set_={k: v for k, v in row.items() if k != "agent_id"},
        )
        await db.execute(stmt)
        logger.info(f"Upserted AgentMaster '{agent_id}' (model_id={default_model_id})")
        results.append({"agent_id": agent_id, "action": "upserted"})
    return results


async def initialize_agent_master_tools(
    db: DBSession,
    config: List[Dict[str, Any]],
    model_lookup: set,
    base_dir: Path,
) -> List[Dict[str, Any]]:
    """Upsert AgentMasterTool rows from agent_master_tools_init.json"""
    results = []
    for entry in config:
        tool_id = entry["tool_id"]
        model_id_key = entry.get("model_id")
        if model_id_key and model_id_key not in model_lookup:
            raise ValueError(
                f"AgentMasterTool '{tool_id}': model_id '{model_id_key}' not found in AgentModelList."
            )
        model_id = model_id_key  # model_id is now the PK

        system_prompt = load_prompt_from_file(tool_id, base_dir)

        row = {
            "tool_id": tool_id,
            "display_name": entry["display_name"],
            "description": entry.get("description"),
            "tool_category": entry["tool_category"],
            "tool_scope": entry["tool_scope"],
            "system_prompt": system_prompt,
            "model_id": model_id,
            "temperature": entry.get("temperature", 0.0),
            "sequence_order": entry.get("sequence_order", 0),
        }

        stmt = insert(AgentMasterTool).values(row).on_conflict_do_update(
            index_elements=["tool_id"],
            set_={k: v for k, v in row.items() if k != "tool_id"},
        )
        await db.execute(stmt)
        logger.info(f"Upserted AgentMasterTool '{tool_id}' (category={entry['tool_category']})")
        results.append({"tool_id": tool_id, "action": "upserted"})
    return results


async def initialize_agent_available_tools(
    db: DBSession,
    config: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Upsert AgentAvailableTools rows from agent_available_tools_init.json.

    Supports both tool assignments (target_type='tool') and agent delegations
    (target_type='agent'). JSON format:
      {
        "agent_id": "protocol_orchestrator",
        "tools": [{"tool_id": "kb_search", "sequence_order": 1}],
        "agents": [{"target_agent_id": "csr_orchestrator", "sequence_order": 10, "delegation_config": {...}}]
      }
    """
    results = []
    for agent_entry in config:
        agent_id = agent_entry["agent_id"]

        # Process tool assignments
        for tool_entry in agent_entry.get("tools", []):
            tool_id = tool_entry["tool_id"]
            row = {
                "agent_id": agent_id,
                "target_type": "tool",
                "tool_id": tool_id,
                "target_agent_id": None,
                "sequence_order": tool_entry.get("sequence_order", 0),
                "delegation_config": {},
            }
            stmt = insert(AgentAvailableTools).values(row).on_conflict_do_update(
                constraint="uix_agent_tool",
                set_={
                    "sequence_order": row["sequence_order"],
                    "delegation_config": row["delegation_config"],
                },
            )
            await db.execute(stmt)
            logger.info(f"Upserted AgentAvailableTools {agent_id} -> tool:{tool_id}")
            results.append({"agent_id": agent_id, "tool_id": tool_id, "target_type": "tool", "action": "upserted"})

        # Process agent delegations
        for agent_delegation in agent_entry.get("agents", []):
            target_agent_id = agent_delegation["target_agent_id"]
            delegation_config = agent_delegation.get("delegation_config", {})
            row = {
                "agent_id": agent_id,
                "target_type": "agent",
                "tool_id": None,
                "target_agent_id": target_agent_id,
                "sequence_order": agent_delegation.get("sequence_order", 0),
                "delegation_config": delegation_config,
            }
            stmt = insert(AgentAvailableTools).values(row).on_conflict_do_update(
                constraint="uix_agent_agent",
                set_={
                    "sequence_order": row["sequence_order"],
                    "delegation_config": row["delegation_config"],
                },
            )
            await db.execute(stmt)
            logger.info(f"Upserted AgentAvailableTools {agent_id} -> agent:{target_agent_id}")
            results.append({"agent_id": agent_id, "target_agent_id": target_agent_id, "target_type": "agent", "action": "upserted"})

    return results


async def handler(form: InitializeAgentMasterForm, db: DBSession):
    """Initialize the full agent + tool library from JSON seed files"""
    try:
        base_dir = Path(__file__).parent

        def load_json(filename: str):
            with open(base_dir / filename, "r", encoding="utf-8") as f:
                return json.load(f)

        agents_config = load_json("agents/config/agent_master_init.json")["agent_masters"]
        tools_config = load_json("tools/config/agent_master_tools_init.json")["agent_master_tools"]
        available_tools_config = load_json("tools/config/agent_available_tools_init.json")["agent_available_tools"]

        model_lookup = await get_model_id_lookup(db)

        agent_results = await initialize_agent_masters(db, agents_config, model_lookup, base_dir)
        tool_results = await initialize_agent_master_tools(db, tools_config, model_lookup, base_dir)
        assignment_results = await initialize_agent_available_tools(db, available_tools_config)

        # --- Prune stale rows not in the current config ---
        config_agent_ids = {e["agent_id"] for e in agents_config}
        config_tool_ids = {e["tool_id"] for e in tools_config}

        # Delete AgentAvailableTools referencing agents/tools no longer in config
        await db.execute(
            delete(AgentAvailableTools).where(
                AgentAvailableTools.agent_id.notin_(config_agent_ids)
            )
        )
        await db.execute(
            delete(AgentAvailableTools).where(
                AgentAvailableTools.target_type == 'tool',
                AgentAvailableTools.tool_id.notin_(config_tool_ids),
            )
        )

        # Delete stale agent and tool rows
        stale_agents = await db.execute(
            select(AgentMaster.agent_id).where(
                AgentMaster.agent_id.notin_(config_agent_ids)
            )
        )
        pruned_agents = [row[0] for row in stale_agents.all()]
        if pruned_agents:
            await db.execute(
                delete(AgentMaster).where(AgentMaster.agent_id.in_(pruned_agents))
            )
            logger.info(f"Pruned {len(pruned_agents)} stale agent(s): {pruned_agents}")

        stale_tools = await db.execute(
            select(AgentMasterTool.tool_id).where(
                AgentMasterTool.tool_id.notin_(config_tool_ids)
            )
        )
        pruned_tools = [row[0] for row in stale_tools.all()]
        if pruned_tools:
            await db.execute(
                delete(AgentMasterTool).where(AgentMasterTool.tool_id.in_(pruned_tools))
            )
            logger.info(f"Pruned {len(pruned_tools)} stale tool(s): {pruned_tools}")

        await db.commit()

        message = (
            f"Initialized {len(agent_results)} agent(s), {len(tool_results)} tool(s), "
            f"{len(assignment_results)} tool assignment(s)"
        )
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=AgentMasterInitResponse(
                agents_initialized=len(agent_results),
                tools_initialized=len(tool_results),
                tool_assignments_initialized=len(assignment_results),
                message=message,
                details=agent_results + tool_results + assignment_results,
            ).model_dump(),
        )

    except Exception as e:
        logger.error(f"Error initializing agent masters: {e}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing agent masters: {e}",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    result = test_handler(handler, InitializeAgentMasterForm(), stage="dev", db="t")
    print("=== Initialize Agent Masters ===")
    print(result)
    print(result)