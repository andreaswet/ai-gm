"""session — the game API shared by every front end (CLI, web). See D-012.

Front ends handle input and output only. This package must never import
``aigm.cli`` or any web framework.
"""

from aigm.session.campaign import (
    INTENT_ERROR_MESSAGE,
    RULES_ERROR_MESSAGE,
    CampaignSession,
    EntityView,
    InputSection,
    NarratorView,
    ProvidersFactory,
    RoleCost,
    RollView,
    SceneSnapshot,
    SceneView,
    SessionSummary,
    StoryPage,
    TurnRolls,
    TurnView,
    UsageView,
    create_campaign,
)
from aigm.session.providers import config_path, fake_providers, live_providers

__all__ = [
    "INTENT_ERROR_MESSAGE",
    "RULES_ERROR_MESSAGE",
    "CampaignSession",
    "EntityView",
    "InputSection",
    "NarratorView",
    "ProvidersFactory",
    "RoleCost",
    "RollView",
    "SceneSnapshot",
    "SceneView",
    "SessionSummary",
    "StoryPage",
    "TurnRolls",
    "TurnView",
    "UsageView",
    "config_path",
    "create_campaign",
    "fake_providers",
    "live_providers",
]
