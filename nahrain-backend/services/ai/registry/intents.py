"""Intent registry — declarative definitions of what kinds of questions the AI handles.

Loaded from `config/ai/intents.json` if present, otherwise from the built-in
defaults below. The classifier prompt is built from this registry dynamically.
"""
import json
import logging
from pathlib import Path
from typing import Any, Optional

from config import BASE_DIR

logger = logging.getLogger(__name__)

INTENTS_OVERRIDE_PATH = BASE_DIR / "config" / "ai" / "intents.json"


_DEFAULT_INTENTS: list[dict[str, Any]] = [
    {
        "name": "general_question",
        "description": "Conceptual or educational question about water topics; no live platform data needed.",
        "typical_examples": [
            "What is salinity?",
            "How does drought affect agriculture?",
            "What is a digital twin?",
        ],
        "expected_entities": [],
        "recommended_tool_categories": [],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform_short",
    },
    {
        "name": "current_status_question",
        "description": "User asks about current status without naming a specific entity (overall situation, today, now).",
        "typical_examples": [
            "What is the current water situation in Iraq?",
            "How is the country doing on water today?",
        ],
        "expected_entities": [],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "governorate_analysis",
        "description": "User asks about a specific governorate's status, demand, supply, or quality.",
        "typical_examples": [
            "What is the current status of Dhi Qar?",
            "شنو وضع البصرة؟",
            "How is water in Baghdad?",
        ],
        "expected_entities": ["governorate"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "river_analysis",
        "description": "User asks about a specific river (Tigris, Euphrates, or tributary).",
        "typical_examples": [
            "Tell me about the Tigris.",
            "ما حال الفرات؟",
        ],
        "expected_entities": ["river"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "dam_analysis",
        "description": "User asks about a specific dam or barrage.",
        "typical_examples": [
            "What's the situation at Mosul Dam?",
            "Haditha dam status?",
        ],
        "expected_entities": ["dam"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "water_quality_question",
        "description": "Question about water quality at a location.",
        "typical_examples": [
            "How is water quality in Basra?",
            "Give me a report about Basra water quality.",
        ],
        "expected_entities": ["governorate"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "salinity_question",
        "description": "Question specifically about salinity at a location.",
        "typical_examples": [
            "What is the salinity in Basra?",
            "ملوحة المياه في البصرة؟",
        ],
        "expected_entities": ["governorate"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "scenario_simulation",
        "description": "Hypothetical 'what if' question — inflow drop, rainfall change, demand increase, etc.",
        "typical_examples": [
            "What if Tigris inflow drops by 20%?",
            "ماذا لو انخفض مطر بنسبة 30% خلال شهرين؟",
            "إذا قلت واردات الفرات 25% شنو يصير على البصرة؟",
        ],
        "expected_entities": ["river", "percentages", "time_horizon_days"],
        "recommended_tool_categories": ["simulation"],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": True,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform_scenario",
    },
    {
        "name": "risk_prediction",
        "description": "User asks for a model-based risk or days-to-critical prediction.",
        "typical_examples": [
            "How many days until Dhi Qar reaches danger?",
            "Predict the risk for Basra.",
        ],
        "expected_entities": ["governorate", "time_horizon_days"],
        "recommended_tool_categories": ["prediction"],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": False,
        "usually_needs_prediction": True,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "decision_recommendation",
        "description": "User asks for a recommended action or decision support.",
        "typical_examples": [
            "What should we do about Basra's deficit?",
            "Suggest actions for the Tigris drought.",
        ],
        "expected_entities": [],
        "recommended_tool_categories": ["platform_data", "expert_knowledge", "simulation"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": True,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "expert_knowledge_query",
        "description": "User asks for what experts say or recommend.",
        "typical_examples": [
            "What do experts recommend monitoring when Tigris flow drops?",
            "Tell me what experts say about Basra salinity.",
        ],
        "expected_entities": [],
        "recommended_tool_categories": ["expert_knowledge"],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": True,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "expert_knowledge_capture",
        "description": "User (an expert) shares operational/field knowledge worth saving for review.",
        "typical_examples": [
            "When Tigris flow drops, Wasit and Diyala should be monitored early.",
            "من تجربتي عندما ينخفض دجلة...",
        ],
        "expected_entities": [],
        "recommended_tool_categories": ["expert_knowledge"],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": True,
        "default_response_style": "freeform_acknowledge",
    },
    {
        "name": "comparison",
        "description": "User compares two or more entities.",
        "typical_examples": [
            "Compare Basra and Maysan.",
            "قارن بين بغداد وذي قار.",
        ],
        "expected_entities": ["governorate"],
        "recommended_tool_categories": ["platform_data"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform",
    },
    {
        "name": "report_request",
        "description": "User explicitly asks for a structured report, table, or formal summary.",
        "typical_examples": [
            "Give me a report on Basra water quality.",
            "Make a table comparing all governorates.",
        ],
        "expected_entities": [],
        "recommended_tool_categories": ["platform_data", "prediction"],
        "usually_needs_platform_data": True,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "structured_report",
    },
    {
        "name": "unclear",
        "description": "The intent could not be determined or is out of scope.",
        "typical_examples": ["hi", "what?", "asdf"],
        "expected_entities": [],
        "recommended_tool_categories": [],
        "usually_needs_platform_data": False,
        "usually_needs_simulation": False,
        "usually_needs_prediction": False,
        "usually_needs_expert_knowledge": False,
        "usually_needs_expert_capture": False,
        "default_response_style": "freeform_short",
    },
]


def _load() -> list[dict[str, Any]]:
    if INTENTS_OVERRIDE_PATH.exists():
        try:
            raw = json.loads(INTENTS_OVERRIDE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "intents" in raw:
                return raw["intents"]
            if isinstance(raw, list):
                return raw
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("Failed to load intents override: %s", e)
    return _DEFAULT_INTENTS


INTENTS: dict[str, dict[str, Any]] = {i["name"]: dict(i) for i in _load()}


def list_intents() -> list[dict[str, Any]]:
    return list(INTENTS.values())


def list_names() -> list[str]:
    return list(INTENTS.keys())


def get(name: Optional[str]) -> Optional[dict[str, Any]]:
    if not name:
        return None
    return INTENTS.get(name)


def defaults_for(name: Optional[str]) -> dict[str, Any]:
    """Default 'needs.*' flags for an intent. Returns all-false if unknown."""
    intent = get(name) or {}
    return {
        "platform_data": bool(intent.get("usually_needs_platform_data")),
        "simulation": bool(intent.get("usually_needs_simulation")),
        "prediction": bool(intent.get("usually_needs_prediction")),
        "expert_knowledge": bool(intent.get("usually_needs_expert_knowledge")),
        "expert_capture": bool(intent.get("usually_needs_expert_capture")),
        "geography_context": False,
        "report_format": intent.get("default_response_style") == "structured_report",
    }


def summary_for_prompt() -> list[dict[str, Any]]:
    return [
        {
            "name": i["name"],
            "description": i["description"],
            "expected_entities": i["expected_entities"],
            "examples": i["typical_examples"][:2],
        }
        for i in INTENTS.values()
    ]
