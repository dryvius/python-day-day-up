# 从环境变量和 .env 读取运行配置：应用名、接口密钥、数据库地址。
# 代码里不写死生产环境的密钥和数据库，换机器时只改变量，不改 Python 文件。
# 默认值能让本地直接跑起来；密钥有最短长度，避免不小心配成空字符串。
# get_settings 会缓存结果，同一次进程里不用反复解析环境变量。
"""Environment-backed application settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# 字段名对应的环境变量是大写，例如 database_url 会读 DATABASE_URL。
# extra="ignore" 表示 .env 里多出来的无关变量直接跳过，不因此启动失败。
class Settings(BaseSettings):
    app_name: str = "Todo API"
    app_api_key: str = Field(default="development-only-key", min_length=8)
    database_url: str = "sqlite:///./todo.db"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


# 缓存起来：配置在进程启动后不变，每个请求再读一遍 .env 没有意义。
@lru_cache
def get_settings() -> Settings:
    return Settings()
