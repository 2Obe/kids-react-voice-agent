"""Strict application configuration; all paths are relative to the YAML file."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"
VOICES = {"Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede",
          "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba",
          "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
          "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
          "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"}


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)


class Agent(Section):
    name: str = Field(min_length=1, max_length=50)
    language: Literal["de"]
    target_age_min: int = Field(ge=5, le=17)
    target_age_max: int = Field(ge=5, le=17)
    system_prompt_path: str


class Google(Section):
    provider: Literal["google"]
    api: Literal["gemini_live"]
    model: Literal[MODEL]
    voice: str
    api_key_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")


class Audio(Section):
    input_device: str | int
    output_device: str | int
    input_sample_rate: Literal[16000]
    output_sample_rate: Literal[24000]
    channels: Literal[1]
    output_volume: Probability
    echo_cancellation: Literal["hardware", "none"]
    hardware_aec_verified: bool
    latency_seconds: Annotated[float, Field(ge=0.02, le=1, allow_inf_nan=False)] = 0.1
    max_playback_buffer_seconds: Annotated[float, Field(ge=5, le=300, allow_inf_nan=False)] = 60.0


class Activation(Section):
    mode: Literal["wake_word", "automatic"]
    wake_word: str = Field(min_length=3, max_length=80)
    wake_word_engine: Literal["vosk"]
    wake_word_sensitivity: Probability
    wake_word_model_path: str
    activation_cooldown_seconds: Nonnegative


class Conversation(Section):
    automatic_greeting: bool
    allow_interruptions: bool
    voice_termination_enabled: Literal[True]
    max_session_minutes: Positive
    inactivity_timeout_seconds: Positive
    max_daily_minutes: Positive


class Termination(Section):
    local_stop_detection_enabled: bool
    local_stop_confidence: Probability
    farewell_message_enabled: bool
    farewell_audio_path: str


class StatusLED(Section):
    enabled: bool
    gpio_pin: int = Field(ge=0, le=27)


class Budget(Section):
    enabled: bool
    currency: Literal["USD"]
    daily_limit: Positive
    monthly_limit: Positive
    timezone: str
    enforce_usage_limits: bool
    stop_on_unknown_usage: Literal[True]
    pricing_path: str
    reporting_reserve_usd: Positive
    usage_report_timeout_seconds: Positive


class Privacy(Section):
    save_audio: Literal[False]
    save_transcripts: Literal[False]
    persistent_memory: Literal[False]
    child_mode_enabled: bool
    adult_testing_enabled: bool
    adult_terms_verified: bool
    paid_service_verified: bool
    provider_authorization_verified: bool
    provider_authorization_reference: str
    data_retention_verified: bool
    parental_approval_verified: bool
    legal_review_verified: bool


class Safety(Section):
    require_provider_authorization: Literal[True]
    require_verified_privacy_configuration: Literal[True]
    require_parental_approval: Literal[True]
    external_tools_enabled: Literal[False]
    web_access_enabled: Literal[False]
    purchases_enabled: Literal[False]
    personal_data_collection_enabled: Literal[False]


class Network(Section):
    reconnect_enabled: bool
    reconnect_initial_delay_seconds: Positive
    reconnect_max_delay_seconds: Positive
    connection_timeout_seconds: Positive


class Logging(Section):
    level: Literal["INFO", "WARNING", "ERROR"]
    log_conversation_content: Literal[False]
    log_audio: Literal[False]
    log_api_usage: bool


class Administration(Section):
    control_path: str
    usage_path: str


class Config(Section):
    agent: Agent
    google: Google
    audio: Audio
    activation: Activation
    conversation: Conversation
    termination: Termination
    status_led: StatusLED
    budget: Budget
    privacy: Privacy
    safety: Safety
    network: Network
    logging: Logging
    administration: Administration
    base_dir: Path = Field(default_factory=Path.cwd, exclude=True)

    @model_validator(mode="after")
    def consistent(self):
        if self.agent.target_age_min > self.agent.target_age_max:
            raise ValueError("Invalid target age range")
        if self.google.voice not in VOICES:
            raise ValueError("Unsupported Gemini voice")
        if len(re.findall(r"\w+", self.activation.wake_word)) < 2:
            raise ValueError("Use a wake phrase of at least two words")
        if self.network.reconnect_max_delay_seconds < self.network.reconnect_initial_delay_seconds:
            raise ValueError("Reconnect maximum must be >= initial delay")
        if self.budget.reporting_reserve_usd >= min(self.budget.daily_limit, self.budget.monthly_limit):
            raise ValueError("Reporting reserve must be smaller than both budgets")
        if self.privacy.child_mode_enabled and self.privacy.adult_testing_enabled:
            raise ValueError("Select child deployment or adult testing, never both")
        ZoneInfo(self.budget.timezone)
        return self

    def path(self, value: str) -> Path:
        return (self.base_dir / value).resolve()

    def prompt(self) -> str:
        text = self.path(self.agent.system_prompt_path).read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError("System prompt is empty")
        return text


class Pricing(Section):
    model: Literal[MODEL]
    currency: Literal["USD"]
    effective_on: str
    verified_on: str
    source: str
    input_text: str
    input_audio: str
    output_text: str
    output_audio: str

    @model_validator(mode="after")
    def rates_valid(self):
        date.fromisoformat(self.effective_on)
        date.fromisoformat(self.verified_on)
        if not self.source.startswith("https://ai.google.dev/"):
            raise ValueError("Pricing requires an official Google source")
        for key in ("input_text", "input_audio", "output_text", "output_audio"):
            rate = Decimal(getattr(self, key))
            if not rate.is_finite() or rate <= 0:
                raise ValueError("Pricing rates must be finite and positive")
        return self

    def rate(self, key: str) -> Decimal:
        return Decimal(getattr(self, key)) / Decimal(1_000_000)


def load_config(path: str | Path) -> Config:
    path = Path(path).resolve()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Configuration must be a mapping")
    config = Config.model_validate({**data, "base_dir": path.parent})
    config.prompt()
    load_pricing(config)
    if config.termination.farewell_message_enabled:
        import wave
        with wave.open(str(config.path(config.termination.farewell_audio_path)), "rb") as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 24000):
                raise ValueError("Farewell must be mono PCM16 WAV at 24000 Hz")
            if audio.getnframes() / 24000 > 5:
                raise ValueError("Farewell must be at most five seconds")
    return config


def load_pricing(config: Config) -> Pricing:
    return Pricing.model_validate(yaml.safe_load(
        config.path(config.budget.pricing_path).read_text(encoding="utf-8")))
