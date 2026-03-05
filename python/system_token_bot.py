#!/usr/bin/env python3
"""
System Token Bot (Python)

Polls free/public data sources and publishes normalized payloads to kv.* system keys
using the existing /api/store endpoint.

Usage:
    export KV_BOT_AUTH_TOKEN=<jwt-or-api-token>
    python system_token_bot.py --config system_token_config.example.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import signal
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests
import yaml

from system_token_providers import PROVIDERS, ProviderError


@dataclass
class JobConfig:
    key: str
    provider: str
    interval_seconds: int
    params: Dict[str, Any] = field(default_factory=dict)
    max_publish_seconds: Optional[int] = None


@dataclass
class JobState:
    config: JobConfig
    next_run_at: float
    last_hash: Optional[str] = None
    last_publish_at: Optional[float] = None
    failures: int = 0


class SystemTokenBot:
    def __init__(self, config: Dict[str, Any], config_path: Optional[str] = None):
        self.base_url = "https://key-value.co"
        self.timeout = 20
        self.user_agent = "keyvalue-system-token-bot/0.1"
        self.auth_token = ""
        self.auth_token_env = "KV_BOT_AUTH_TOKEN"
        self.dry_run = False
        self.reload_check_seconds = 5.0

        self.jobs: List[JobState] = []
        self.stopping = False

        self.config_path = config_path
        self.config_mtime = self._read_config_mtime(config_path) if config_path else None
        self._last_reload_check = 0.0

        self._apply_config(config, preserve_state=False)

    @staticmethod
    def _read_config_mtime(path: Optional[str]) -> Optional[float]:
        if not path:
            return None
        try:
            return os.path.getmtime(path)
        except OSError:
            return None

    def _parse_job(self, raw: Dict[str, Any]) -> JobConfig:
        key = str(raw.get("key", "")).strip().lower()
        provider = str(raw.get("provider", "")).strip()
        interval = int(raw.get("interval_seconds", 0))
        params = raw.get("params") if isinstance(raw.get("params"), dict) else {}

        if not key:
            raise ValueError("job.key is required")
        if not provider:
            raise ValueError(f"job.provider is required for key={key}")
        if provider not in PROVIDERS:
            raise ValueError(f"unsupported provider '{provider}' for key={key}")
        if interval < 60:
            raise ValueError(f"interval_seconds must be >= 60 for key={key}")

        max_publish = raw.get("max_publish_seconds")
        max_publish_seconds = int(max_publish) if max_publish is not None else interval * 4

        return JobConfig(
            key=key,
            provider=provider,
            interval_seconds=interval,
            params=params,
            max_publish_seconds=max_publish_seconds,
        )

    def _apply_config(self, config: Dict[str, Any], preserve_state: bool) -> None:
        api_cfg = config.get("api", {})
        base_url = str(api_cfg.get("base_url", "https://key-value.co")).rstrip("/")
        timeout = int(api_cfg.get("timeout_seconds", 20))
        user_agent = str(config.get("user_agent", "keyvalue-system-token-bot/0.1"))
        auth_env = str(api_cfg.get("auth_token_env", "KV_BOT_AUTH_TOKEN"))
        auth_token = os.environ.get(auth_env, "").strip()
        dry_run = bool(config.get("dry_run", False))

        reload_check_raw = config.get("reload_check_seconds", 5)
        try:
            reload_check_seconds = max(1.0, float(reload_check_raw))
        except (TypeError, ValueError):
            reload_check_seconds = 5.0

        jobs_cfg = config.get("jobs")
        if not isinstance(jobs_cfg, list) or not jobs_cfg:
            raise ValueError("config.jobs must be a non-empty list")

        now = time.time()
        previous_states = {state.config.key: state for state in self.jobs} if preserve_state else {}

        seen_keys: set[str] = set()
        changed_keys: List[str] = []
        new_jobs: List[JobState] = []

        for item in jobs_cfg:
            job = self._parse_job(item)

            if job.key in seen_keys:
                raise ValueError(f"duplicate job.key '{job.key}' in config")
            seen_keys.add(job.key)

            previous = previous_states.get(job.key)
            if previous and previous.config == job:
                new_jobs.append(
                    JobState(
                        config=job,
                        next_run_at=previous.next_run_at,
                        last_hash=previous.last_hash,
                        last_publish_at=previous.last_publish_at,
                        failures=previous.failures,
                    )
                )
                continue

            if previous:
                changed_keys.append(job.key)

            new_jobs.append(JobState(config=job, next_run_at=now + random.uniform(0, 2)))

        self.base_url = base_url
        self.timeout = timeout
        self.user_agent = user_agent
        self.auth_token_env = auth_env
        self.auth_token = auth_token
        self.dry_run = dry_run
        self.reload_check_seconds = reload_check_seconds
        self.jobs = new_jobs

        if preserve_state:
            previous_keys = set(previous_states.keys())
            added_keys = sorted(seen_keys - previous_keys)
            removed_keys = sorted(previous_keys - seen_keys)

            if added_keys or changed_keys or removed_keys:
                logging.info(
                    "applied config update jobs=%d added=%d changed=%d removed=%d",
                    len(self.jobs),
                    len(added_keys),
                    len(changed_keys),
                    len(removed_keys),
                )
                if added_keys:
                    logging.info("added jobs: %s", ", ".join(added_keys))
                if changed_keys:
                    logging.info("changed jobs: %s", ", ".join(sorted(changed_keys)))
                if removed_keys:
                    logging.info("removed jobs: %s", ", ".join(removed_keys))

    def _maybe_reload_config(self, force: bool = False) -> None:
        if not self.config_path:
            return

        now = time.time()
        if not force and now - self._last_reload_check < self.reload_check_seconds:
            return
        self._last_reload_check = now

        mtime = self._read_config_mtime(self.config_path)
        if mtime is None:
            logging.warning("config file not found: %s", self.config_path)
            return

        if self.config_mtime is not None and mtime <= self.config_mtime:
            return

        logging.info("config change detected, reloading: %s", self.config_path)
        try:
            new_config = load_config(self.config_path)
            self._apply_config(new_config, preserve_state=True)
        except Exception as exc:  # pylint: disable=broad-except
            logging.exception("failed to reload config=%s error=%s", self.config_path, exc)
        finally:
            # Mark this revision as processed so we do not spam retries.
            self.config_mtime = mtime

    def _headers(self, key: str) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-KV-Token": key,
            "User-Agent": self.user_agent,
        }
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    @staticmethod
    def _fingerprint(payload: Dict[str, Any]) -> str:
        normalized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def _publish(self, key: str, payload: Dict[str, Any]) -> None:
        if self.dry_run:
            logging.info("[DRY RUN] %s <- %s", key, json.dumps(payload)[:220])
            return

        response = requests.post(
            f"{self.base_url}/api/store",
            headers=self._headers(key),
            json={"data": payload},
            timeout=self.timeout,
        )

        if not response.ok:
            body = response.text[:400]
            raise RuntimeError(f"store failed ({response.status_code}): {body}")

    def _run_job_once(self, state: JobState) -> None:
        cfg = state.config
        provider_fn = PROVIDERS[cfg.provider]

        source_payload = provider_fn(cfg.params, timeout=self.timeout)
        payload = {
            **source_payload,
            "system_key": cfg.key,
            "bot": {
                "name": "system_token_bot",
                "provider": cfg.provider,
                "fetched_at": self._utc_now_iso(),
            },
        }

        new_hash = self._fingerprint(payload)
        now = time.time()

        is_changed = state.last_hash != new_hash
        is_due = (
            state.last_publish_at is None
            or cfg.max_publish_seconds is None
            or now - state.last_publish_at >= cfg.max_publish_seconds
        )

        if is_changed or is_due:
            self._publish(cfg.key, payload)
            state.last_hash = new_hash
            state.last_publish_at = now
            logging.info("published key=%s provider=%s", cfg.key, cfg.provider)
        else:
            logging.info("skip unchanged key=%s provider=%s", cfg.key, cfg.provider)

        state.failures = 0
        jitter = random.uniform(0, min(10, cfg.interval_seconds * 0.05))
        state.next_run_at = now + cfg.interval_seconds + jitter

    def run_forever(self) -> None:
        logging.info("starting system token bot with %d jobs", len(self.jobs))

        while not self.stopping:
            self._maybe_reload_config()

            now = time.time()
            due_jobs = [job for job in self.jobs if job.next_run_at <= now]

            if not due_jobs:
                next_run = min(job.next_run_at for job in self.jobs)
                sleep_for = max(0.2, min(2.0, next_run - now))
                time.sleep(sleep_for)
                continue

            for state in due_jobs:
                if self.stopping:
                    break

                try:
                    self._run_job_once(state)
                except ProviderError as exc:
                    state.failures += 1
                    backoff = min(state.config.interval_seconds, 30 * state.failures)
                    state.next_run_at = time.time() + backoff
                    logging.warning(
                        "provider error key=%s provider=%s error=%s",
                        state.config.key,
                        state.config.provider,
                        exc,
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    state.failures += 1
                    backoff = min(state.config.interval_seconds, 45 * state.failures)
                    state.next_run_at = time.time() + backoff
                    logging.exception(
                        "job failed key=%s provider=%s error=%s",
                        state.config.key,
                        state.config.provider,
                        exc,
                    )

        logging.info("system token bot stopped")


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def main() -> int:
    parser = argparse.ArgumentParser(description="System token bot (free data sources)")
    parser.add_argument(
        "--config",
        default="system_token_config.example.yaml",
        help="Path to YAML config (default: system_token_config.example.yaml)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(message)s",
    )

    config = load_config(args.config)
    bot = SystemTokenBot(config, config_path=args.config)

    def _stop(*_: Any) -> None:
        bot.stopping = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    bot.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
