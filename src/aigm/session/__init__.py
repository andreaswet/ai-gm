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
from aigm.session.settings import (
    SettingPack,
    SettingPackError,
    data_directory,
    list_settings,
    load_setting_pack,
)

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
    "SettingPack",
    "SettingPackError",
    "StoryPage",
    "TurnRolls",
    "TurnView",
    "UsageView",
    "config_path",
    "create_campaign",
    "data_directory",
    "fake_providers",
    "list_settings",
    "live_providers",
    "load_setting_pack",
]
