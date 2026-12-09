# cli_scanner 这个包负责统计某个文件或目录里，文本有多少行、其中多少是空行。
# 别人把它当库用时，只需要 ScanResult 和 scan_path，不必知道命令行怎么解析。
# __all__ 写明“from cli_scanner import * 时应该导出什么”，也标出这个包的公开入口。
# 跳过哪些目录、认哪些扩展名，都定义在 scanner.py，这个文件不重复那些规则。
"""Installable directory scanner."""

from cli_scanner.scanner import ScanResult, scan_path

__all__ = ["ScanResult", "scan_path"]
