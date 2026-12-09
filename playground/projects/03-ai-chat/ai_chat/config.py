# 读取运行配置：用假模型还是真实接口、上下文多长、流式每次推多少字。
# 默认全部指向 FakeLLM，不配密钥也能把服务跑起来，避免一克隆项目就连生产接口。
# 密钥用 SecretStr 存放，打印配置对象时不会把密钥原文带出来。
# 系统提示词放在仓库的 prompts 文件里，改提示词不用改这段 Python。
"""Environment-backed application configuration."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# parents[1] 是项目根目录：本文件在 ai_chat/ 下，再往上一层才是放 prompts 的目录。
DEFAULT_SYSTEM_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "system.md"


# 启动时读入默认系统提示词，并去掉首尾空白，避免文件末尾空行被当成提示的一部分。
def load_system_prompt() -> str:
    """Load the versioned default prompt."""

    return DEFAULT_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()


# 每个字段都能被同名大写环境变量覆盖。范围限制写在 Field 上，非法配置在启动时就失败。
class Settings(BaseSettings):
    """Runtime settings with safe FakeLLM defaults."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "PythonDayDayUp AI Chat"
    llm_mode: str = "fake"
    model_name: str = "fake-chat-v1"
    # default_factory 在创建配置时才读文件，而不是在 import 这个模块时就读死。
    system_prompt: str = Field(default_factory=load_system_prompt)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=20.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    context_budget_chars: int = Field(default=4000, ge=256)
    max_history_messages: int = Field(default=12, ge=2)
    stream_chunk_chars: int = Field(default=8, ge=1, le=256)
    heartbeat_seconds: float = Field(default=15.0, gt=0)


# 整个进程共用一份配置。测试如果要换配置，应直接构造 Settings，而不是指望这里重新读环境变量。
@lru_cache
def get_settings() -> Settings:
    """Return process-wide settings."""

    return Settings()
