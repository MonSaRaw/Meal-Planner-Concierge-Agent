"""Secure secret management backed by Google Cloud Secret Manager.

Loads API keys and sensitive runtime configuration without hardcoding secrets
in source code. Uses Google Cloud Secret Manager when enabled and falls back
to environment variables for local development and CI test runs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol


class SecretBackendError(RuntimeError):
    """Raised when a required secret cannot be retrieved from any backend."""


class SecretManagerClientProtocol(Protocol):
    """Minimal protocol for Google Cloud Secret Manager client compatibility."""

    def access_secret_version(self, request: dict[str, str]): ...


@dataclass(frozen=True)
class RuntimeConfig:
    """Non-sensitive runtime configuration loaded from environment variables."""

    gcp_project_id: str
    gcp_location: str
    secret_manager_enabled: bool
    gemini_api_key_secret_name: str
    fast_model_name: str
    planning_model_name: str
    session_backend: str
    sqlite_db_path: str
    firestore_collection: str
    enable_cloud_trace: bool
    enable_cloud_dlp: bool
    log_level: str

    @classmethod
    def from_env(cls) -> RuntimeConfig:
        """Build configuration from environment variables with safe defaults."""
        return cls(
            gcp_project_id=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
            gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
            secret_manager_enabled=os.getenv("SECRET_MANAGER_ENABLED", "false").lower() == "true",
            gemini_api_key_secret_name=os.getenv("GEMINI_API_KEY_SECRET_NAME", "gemini-api-key"),
            fast_model_name=os.getenv("FAST_MODEL_NAME", "gemini-2.5-flash"),
            planning_model_name=os.getenv("PLANNING_MODEL_NAME", "gemini-2.5-pro"),
            session_backend=os.getenv("SESSION_BACKEND", "sqlite").lower(),
            sqlite_db_path=os.getenv("SQLITE_DB_PATH", "meal_planner_state.db"),
            firestore_collection=os.getenv("FIRESTORE_COLLECTION", "meal_planner_sessions"),
            enable_cloud_trace=os.getenv("ENABLE_CLOUD_TRACE", "false").lower() == "true",
            enable_cloud_dlp=os.getenv("ENABLE_CLOUD_DLP", "false").lower() == "true",
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )


class SecretProvider:
    """Retrieves secrets from Google Cloud Secret Manager or environment variables."""

    def __init__(
        self,
        config: RuntimeConfig | None = None,
        sm_client: SecretManagerClientProtocol | None = None,
    ) -> None:
        self._config = config or RuntimeConfig.from_env()
        self._sm_client = sm_client
        self._cache: dict[str, str] = {}

    def get_secret(
        self,
        secret_id: str,
        env_var: str | None = None,
        version: str = "latest",
        required: bool = True,
    ) -> str | None:
        """Fetch a secret value with in-memory caching.

        Args:
            secret_id: Secret name in Google Cloud Secret Manager.
            env_var: Optional environment variable fallback name for local runs.
            version: Secret Manager version alias or number (default: "latest").
            required: When True, raise SecretBackendError if not found.

        Returns:
            The secret string, or None when not required and absent.
        """
        cache_key = f"{secret_id}:{version}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        if self._config.secret_manager_enabled and self._config.gcp_project_id:
            value = self._fetch_from_secret_manager(secret_id=secret_id, version=version)
            if value:
                self._cache[cache_key] = value
                return value

        if env_var:
            env_value = os.getenv(env_var)
            if env_value:
                self._cache[cache_key] = env_value
                return env_value

        if required:
            raise SecretBackendError(
                f"Secret '{secret_id}' could not be resolved. Enable Google Cloud Secret Manager "
                f"(SECRET_MANAGER_ENABLED=true with GOOGLE_CLOUD_PROJECT) or set '{env_var}' "
                "in your local environment."
            )
        return None

    def get_gemini_api_key(self, required: bool = False) -> str | None:
        """Return the Gemini API key via Secret Manager or GEMINI_API_KEY env var."""
        return self.get_secret(
            secret_id=self._config.gemini_api_key_secret_name,
            env_var="GEMINI_API_KEY",
            required=required,
        )

    def _fetch_from_secret_manager(self, secret_id: str, version: str) -> str | None:
        client = self._sm_client
        if client is None:
            try:
                from google.cloud import secretmanager  # type: ignore[import-untyped]
            except ImportError as exc:
                raise SecretBackendError(
                    "google-cloud-secret-manager is not installed. "
                    "Install optional GCP extras with: uv sync --extra gcp"
                ) from exc
            client = secretmanager.SecretManagerServiceClient()
            self._sm_client = client

        resource_name = (
            f"projects/{self._config.gcp_project_id}/secrets/{secret_id}/versions/{version}"
        )
        response = client.access_secret_version(request={"name": resource_name})
        return response.payload.data.decode("utf-8").strip()


@lru_cache(maxsize=1)
def get_secret_provider() -> SecretProvider:
    """Return a process-wide cached SecretProvider instance."""
    return SecretProvider()
