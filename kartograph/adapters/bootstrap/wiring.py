from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kartograph.app_info import APP_INFO, AppInfo
from bw_gui.runtime.app_shell import AppShellConfig
from bw_gui.files import AppPaths, FileServiceError, configure_app

from kartograph.adapters.bootstrap.error_relay import ErrorRelay
from kartograph.adapters.gui.main_window_constants import MIN_WINDOW_HEIGHT, MIN_WINDOW_WIDTH
from kartograph.application.app_controller import KartographAppController
from kartograph.infrastructure.exporters.export_service import EXPORT_KINDS
from kartograph.core.usecases.register_usecases import NamesNotTransferredError
from kartograph.infrastructure.repositories.plan_repository_factory import build_plan_repository, build_plan_retention
from kartograph.infrastructure.repositories.settings_repository import JsonSettingsRepository
from kartograph.infrastructure.repositories.symbol_catalog_repository import JsonSymbolCatalogRepository


@dataclass(frozen=True)
class AppDependencies:
    """Composition-root payload for Kartograph GUI startup."""

    app_info: AppInfo
    shell_config: AppShellConfig
    settings_repository: JsonSettingsRepository
    controller: KartographAppController
    settings_save_errors: ErrorRelay[FileServiceError]
    backup_errors: ErrorRelay[FileServiceError]
    register_conflicts: ErrorRelay[NamesNotTransferredError]


def build_gui_dependencies(workspace_root: Path) -> AppDependencies:
    """Build all GUI dependencies for Kartograph from workspace root.

    Args:
        workspace_root: Root directory containing the ``config`` and
            ``plans`` subdirectories (also the start of the portable-marker
            search for the user data folder).

    Configures the file layer first (``bw_gui.files.configure_app``: export kinds
    PDF, CSV and PNG; the export settings snapshot is applied by the main window
    at start and after every settings change). Backups go to
    ``<user data folder>/backups`` (``AppPaths``: Windows ``%APPDATA%/Kartograph``). The error relays are bound to the main window by
    ``kartograph.py``; until then errors are logged and replayed on binding.
    """

    config_path = workspace_root / "config" / "kartograph_settings.json"
    symbols_path = workspace_root / "config" / "symbols.json"
    competences_path = workspace_root / "config" / "competences.json"
    default_plans_dir = workspace_root / "plans"

    configure_app(APP_INFO.name, EXPORT_KINDS)
    settings_save_errors: ErrorRelay[FileServiceError] = ErrorRelay("Einstellungen speichern")
    backup_errors: ErrorRelay[FileServiceError] = ErrorRelay("Sicherung")
    register_conflicts: ErrorRelay[NamesNotTransferredError] = ErrorRelay("Übertragen ins Register")
    data_dir = AppPaths.discover(APP_INFO.appdata_folder, start_dir=workspace_root, ensure=False).data_dir

    settings_repository = JsonSettingsRepository(config_path=config_path, on_save_error=settings_save_errors)
    backup_root = data_dir / "backups"
    plan_repository = build_plan_repository(
        backup_root, on_backup_error=backup_errors, on_names_not_transferred=register_conflicts
    )

    controller = KartographAppController(
        plan_repository=plan_repository,
        settings_repository=settings_repository,
        default_plans_dir=default_plans_dir,
        symbol_catalog_repository=JsonSymbolCatalogRepository(symbols_path, competences_path),
        on_state_changed=lambda _state: None,  # replaced by main_window after init
        retention=build_plan_retention(backup_root, plan_repository),
    )

    return AppDependencies(
        app_info=APP_INFO,
        shell_config=AppShellConfig(
            title=APP_INFO.window_title,
            geometry="1320x860",
            min_width=MIN_WINDOW_WIDTH,
            min_height=MIN_WINDOW_HEIGHT,
        ),
        settings_repository=settings_repository,
        controller=controller,
        settings_save_errors=settings_save_errors,
        backup_errors=backup_errors,
        register_conflicts=register_conflicts,
    )
