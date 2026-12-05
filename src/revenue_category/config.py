"""运行配置：凭据位全部来自环境变量，零硬编码密钥。

spec.md §12 与 task.json id 9 要求：

- 三形态取数、出站写回、模型网关的凭据都走环境变量；
- 配置对象是唯一的取值面，业务模块不直接读 ``os.environ``；
- 缺失凭据时**点名缺哪个**，不静默用默认值连一个错地址。

字段名与 ``.env.example`` 一一对应。``extra="ignore"`` 让院内机器多设的环境变量
不干扰启动；``env_file`` 只在本地开发时读 ``.env``，生产由计划任务注入环境变量。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

#: 凭据位清单（供 doctor 自检与 .env.example 校验；HIS_DB_* 视为一组）
CREDENTIAL_KEYS: tuple[str, ...] = (
    "FINANCE_BASE_URL",
    "FINANCE_API_TOKEN",
    "HIS_DB_HOST",
    "HIS_DB_NAME",
    "HIS_DB_USER",
    "HIS_DB_PASSWORD",
    "HIS_INTEGRATION_BASE_URL",
    "HIS_API_TOKEN",
    "MODEL_BASE_URL",
    "MODEL_API_KEY",
    "MODEL_NAME",
)


class Settings(BaseSettings):
    """从环境变量读取的运行配置。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # 出站写回院内财务系统
    finance_base_url: str = ""
    finance_api_token: str = ""

    # 取数形态一：数据库视图 / 只读 SQL
    his_db_dsn: str = ""
    his_db_host: str = ""
    his_db_port: int = 3306
    his_db_name: str = ""
    his_db_user: str = ""
    his_db_password: str = ""
    his_db_view: str = "v_his_revenue_detail"

    # 取数形态三：正式接口 / 前置机
    his_integration_base_url: str = ""
    his_api_token: str = ""

    # 模型网关（单一 OpenAI-compatible 端点）
    model_base_url: str = ""
    model_api_key: str = ""
    model_name: str = ""
    model_timeout: float = Field(default=30.0, gt=0)
    model_max_retries: int = Field(default=2, ge=0, le=5)

    # 业务参数
    default_period: str = ""
    batch_size: int = Field(default=500, gt=0)

    def missing_for(self, *groups: str) -> list[str]:
        """返回指定凭据组中缺失的键名（点名，不静默）。

        组名：``finance`` / ``his_db`` / ``his_api`` / ``model``。
        """
        wanted: list[str] = []
        for group in groups:
            if group == "finance":
                wanted += ["FINANCE_BASE_URL", "FINANCE_API_TOKEN"]
            elif group == "his_db":
                wanted += ["HIS_DB_HOST", "HIS_DB_NAME", "HIS_DB_USER", "HIS_DB_PASSWORD"]
            elif group == "his_api":
                wanted += ["HIS_INTEGRATION_BASE_URL", "HIS_API_TOKEN"]
            elif group == "model":
                wanted += ["MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_NAME"]
        field_by_key = {
            "FINANCE_BASE_URL": self.finance_base_url,
            "FINANCE_API_TOKEN": self.finance_api_token,
            "HIS_DB_HOST": self.his_db_host,
            "HIS_DB_NAME": self.his_db_name,
            "HIS_DB_USER": self.his_db_user,
            "HIS_DB_PASSWORD": self.his_db_password,
            "HIS_INTEGRATION_BASE_URL": self.his_integration_base_url,
            "HIS_API_TOKEN": self.his_api_token,
            "MODEL_BASE_URL": self.model_base_url,
            "MODEL_API_KEY": self.model_api_key,
            "MODEL_NAME": self.model_name,
        }
        return [key for key in wanted if not field_by_key.get(key)]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例配置。测试用 ``get_settings.cache_clear()`` 复位。"""
    return Settings()


__all__ = ["CREDENTIAL_KEYS", "Settings", "get_settings"]
