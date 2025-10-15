"""Capture the EarnApp dashboard using the saved session state."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, Optional

from dotenv import load_dotenv
from playwright.sync_api import (  # type: ignore[misc]
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


DASHBOARD_URL = "https://earnapp.com/dashboard"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
)

HARD_BALANCE_SELECTOR = "/html/body/div[1]/div/div[2]/div/main/div[1]/div[4]/div[1]/div"
HARD_BALANCE_TEXT_SELECTOR = (
    "/html/body/div[1]/div/div[2]/div/main/div[1]/div[4]/div[1]/div/"
    "div[2]/div[1]/div/div[2]/div/span"
)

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

_LOGIN_URL_HINTS = (
    "accounts.google.",
    "auth",
    "login",
    "signin",
)


@dataclass
class CaptureResult:
    file: Path
    balance: str


def _info(message: str, *, verbose: bool = True) -> None:
    if verbose:
        print(message)


def _warn(message: str, *, verbose: bool = True) -> None:
    if verbose:
        print(message, file=sys.stderr)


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
        raise ValueError(f"{name} debe ser un entero (recibido: {value!r})") from exc


def _load_config() -> Dict[str, object]:
    load_dotenv()

    base_dir = Path(__file__).resolve().parent

    state_path_env = os.getenv("STATE_PATH", "state/storage_state.json").strip()
    state_path = (base_dir / state_path_env).resolve()

    output_dir_env = os.getenv("OUTPUT_DIR", "output").strip()
    output_dir = (base_dir / output_dir_env).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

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

    network_idle_wait_ms = _parse_int(
        os.getenv("NETWORK_IDLE_WAIT_MS"),
        default=15000,
        name="NETWORK_IDLE_WAIT_MS",
    )

    retain_count = _parse_int(
        os.getenv("OUTPUT_MAX_FILES"),
        default=3,
        name="OUTPUT_MAX_FILES",
    )
    if retain_count < 0:
        print("OUTPUT_MAX_FILES cannot be negative; using 0 (no cleanup).", file=sys.stderr)
        retain_count = 0

    wait_selector = os.getenv("WAIT_FOR_SELECTOR")
    if wait_selector is not None:
        wait_selector = wait_selector.strip() or None

    balance_selector = (
        os.getenv("BALANCE_SELECTOR", HARD_BALANCE_SELECTOR).strip()
        or HARD_BALANCE_SELECTOR
    )

    balance_text_selector = (
        os.getenv("BALANCE_TEXT_SELECTOR", HARD_BALANCE_TEXT_SELECTOR).strip()
        or HARD_BALANCE_TEXT_SELECTOR
    )

    headless = _parse_bool(os.getenv("HEADLESS"), default=True)

    return {
        "state_path": state_path,
        "output_dir": output_dir,
        "user_agent": user_agent,
        "channel": channel,
        "nav_timeout_ms": nav_timeout_ms,
        "network_idle_wait_ms": network_idle_wait_ms,
        "retain_count": retain_count,
        "wait_selector": wait_selector,
        "balance_selector": balance_selector,
        "balance_text_selector": balance_text_selector,
        "headless": headless,
    }


def _launch_browser(playwright: Playwright, *, channel: str, headless: bool):
    launch_kwargs = {
        "headless": headless,
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    if channel != "chromium":
        launch_kwargs["channel"] = channel
    try:
        return playwright.chromium.launch(**launch_kwargs)
    except Exception as exc:  # pragma: no cover
        print(f"Failed to launch browser ({channel}): {exc}", file=sys.stderr)
        sys.exit(1)


def _looks_like_login(url: str) -> bool:
    lowered = url.lower()
    return any(hint in lowered for hint in _LOGIN_URL_HINTS)


def _normalize_selector(selector: str) -> str:
    stripped = selector.strip()
    lowered = stripped.lower()
    if not lowered.startswith(("css=", "xpath=", "text=", "id=", "data-test-id=", "role=")):
        if stripped.startswith(("/", "(")):
            return f"xpath={stripped}"
    return stripped


def _resolve_balance_locator(page, balance_selector: Optional[str]):
    if balance_selector:
        normalized = _normalize_selector(balance_selector)
        candidate = page.locator(normalized)
        try:
            if candidate.count() > 0:
                return candidate.first, "current-balance"
        except Exception:
            print(
                f"Failed to use BALANCE_SELECTOR={balance_selector!r}; falling back to automatic mode.",
                file=sys.stderr,
            )
    fallback = page.locator("text=Current Balance").first
    try:
        if fallback.count() == 0:
            print(
                "Text 'Current Balance' was not found. Capturing the entire page instead.",
                file=sys.stderr,
            )
            return None, "dashboard"
    except Exception:
        return None, "dashboard"

    candidates = [
        "xpath=ancestor::div[contains(@class,'card') or contains(@class,'Card') or contains(@class,'tile') or contains(@class,'panel')][1]",
        "xpath=ancestor::section[contains(@class,'card') or contains(@class,'Card') or contains(@class,'tile') or contains(@class,'panel')][1]",
        "xpath=ancestor::div[1]",
        # "xpath=ancestor::section[1]",
    ]
    for selector in candidates:
        parent = fallback.locator(selector)
        try:
            if parent.count() > 0:
                return parent.first, "current-balance"
        except Exception:
            continue
    return fallback, "current-balance"


def _cleanup_old_screenshots(output_dir: Path, keep: int) -> None:
    if keep == 0:
        return
    try:
        files = sorted(
            (p for p in output_dir.glob("*.png") if p.is_file()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
    except FileNotFoundError:
        return
    except PermissionError as exc:
        print(f"Could not access {output_dir} for cleanup: {exc}", file=sys.stderr)
        return
    for old_file in files[keep:]:
        try:
            old_file.unlink()
        except Exception as exc:
            print(f"Could not delete {old_file.name}: {exc}", file=sys.stderr)


def _extract_balance_text(page, selector: str, timeout_ms: int) -> str:
    normalized = _normalize_selector(selector)
    locator = page.locator(normalized)
    try:
        text = locator.inner_text(timeout=timeout_ms)
    except PlaywrightTimeoutError:
        print(
            f"Balance selector {selector} did not respond before the timeout.",
            file=sys.stderr,
        )
        return ""
    except Exception as exc:
        print(f"Failed to read balance using {selector}: {exc}", file=sys.stderr)
        return ""
    return text.strip()


def _ensure_storage_state(state_path: Path, *, verbose: bool) -> None:
    if state_path.exists():
        return
    _warn(
        "storage_state.json was not found. Run `python capture_state.py` before continuing.",
        verbose=verbose,
    )
    raise RuntimeError("Missing storage_state.json")


def run_capture(*, head_mode: bool = False, verbose: bool = True) -> CaptureResult:
    config = _load_config()

    state_path: Path = config["state_path"]  # type: ignore[assignment]
    output_dir: Path = config["output_dir"]  # type: ignore[assignment]
    user_agent: str = config["user_agent"]  # type: ignore[assignment]
    channel: str = config["channel"]  # type: ignore[assignment]
    nav_timeout_ms: int = config["nav_timeout_ms"]  # type: ignore[assignment]
    network_idle_wait_ms: int = config["network_idle_wait_ms"]  # type: ignore[assignment]
    retain_count: int = config["retain_count"]  # type: ignore[assignment]
    wait_selector: Optional[str] = config["wait_selector"]  # type: ignore[assignment]
    balance_selector: Optional[str] = config["balance_selector"]  # type: ignore[assignment]
    balance_text_selector: str = config["balance_text_selector"]  # type: ignore[assignment]
    headless: bool = config["headless"]  # type: ignore[assignment]

    _ensure_storage_state(state_path, verbose=verbose)

    if head_mode:
        headless = False

    _info("Starting dashboard capture...", verbose=verbose)
    balance_text = ""
    screenshot_path: Optional[Path] = None

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright, channel=channel, headless=headless)
        context = browser.new_context(
            user_agent=user_agent,
            storage_state=str(state_path),
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        page = context.new_page()

        _info(f"Navigating to {DASHBOARD_URL}", verbose=verbose)
        try:
            page.goto(
                DASHBOARD_URL,
                wait_until="domcontentloaded",
                timeout=nav_timeout_ms,
            )
        except PlaywrightTimeoutError:
            _warn(
                "Warning: navigation exceeded NAV_TIMEOUT_MS.",
                verbose=verbose,
            )

        if wait_selector:
            try:
                page.wait_for_selector(wait_selector, timeout=nav_timeout_ms)
            except PlaywrightTimeoutError:
                _warn(
                    f"Selector {wait_selector!r} did not appear before the timeout.",
                    verbose=verbose,
                )

        current_url = page.url
        if _looks_like_login(current_url):
            timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            login_capture = output_dir / f"login-detected-{timestamp}.png"
            try:
                page.screenshot(path=str(login_capture), full_page=True)
            except Exception as exc:
                print(f"Failed to store login evidence in {login_capture}: {exc}", file=sys.stderr)
            finally:
                context.close()
                browser.close()
            print(
                f"Invalid session detected. Redirected to login ({current_url}). "
                f"Evidence: {login_capture.name}",
                file=sys.stderr,
            )
            sys.exit(10)

        try:
            page.wait_for_load_state("networkidle", timeout=nav_timeout_ms)
        except PlaywrightTimeoutError:
            _warn("Page never reached 'networkidle' before the timeout.", verbose=verbose)

        if network_idle_wait_ms > 0:
            page.wait_for_timeout(network_idle_wait_ms)

        target_locator, prefix = _resolve_balance_locator(page, balance_selector)

        balance_text = _extract_balance_text(
            page,
            balance_text_selector,
            nav_timeout_ms,
        )

        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        screenshot_path = output_dir / f"{prefix}-{timestamp}.png"
        try:
            if target_locator is None:
                page.screenshot(path=str(screenshot_path), full_page=True)
            else:
                target_locator.screenshot(path=str(screenshot_path))
        except Exception as exc:
            context.close()
            browser.close()
            print(f"Failed to save screenshot to {screenshot_path}: {exc}", file=sys.stderr)
            sys.exit(1)

        if head_mode:
            print(
                "Head mode enabled. Review the page before closing.\n"
                "Return to the terminal when you are ready."
            )
            try:
                input("Presiona ENTER para cerrar el navegador...")
            except KeyboardInterrupt:
                print("\nCierre solicitado por el usuario.")

        context.close()
        browser.close()

    if screenshot_path is None:
        raise RuntimeError("No screenshot was generated")

    _cleanup_old_screenshots(output_dir, retain_count)

    return CaptureResult(file=screenshot_path, balance=balance_text)


def main(argv: Optional[list[str]] = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    head_mode = len(args) > 0 and args[0].lower() == "head"

    try:
        result = run_capture(head_mode=head_mode, verbose=False)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Error inesperado al capturar el dashboard: {exc}", file=sys.stderr)
        sys.exit(1)

    print(
        json.dumps(
            {
                "file": str(result.file),
                "balance": result.balance,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
