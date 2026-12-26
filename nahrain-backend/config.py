"""Configuration & constants for the Nahrain AI backend."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ML_DIR = BASE_DIR / "ml"
MODELS_DIR = ML_DIR / "trained_models"

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
LOG_LEVEL = os.getenv("LOG_LEVEL", "info").lower()

APP_NAME = "Nahrain AI Backend"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = "Digital Twin water management system for Iraq"

# WeatherAPI.com — fetched live per governorate. Empty = live weather disabled.
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY", "")
WEATHER_API_BASE = "https://api.weatherapi.com/v1"
WEATHER_CACHE_TTL_SECONDS = int(os.getenv("WEATHER_CACHE_TTL_SECONDS", "600"))

# Iraq-wide rainfall climatology, used to convert *absolute* mm to a *change*
# percentage that the physics engine expects. Tuned to make a wet northern
# winter ≈ +20% and a dry southern summer ≈ -40%.
RAINFALL_REFERENCE_MM_PER_DAY = float(os.getenv("RAINFALL_REFERENCE_MM_PER_DAY", "1.5"))

# Physics constants
REGION_VULNERABILITY = {
    "upstream": 0.3,
    "midstream": 0.6,
    "downstream": 0.85,
    "delta": 1.0,
}

BASE_TIGRIS_FLOW_M3S = 2500
BASE_EUPHRATES_FLOW_M3S = 700

SEASON_FACTORS = {
    1: {"rain": 1.5, "demand": 0.7},
    2: {"rain": 1.2, "demand": 1.0},
    3: {"rain": 0.2, "demand": 1.6},
    4: {"rain": 0.6, "demand": 1.1},
}

IRAN_DEPENDENT_GOVS = ["diyala", "wasit", "maysan", "basra"]

# OpenRouter — server-side LLM provider for the AI orchestrator.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MAIN_MODEL = os.getenv("OPENROUTER_MAIN_MODEL", "qwen/qwen3-max")
OPENROUTER_FALLBACK_MODEL = os.getenv("OPENROUTER_FALLBACK_MODEL", "google/gemini-2.5-flash")
# Classifier is JSON-only — a small fast model is plenty. Defaults to a tiny
# Gemini Flash; if unset/empty, falls back to the main model.
OPENROUTER_CLASSIFIER_MODEL = (
    os.getenv("OPENROUTER_CLASSIFIER_MODEL", "google/gemini-2.0-flash-001") or None
)

# Tighter per-turn answer cap. Long reports go through /api/ai/reports/generate
# which keeps its own larger budget.
AI_CHAT_ANSWER_MAX_TOKENS = int(os.getenv("AI_CHAT_ANSWER_MAX_TOKENS", "512"))

# How many prior turns to feed back to the answer LLM. Lower = cheaper + faster.
AI_CHAT_HISTORY_TURNS = int(os.getenv("AI_CHAT_HISTORY_TURNS", "6"))
OPENROUTER_SITE_URL = os.getenv("OPENROUTER_SITE_URL", "https://nahrain.ai")
OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME", "Nahrain AI")
OPENROUTER_TIMEOUT_SECONDS = float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "45"))
OPENROUTER_MAX_RETRIES = int(os.getenv("OPENROUTER_MAX_RETRIES", "2"))

# Per-request tool-call guardrails. Excess calls are dropped (with a warning
# recorded in the response), never crash.
AI_MAX_TOOL_CALLS_PER_REQUEST = int(os.getenv("AI_MAX_TOOL_CALLS_PER_REQUEST", "8"))
AI_MAX_SIMULATION_CALLS_PER_REQUEST = int(os.getenv("AI_MAX_SIMULATION_CALLS_PER_REQUEST", "2"))
AI_MAX_ML_CALLS_PER_REQUEST = int(os.getenv("AI_MAX_ML_CALLS_PER_REQUEST", "4"))

# Admin auth — protects /api/ai/registry and the expert-knowledge admin endpoints.
# Default off so dev workflows keep working; set both vars in production.
AI_REQUIRE_ADMIN_AUTH = os.getenv("AI_REQUIRE_ADMIN_AUTH", "false").lower() in {"1", "true", "yes", "on"}
AI_ADMIN_TOKEN = os.getenv("AI_ADMIN_TOKEN", "")

# Expert auth — full per-expert login (username/password -> bearer token) so
# every captured expert insight is attributed to a known person.
EXPERT_TOKEN_BYTES = int(os.getenv("EXPERT_TOKEN_BYTES", "32"))
# Comma-separated "username:password:Display Name:role" tuples seeded on first
# boot when the experts table is empty. Empty = no expert accounts.
EXPERT_SEED = os.getenv("EXPERT_SEED", "")

# n8n integration — when a new PENDING expert-knowledge entry is captured, the
# backend fires a fire-and-forget POST to this webhook so n8n can notify a
# human reviewer (Telegram) with one-tap approve/reject. Empty = disabled.
N8N_PENDING_WEBHOOK_URL = os.getenv("N8N_PENDING_WEBHOOK_URL", "")

# Telegram reviewer poller — handles the Approve/Reject button taps by long-polling
# getUpdates (no public webhook/tunnel needed). n8n still SENDS the review card;
# this applies the decision. Set the bot token to enable it. Empty = disabled.
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# Optional shared secret echoed in the webhook payload + as X-Webhook-Secret so
# n8n can verify the call really came from this backend.
N8N_WEBHOOK_SECRET = os.getenv("N8N_WEBHOOK_SECRET", "")
# Public base URL of THIS backend, embedded in the webhook so n8n's approve/reject
# HTTP node knows where to call back. Falls back to localhost for local demos.
BACKEND_PUBLIC_URL = os.getenv("BACKEND_PUBLIC_URL", "http://localhost:8000")

# Voice/ASR transcription (Phase 5). Provider-agnostic: any OpenAI-compatible
# /audio/transcriptions endpoint works (OpenAI Whisper, Groq Whisper, etc.).
# Leave AI_ASR_PROVIDER_API_KEY empty to disable; the endpoint returns 503.
AI_ASR_PROVIDER_BASE_URL = os.getenv("AI_ASR_PROVIDER_BASE_URL", "https://api.openai.com/v1")
AI_ASR_PROVIDER_API_KEY = os.getenv("AI_ASR_PROVIDER_API_KEY", "")
AI_ASR_MODEL = os.getenv("AI_ASR_MODEL", "whisper-1")
AI_ASR_TIMEOUT_SECONDS = float(os.getenv("AI_ASR_TIMEOUT_SECONDS", "60"))
AI_ASR_MAX_AUDIO_BYTES = int(os.getenv("AI_ASR_MAX_AUDIO_BYTES", str(20 * 1024 * 1024)))  # 20 MB

# Scenario presets for the WebSocket simulator
SCENARIO_PRESETS = {
    "normal_year": {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": 0,
        "dam_fill_initial": 75,
    },
    "drought_2025": {
        "turkey_reduction": 35,
        "iran_reduction": 25,
        "rainfall_change": -45,
        "demand_change": 10,
        "quality_change": -15,
        "dam_fill_initial": 45,
    },
    "iran_cuts_diyala": {
        "turkey_reduction": 0,
        "iran_reduction": 50,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": -5,
        "dam_fill_initial": 70,
    },
}
