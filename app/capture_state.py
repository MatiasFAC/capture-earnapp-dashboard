"""Manual login and storage-state capture for the dashboard."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, Optional

from dotenv import load_dotenv
from playwright.sync_api import (  # type: ignore[misc]
    BrowserContext,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


DASHBOARD_URL = "https://earnapp.com/dashboard"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
)

# Canales soportados por launch(channel=...)
_VALID_CHANNELS = {
    "chrome",
    "chrome-beta",
    "chrome-dev",
    "chrome-canary",
    "chromium",
    "msedge",
    "msedge-beta",
    "msedge-dev",
}


def _parse_bool(value: Optional[str], *, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _parse_int(value: Optional[str], *, default: int, name: str) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer (received: {value!r})") from exc


def _load_config() -> Dict[str, object]:
    load_dotenv()  # permite configuración vía .env

    base_dir = Path(__file__).resolve().parent

    state_path_env = os.getenv("STATE_PATH", "state/storage_state.json").strip()
    state_path = (base_dir / state_path_env).resolve()
    state_path.parent.mkdir(parents=True, exist_ok=True)

    profile_dir_env = os.getenv("PROFILE_DIR", "state/chrome-profile").strip()
    profile_dir = (base_dir / profile_dir_env).resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)

    user_agent = os.getenv("USER_AGENT", DEFAULT_USER_AGENT).strip() or DEFAULT_USER_AGENT

    channel = os.getenv("CHANNEL", "chrome").strip().lower() or "chrome"
    if channel not in _VALID_CHANNELS:
        print(
            f"Channel '{channel}' is not supported. Defaulting to 'chromium'.",
            file=sys.stderr,
        )
        channel = "chromium"

    nav_timeout_ms = _parse_int(
        os.getenv("NAV_TIMEOUT_MS"),
        default=30000,
        name="NAV_TIMEOUT_MS",
    )

    wait_selector = os.getenv("WAIT_FOR_SELECTOR")
    if wait_selector is not None:
        wait_selector = wait_selector.strip() or None

    try:
        # HEADLESS se ignora y se fuerza a False, pero validamos el formato.
        _ = _parse_bool(os.getenv("HEADLESS"), default=True)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)

    return {
        "state_path": state_path,
        "profile_dir": profile_dir,
        "user_agent": user_agent,
        "channel": channel,
        "nav_timeout_ms": nav_timeout_ms,
        "wait_selector": wait_selector,
    }


def _launch_persistent_context(
    playwright: Playwright,
    *,
    channel: str,
    user_agent: str,
    profile_dir: Path,
) -> BrowserContext:
    launch_kwargs = {
        "headless": False,
        "user_agent": user_agent,
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    if channel != "chromium":
        launch_kwargs["channel"] = channel
    try:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            **launch_kwargs,
        )
    except Exception as exc:  # pragma: no cover - feedback directo al usuario
        print(f"Failed to launch persistent browser ({channel}): {exc}", file=sys.stderr)
        sys.exit(1)
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    return context


def main() -> None:
    try:
        config = _load_config()
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Error loading configuration: {exc}", file=sys.stderr)
        sys.exit(2)

    state_path: Path = config["state_path"]  # type: ignore[assignment]
    profile_dir: Path = config["profile_dir"]  # type: ignore[assignment]
    user_agent: str = config["user_agent"]  # type: ignore[assignment]
    channel: str = config["channel"]  # type: ignore[assignment]
    nav_timeout_ms: int = config["nav_timeout_ms"]  # type: ignore[assignment]
    wait_selector: Optional[str] = config["wait_selector"]  # type: ignore[assignment]

    print("Launching Playwright for manual login...")
    with sync_playwright() as playwright:
        context = _launch_persistent_context(
            playwright,
            channel=channel,
            user_agent=user_agent,
            profile_dir=profile_dir,
        )
        page = context.pages[0] if context.pages else context.new_page()

        print(f"Opening {DASHBOARD_URL}")
        try:
            page.goto(
                DASHBOARD_URL,
                wait_until="domcontentloaded",
                timeout=nav_timeout_ms,
            )
        except PlaywrightTimeoutError:
            print(
                "Warning: navigation exceeded NAV_TIMEOUT_MS, but the window stays open "
                "so you can finish the login.",
                file=sys.stderr,
            )

        if wait_selector:
            try:
                page.wait_for_selector(wait_selector, timeout=nav_timeout_ms)
            except PlaywrightTimeoutError:
                print(
                    f"The selector {wait_selector!r} did not appear before the timeout.",
                    file=sys.stderr,
                )

        print(
            "\nComplete the login in the browser window. "
            "Return to this terminal once the dashboard is loaded."
        )
        try:
            input("Press ENTER to save the storage state and close the browser...")
        except KeyboardInterrupt:
            print("\nProcess interrupted by the user. Storage state was not saved.")
            context.close()
            sys.exit(130)

        try:
            context.storage_state(path=str(state_path))
        except Exception as exc:
            print(f"Failed to write storage state to {state_path}: {exc}", file=sys.stderr)
            context.close()
            sys.exit(1)
        else:
            print(f"Storage state saved at {state_path}")
        finally:
            context.close()

    print("Done. The file can now be reused by capture_dashboard.py.")


if __name__ == "__main__":
    main()
