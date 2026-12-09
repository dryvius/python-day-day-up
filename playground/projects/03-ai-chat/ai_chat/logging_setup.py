# 配置本项目的日志，并在写出之前把常见的密钥样子替换掉。
# 模型请求头里会有 Bearer 密钥，一旦被异常或调试日志带出来，就不能原样落盘。
# 只给名为 ai_chat 的 logger 加一个处理器，避免改到整个 Python 进程的日志配置。
# 重复调用时如果处理器已经在了，就直接返回，防止同一条日志打印两遍。
"""Logging configuration with conservative secret redaction."""

import logging
import re

# 匹配 sk- 开头的密钥，以及 Authorization 里 Bearer 后面的整段内容。
SECRET_PATTERN = re.compile(r"(?:sk-[A-Za-z0-9_-]{6,}|Bearer\s+\S+)")


# 日志过滤器：不丢掉这条日志，只把其中的密钥换成固定占位符。
class SecretRedactionFilter(logging.Filter):
    """Redact common provider credentials from rendered log messages."""

    # 返回 True 表示这条日志仍然要输出。先格式化再替换，才能覆盖 %s 里代入的密钥。
    def filter(self, record: logging.LogRecord) -> bool:
        rendered = record.getMessage()
        record.msg = SECRET_PATTERN.sub("[REDACTED]", rendered)
        # 参数已经拼进 msg 了，必须清空，否则日志系统会再格式化一次，百分号还可能报错。
        record.args = ()
        return True


# 装好一条写到标准错误的日志通道，并阻止消息再冒泡到根日志器，避免重复输出。
def configure_logging() -> None:
    """Install one redacting handler on the project logger."""

    logger = logging.getLogger("ai_chat")
    # 已经配置过就保持现状。测试或重复导入不应该叠加多个相同的处理器。
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.addFilter(SecretRedactionFilter())
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
