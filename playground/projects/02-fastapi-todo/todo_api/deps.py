# 校验调用方有没有带对接口密钥。密钥不对就拒绝，不让请求进入具体的待办操作。
# 比较时用常数时间比较，避免攻击者靠响应快慢一点点猜出密钥。
# auto_error=False：没带头时我们自己返回中文说明，而不是用框架默认的英文错误。
# 密钥来自配置，不写在这个文件里，本地和部署可以用不同的值。
"""Authentication dependencies."""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from todo_api.config import Settings, get_settings

# 客户端把密钥放在请求头 X-API-Key 里。auto_error=False 表示缺失时得到 None，而不是立刻 403。
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


# 每个需要保护的接口都会依赖这个函数。返回 None 表示通过，失败则直接抛 401。
# compare_digest 要求两边都是字符串；缺失的头先被判掉，不会拿 None 去比较。
def require_api_key(
    supplied_key: Annotated[str | None, Security(api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    if supplied_key is None or not secrets.compare_digest(supplied_key, settings.app_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或缺失的 API Key",
        )
