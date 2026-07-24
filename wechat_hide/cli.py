from __future__ import annotations

import argparse
import platform
import sys


def _require_macos() -> None:
    if platform.system() != "Darwin":
        raise RuntimeError("当前版本仅支持 macOS。")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wechat-hide",
        description="macOS：摄像头检测到仅本人时放行微信；出现其他人脸时锁定微信。",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="打开图形界面（默认，独立窗口）")
    p_gui.add_argument(
        "--browser",
        action="store_true",
        help="用系统浏览器打开（关闭浏览器不会退出，需 Ctrl+C）",
    )

    p_enroll = sub.add_parser("enroll", help="录入本人人脸（命令行）")
    p_enroll.add_argument("--samples", type=int, default=12, help="采集样本数量")
    p_enroll.add_argument("--camera", type=int, default=None, help="摄像头索引")
    p_enroll.add_argument("--no-preview", action="store_true", help="不显示预览窗口")

    p_run = sub.add_parser("run", help="启动人脸守护（命令行）")
    p_run.add_argument("--camera", type=int, default=None, help="摄像头索引")
    p_run.add_argument("--threshold", type=float, default=None, help="人脸相似度阈值")
    p_run.add_argument("--no-preview", action="store_true", help="不显示预览窗口")

    sub.add_parser("download-models", help="预下载人脸检测模型")
    sub.add_parser("test-lock", help="测试锁定/解锁微信（需先打开微信）")
    sub.add_parser("doctor", help="检查 macOS 环境与权限")
    sub.add_parser("open-settings", help="打开摄像头/辅助功能相关系统设置")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default: launch GUI when no subcommand is given
    command = args.command or "gui"

    try:
        if command == "gui":
            _require_macos()
            from .webapp import run_gui

            return run_gui(desktop=not getattr(args, "browser", False))

        from .config import Settings
        from .enroll import enroll_owner
        from .guard import run_guard
        from .mac_env import diagnose, open_privacy_settings
        from .models import ensure_models
        from .wechat_control import create_controller, demo_toggle

        settings = Settings.load()
        if getattr(args, "camera", None) is not None:
            settings.camera_index = args.camera
        if getattr(args, "no_preview", False):
            settings.show_preview = False
        if getattr(args, "threshold", None) is not None:
            settings.match_threshold = args.threshold

        if command == "open-settings":
            _require_macos()
            open_privacy_settings()
            print("已尝试打开系统设置中的隐私面板。")
            return 0
        if command == "doctor":
            _require_macos()
            diagnose().print()
            return 0
        if command == "download-models":
            ensure_models()
            print("模型就绪。")
            return 0

        _require_macos()

        if command == "enroll":
            enroll_owner(settings, samples=args.samples)
            settings.save()
            return 0
        if command == "run":
            settings.save()
            run_guard(settings)
            return 0
        if command == "test-lock":
            report = diagnose()
            if report.wechat_process is None:
                print("未检测到微信进程，请先打开微信再试。")
                print("也可运行: python -m wechat_hide doctor")
                return 1
            controller = create_controller(settings.wechat_names)
            demo_toggle(controller, seconds=2.5)
            print("测试完成。若微信没有隐藏，请运行 doctor 并授予辅助功能权限。")
            return 0
    except KeyboardInterrupt:
        print("\n已取消。")
        return 130
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
