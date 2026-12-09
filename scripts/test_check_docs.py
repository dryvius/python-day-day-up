# 用一个临时小仓库证明：断链、未闭合围栏和示例里的假路径会被拒绝。
# 外部网址和代码围栏里的链接不算课程目录。

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_docs import check_root


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class CheckDocsTest(unittest.TestCase):
    def test_broken_link_fence_and_command_path_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "README.md",
                "\n".join(
                    [
                        "[章节](docs/page.md)",
                        "```",
                        "python playground/missing/demo.py",
                        "",
                    ]
                ),
            )
            _write(root, "docs/page.md", "[没有这一页](./missing.md)\n")
            errors = check_root(root)
        self.assertTrue(any("unclosed code fence" in item for item in errors))
        self.assertTrue(any("missing link target" in item for item in errors))
        self.assertTrue(any("command path does not exist" in item for item in errors))

    def test_reachable_page_and_real_command_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "playground/demo/demo.py", "print('ok')\n")
            _write(
                root,
                "README.md",
                "\n".join(
                    [
                        "[章节](docs/page.md)",
                        "```bash",
                        "python playground/demo/demo.py",
                        "```",
                        "",
                    ]
                ),
            )
            _write(
                root,
                "docs/page.md",
                "\n".join(
                    [
                        "见 [总览](../README.md)。",
                        "```python",
                        "answer = 1 + 1",
                        "```",
                        "https://example.com 不是内部链接。",
                        "",
                    ]
                ),
            )
            self.assertEqual(check_root(root), [])

    def test_later_topic_must_keep_the_published_headings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "README.md", "[专题](docs/topics/long-running-agents.md)\n")
            _write(root, "docs/topics/long-running-agents.md", "# 长任务\n\n只有标题。\n")
            errors = check_root(root)
        self.assertTrue(any("missing heading 学习目标" in item for item in errors))

    def test_code_call_and_teaching_fragment_are_not_false_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "playground/demo/demo.py", "print('ok')\n")
            _write(
                root,
                "README.md",
                "\n".join(
                    [
                        "[章节](docs/page.md)",
                        "调用写成 `registry[name](**args)`，这不是链接。",
                        "````text",
                        "```json",
                        "{}",
                        "```",
                        "````",
                        "```text",
                        "项目线：实战（docs/projects）",
                        "```",
                        "```python",
                        "def unfinished(",
                        "```",
                        "```bash",
                        "python playground/demo/demo.py",
                        "python ../../run_demo.py",
                        "```",
                        "",
                    ]
                ),
            )
            _write(root, "docs/page.md", "正文\n")
            self.assertEqual(check_root(root), [])

    def test_orphan_page_is_not_in_the_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "README.md", "没有指向练习。\n")
            _write(root, "exercises/orphan.md", "练习\n")
            errors = check_root(root)
        self.assertTrue(any("orphan.md" in item and "not linked" in item for item in errors))


if __name__ == "__main__":
    unittest.main()
