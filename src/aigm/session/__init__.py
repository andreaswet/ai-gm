"""session — the game API shared by every front end (CLI, web). See D-012.

Front ends handle input and output only. This package must never import
``aigm.cli`` or any web framework.
"""

from aigm.memory import OldCampaignError
from aigm.ruleset import IntentError, RulesPackError
from aigm.session.campaign import (
    INTENT_ERROR_MESSAGE,
    MAX_PARTY,
    RULES_ERROR_MESSAGE,
    WAITING_MESSAGE,
    CampaignBusyError,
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
    TurnWaitingError,
    UsageView,
    WaitingView,
    campaign_access,
    create_campaign,
    delete_campaign,
    load_ruleset,
)
from aigm.session.providers import config_path, fake_providers, live_providers
from aigm.session.setting_upload import (
    SETTING_UPLOAD_LIMIT,
    SettingUploadNoSpace,
    SettingUploadTooLarge,
    install_setting_archive,
)
from aigm.session.settings import (
    SettingPack,
    SettingPackError,
    data_directory,
    list_rules_packs,
    list_settings,
    load_setting_pack,
)

__all__ = [
    "MAX_PARTY",
    "INTENT_ERROR_MESSAGE",
    "RULES_ERROR_MESSAGE",
    "CampaignBusyError",
    "CampaignSession",
    "EntityView",
    "InputSection",
    "IntentError",
    "NarratorView",
    "OldCampaignError",
    "ProvidersFactory",
    "RoleCost",
    "RulesPackError",
    "RollView",
    "SceneSnapshot",
    "SceneView",
    "SETTING_UPLOAD_LIMIT",
    "SessionSummary",
    "SettingPack",
    "SettingPackError",
    "SettingUploadNoSpace",
    "SettingUploadTooLarge",
    "StoryPage",
    "TurnRolls",
    "TurnView",
    "TurnWaitingError",
    "UsageView",
    "WAITING_MESSAGE",
    "WaitingView",
    "campaign_access",
    "config_path",
    "create_campaign",
    "data_directory",
    "delete_campaign",
    "fake_providers",
    "install_setting_archive",
    "list_rules_packs",
    "list_settings",
    "live_providers",
    "load_ruleset",
    "load_setting_pack",
]
