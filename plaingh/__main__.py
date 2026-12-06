"""Allow ``python -m plaingh``."""

import sys


def _run() -> int:
    try:
        from .cli import force_utf8_streams, main
    except ImportError as exc:                     # pragma: no cover - env problem
        sys.stderr.write(
            "无法导入 plaingh：%s\n\n"
            "最常见的原因是：当前目录下有一个叫 plaingh 的文件夹（通常是仓库本身），\n"
            "Python 把它当成了包。解决办法二选一：\n"
            "  1) 进入该文件夹再运行：cd plaingh  然后 python -m plaingh ...\n"
            "  2) 从别处运行，或先执行 pip install -e .\n" % exc)
        return 1
    force_utf8_streams()
    return main()


if __name__ == "__main__":
    raise SystemExit(_run())
