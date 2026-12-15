"""Live OpenRouter smoke check (run manually by the user; makes at most 3 requests)."""

from __future__ import annotations

import sys
import tempfile
from dataclasses import replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.llm import (
    BudgetExceeded,
    ConfigError,
    LLMClient,
    LLMError,
    MissingKeyError,
    load_config,
    resolve_api_key,
)

CONFIG_PATH = REPO_ROOT / "base" / "llm_config.json"
REPORT_PATH = REPO_ROOT / "report.txt"


def _write_report(lines: list[str]) -> None:
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    try:
        base_config = load_config(CONFIG_PATH)
        resolve_api_key(base_config)
    except (ConfigError, MissingKeyError) as exc:
        print(f"Setup required: {exc}")
        print("See docs/SETUP_OPENROUTER.md for setup instructions.")
        return 1

    # Disable retries so this script can never exceed 3 real HTTP requests.
    live_config = replace(base_config, max_retries=0, daily_request_budget=10)
    report_lines = ["OpenRouter Live Check Report", "============================"]
    real_requests = 0

    with tempfile.TemporaryDirectory() as tmp_dir:
        temp_usage = Path(tmp_dir) / "usage.json"

        # 1) Normal tiny request.
        client = LLMClient(live_config, temp_usage)
        try:
            res1 = client.complete([{"role": "user", "content": "Reply with OK."}], max_tokens=16)
            real_requests = client.budget.used()
            report_lines.append(
                f"[PASS] 1. Normal request | model={res1.model_used} | "
                f"latency_s={res1.latency_s} | tokens={res1.prompt_tokens}/{res1.completion_tokens}/{res1.total_tokens}"
            )
        except LLMError as exc:
            real_requests = client.budget.used()
            report_lines.append(f"[FAIL] 1. Normal request | error_kind={exc.kind} | {exc}")

        # 2) Deliberately invalid first model to test fallback routing.
        fallback_models = ("invalid/nonexistent-model-for-test:free", *live_config.models)[
            : max(2, live_config.max_models_per_request)
        ]
        fb_config = replace(
            live_config,
            models=fallback_models,
            max_models_per_request=len(fallback_models),
        )
        fb_client = LLMClient(fb_config, temp_usage)
        try:
            res2 = fb_client.complete([{"role": "user", "content": "Reply with OK."}], max_tokens=16)
            real_requests = fb_client.budget.used()
            status = "PASS" if res2.fallback_used else "FAIL"
            report_lines.append(
                f"[{status}] 2. Fallback request | fallback_used={res2.fallback_used} | "
                f"model={res2.model_used} | latency_s={res2.latency_s} | "
                f"tokens={res2.prompt_tokens}/{res2.completion_tokens}/{res2.total_tokens}"
            )
        except LLMError as exc:
            real_requests = fb_client.budget.used()
            report_lines.append(
                f"[FAIL] 2. Fallback request (OpenRouter rejected instead of falling back) | "
                f"error_kind={exc.kind} | {exc}"
            )

        # 3) Third request + budget counter verification + zero-network BudgetExceeded check.
        before_third = client.budget.used()
        try:
            res3 = client.complete([{"role": "user", "content": "Reply with OK."}], max_tokens=16)
            real_requests = client.budget.used()
            count_ok = real_requests == before_third + 1
            status = "PASS" if count_ok else "FAIL"
            report_lines.append(
                f"[{status}] 3. Budget count check | used={real_requests} | "
                f"model={res3.model_used} | latency_s={res3.latency_s} | "
                f"tokens={res3.prompt_tokens}/{res3.completion_tokens}/{res3.total_tokens}"
            )
        except LLMError as exc:
            real_requests = client.budget.used()
            report_lines.append(f"[FAIL] 3. Budget count check | error_kind={exc.kind} | used={real_requests}")

        # Zero-network check: limit == used count must raise BudgetExceeded.
        capped_config = replace(live_config, daily_request_budget=real_requests)
        capped_client = LLMClient(capped_config, temp_usage)
        try:
            capped_client.complete([{"role": "user", "content": "Should be blocked."}], max_tokens=8)
            report_lines.append("[FAIL] 4. Zero-network BudgetExceeded check | did not raise")
        except BudgetExceeded:
            report_lines.append(
                f"[PASS] 4. Zero-network BudgetExceeded check | raised at limit={real_requests}"
            )

    report_lines.append(f"Total real requests made: {real_requests}")
    _write_report(report_lines)
    print(f"Wrote {REPORT_PATH.name} (total real requests: {real_requests}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
