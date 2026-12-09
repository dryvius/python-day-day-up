# 统一配置命令行日志：加了 -v 才显示扫描过程，平时只在出问题时出声。
# 单独做成函数，是为了正式运行和测试共用同一套格式，而不是在 main 里随手配置。
# force=True 会清掉已经存在的日志配置，避免测试反复调用时同一条日志打两遍。
# 格式只留级别和消息，因为这是给人在终端看的，不需要时间戳和代码路径。
"""Logging configuration shared by CLI entry points."""

import logging


# 详细模式用 INFO，能看到“正在扫描哪个路径”；否则只保留 WARNING 及以上。
# 进度放在 INFO、失败放在 ERROR，默认输出才不会被过程信息淹没。
def configure_logging(verbose: bool) -> None:
    """Configure predictable command-line logging."""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
        force=True,
    )
