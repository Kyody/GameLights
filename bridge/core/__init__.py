"""Core game-agnostic state schema and event bus for the Lights hub."""

from .bus import EventBus
from .paths import default_config, get_user_config_path, get_user_data_dir, is_frozen, load_or_init_config, repo_root, resolve_config_path, resource_root, save_user_config
from .schema import Alert, AmbientState, Event, NormalizedState
from .version import APP_NAME, APP_SLUG, APP_VERSION, DEFAULT_GITHUB_REPO

__all__ = [
    "APP_NAME",
    "APP_SLUG",
    "APP_VERSION",
    "Alert",
    "AmbientState",
    "DEFAULT_GITHUB_REPO",
    "Event",
    "EventBus",
    "NormalizedState",
    "default_config",
    "get_user_config_path",
    "get_user_data_dir",
    "is_frozen",
    "load_or_init_config",
    "repo_root",
    "resolve_config_path",
    "resource_root",
    "save_user_config",
]
