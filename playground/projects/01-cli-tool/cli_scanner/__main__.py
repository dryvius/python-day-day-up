# 有了这个文件，才能用 python -m cli_scanner 启动，而不必写 python -m cli_scanner.cli。
# Python 的规则是：用 -m 运行一个包时，如果包里有 __main__.py，就执行它。
# 这里只把工作转给 cli.main，参数解析和扫描都不在这里再写一套。
# sys.exit 把 main 返回的数字交给操作系统，shell 才能判断这次是成功还是失败。
"""Support ``python -m cli_scanner``."""

import sys

from cli_scanner.cli import main

sys.exit(main())
