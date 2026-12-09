# 这个文件是命令行的前台：读你在终端里敲的参数，调用扫描器，再把结果打印出来。
# 真正数行数的逻辑在 scanner.py。这里不重写一遍，避免“命令行”和“当库用”各算各的。
# 退出码分成成功、参数用错、扫描失败三种，别的脚本才能根据退出码决定要不要继续。
# 给人看的纯文本和给程序读的 JSON 共用同一次扫描结果，所以两种输出不会对不上。
"""Argparse command-line adapter for the scanner."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence

from cli_scanner.logging_setup import configure_logging
from cli_scanner.scanner import DEFAULT_EXTENSIONS, ScanError, scan_path

LOGGER = logging.getLogger(__name__)
EXIT_SUCCESS = 0
EXIT_USAGE_ERROR = 2
EXIT_SCAN_ERROR = 3


# 声明这个命令接受哪些参数：路径必填，扩展名、JSON、详细日志都是可选项。
# 默认扩展名直接拿扫描器的常量，免得以后 CLI 和库的默认值各改各的。
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="docscan", description="统计文本文件行数与空行数")
    parser.add_argument("path", help="要扫描的文件或目录")
    parser.add_argument(
        "--ext",
        default=",".join(sorted(DEFAULT_EXTENSIONS)),
        help="逗号分隔的扩展名，默认：md,py",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("-v", "--verbose", action="store_true", help="显示扫描日志")
    return parser


# 把 "--ext md, .PY, ," 收成小写、不带点的扩展名集合。空片段直接丢掉。
# 用户可能多打逗号或空格；收完仍是空集，就说明这个参数其实没给有效扩展名。
def _parse_extensions(raw_extensions: str) -> set[str]:
    extensions = {
        extension.strip().removeprefix(".")
        for extension in raw_extensions.split(",")
        if extension.strip().removeprefix(".")
    }
    if not extensions:
        raise ValueError("至少需要一个有效扩展名")
    return extensions


# 把同一份统计排成终端里一行一行的文字。JSON 模式不走这里。
# 结果字典的值类型标成了 object，所以先确认是字典再取字段，避免键不存在时乱报错。
def _render_text(result: dict[str, object]) -> str:
    lines = [
        f"路径: {result['path']}",
        f"文件: {result['files']}",
        f"总行数: {result['lines']}",
        f"空行数: {result['blank_lines']}",
        "按扩展名:",
    ]
    extension_stats = result["by_extension"]
    if isinstance(extension_stats, dict):
        for extension, stats in extension_stats.items():
            if isinstance(stats, dict):
                lines.append(
                    f"  .{extension}: {stats['files']} 文件, "
                    f"{stats['lines']} 行, {stats['blank_lines']} 空行"
                )
    return "\n".join(lines)


# 程序入口：解析参数、扫描、按选择的格式输出，并用退出码告诉调用方发生了什么。
# argv 可以外部传入，测试就不用改真正的命令行；不传时 argparse 自己去读终端参数。
def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)

    try:
        extensions = _parse_extensions(args.ext)
        LOGGER.info("扫描 %s，扩展名：%s", args.path, ", ".join(sorted(extensions)))
        result = scan_path(args.path, extensions).to_dict()
    except ValueError as error:
        # parser.error 会自己打印用法并退出进程；下面的 return 正常情况走不到。
        parser.error(str(error))
        return EXIT_USAGE_ERROR
    except (ScanError, OSError, UnicodeError) as error:
        # 路径不存在、磁盘读失败、文件不是 UTF-8，都算扫描失败，不是参数写法错了。
        LOGGER.error("%s", error)
        return EXIT_SCAN_ERROR

    # --json 给程序接着处理；否则打印给人看的多行文本。ensure_ascii=False 让中文保持原样。
    output = json.dumps(result, ensure_ascii=False, indent=2) if args.json else _render_text(result)
    print(output)
    return EXIT_SUCCESS


# 用 python cli.py 直接跑这个文件时，把 main 的返回值变成进程退出码。
if __name__ == "__main__":
    sys.exit(main())
