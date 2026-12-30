"""只读导出微信读书小程序窗口的辅助功能（Accessibility）元素树，判断能否不靠截图读题。

用法（macOS，在仓库根目录）：
    uv run --with pyobjc-framework-ApplicationServices python tools/ax_dump.py
    uv run --with pyobjc-framework-ApplicationServices python tools/ax_dump.py --times 10 --every 3

不点击、不输入，只读取。结果写到 data/ax_dumps/<时间>/，每次一个 txt，另有 summary.txt。
运行终端需要"辅助功能"权限（和答题程序点击用的是同一个权限）。
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

if sys.platform != "darwin":
    sys.exit("只支持 macOS")

import ApplicationServices as AX  # noqa: E402
import Quartz  # noqa: E402

_ATTRS = ("AXRole", "AXSubrole", "AXTitle", "AXValue", "AXDescription",
          "AXHelp", "AXPlaceholderValue", "AXDOMIdentifier", "AXDOMClassList")


def _attr(element, name):
    err, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    return value if err == 0 else None


def _frame(element) -> str:
    pos, size = _attr(element, "AXPosition"), _attr(element, "AXSize")
    if pos is None or size is None:
        return ""
    ok_p, point = AX.AXValueGetValue(pos, AX.kAXValueCGPointType, None)
    ok_s, extent = AX.AXValueGetValue(size, AX.kAXValueCGSizeType, None)
    if not (ok_p and ok_s):
        return ""
    return f" @({point.x:.0f},{point.y:.0f} {extent.width:.0f}x{extent.height:.0f})"


def _short(value, limit=120) -> str:
    text = str(value).replace("\n", "\\n")
    return text if len(text) <= limit else text[:limit] + "…"


def find_targets():
    """小程序窗口 → (pid, owner, title, (x, y, w, h))。

    标题为'微信读书'，或进入游戏后标题变空的竖屏窗口；排除微信主窗口和输入法。
    """
    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID) or []
    found = []
    for item in windows:
        title = item.get("kCGWindowName") or ""
        owner = item.get("kCGWindowOwnerName") or ""
        b = item.get("kCGWindowBounds", {})
        rect = tuple(int(b.get(k, 0)) for k in ("X", "Y", "Width", "Height"))
        if item.get("kCGWindowLayer", 0) != 0 or "输入法" in owner:
            continue
        wechat = "微信" in owner or "WeChat" in owner
        portrait = rect[3] > rect[2] >= 300
        if title == "微信读书" or (wechat and portrait and title in ("", None)):
            found.append((int(item["kCGWindowOwnerPID"]), owner, title, rect))
    return found


def _matches(window, title: str, rect) -> bool:
    """只导出小程序窗口；微信主窗口里有聊天内容，不碰。"""
    if (_attr(window, "AXTitle") or "") == "微信读书":
        return True
    pos, size = _attr(window, "AXPosition"), _attr(window, "AXSize")
    if pos is None or size is None:
        return False
    _, point = AX.AXValueGetValue(pos, AX.kAXValueCGPointType, None)
    _, extent = AX.AXValueGetValue(size, AX.kAXValueCGSizeType, None)
    got = (point.x, point.y, extent.width, extent.height)
    return all(abs(a - b) <= 4 for a, b in zip(got, rect))


def enable_web_accessibility(app) -> list[str]:
    """Chromium/WebView 默认不建网页元素树；这两个属性会要求它建。"""
    notes = []
    for name in ("AXManualAccessibility", "AXEnhancedUserInterface"):
        err = AX.AXUIElementSetAttributeValue(app, name, True)
        notes.append(f"{name}={'ok' if err == 0 else f'err {err}'}")
    return notes


def walk(element, lines, stats, depth=0, max_depth=60, max_nodes=5000):
    if stats["nodes"] >= max_nodes or depth > max_depth:
        stats["truncated"] = True
        return
    stats["nodes"] += 1
    parts = []
    for name in _ATTRS:
        value = _attr(element, name)
        if value not in (None, ""):
            parts.append(f"{name[2:]}={_short(value)}")
    role = _attr(element, "AXRole") or ""
    for name in ("AXTitle", "AXValue", "AXDescription"):
        value = _attr(element, name)
        if isinstance(value, str) and value.strip():
            stats["texts"].append(f"[{role}] {_short(value, 200)}")
    if role in ("AXWebArea", "AXGroup", "AXStaticText", "AXButton", "AXImage"):
        stats["roles"][role] = stats["roles"].get(role, 0) + 1
    lines.append("  " * depth + " ".join(parts) + _frame(element))
    for child in _attr(element, "AXChildren") or []:
        walk(child, lines, stats, depth + 1, max_depth, max_nodes)


def dump_once(out_dir: Path, index: int) -> str:
    stamp = datetime.now().strftime("%H:%M:%S")
    targets = find_targets()
    if not targets:
        return f"[{stamp}] #{index} 没找到小程序窗口（标题'微信读书'或无标题竖屏微信窗口）"
    lines, summary = [], []
    for pid, owner, title, rect in sorted(set(targets)):
        app = AX.AXUIElementCreateApplication(pid)
        notes = enable_web_accessibility(app)
        stats = {"nodes": 0, "texts": [], "roles": {}, "truncated": False}
        lines.append(f"=== pid={pid} owner={owner} title={title!r} "
                     f"{rect[2]}x{rect[3]}@({rect[0]},{rect[1]}) {' '.join(notes)}")
        if not AX.AXIsProcessTrusted():
            lines.append("!!! 当前终端没有辅助功能权限，读不到任何元素")
        windows = _attr(app, "AXWindows") or []
        picked = [w for w in windows if _matches(w, title, rect)]
        lines.append(f"进程共 {len(windows)} 个辅助功能窗口，匹配小程序 {len(picked)} 个")
        for window in picked:
            walk(window, lines, stats)
        lines.append("--- 所有文字：")
        lines.extend(stats["texts"] or ["（无）"])
        summary.append(f"pid={pid} {owner} {title!r} 窗口={len(picked)}/{len(windows)} "
                       f"节点={stats['nodes']} 文字={len(stats['texts'])} 角色={stats['roles']}"
                       f"{' 已截断' if stats['truncated'] else ''}")
    path = out_dir / f"{index:03d}_{stamp.replace(':', '')}.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return f"[{stamp}] #{index} {path.name}：" + "；".join(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--times", type=int, default=1, help="导出几次（默认 1）")
    parser.add_argument("--every", type=float, default=3.0, help="每次间隔秒数（默认 3）")
    args = parser.parse_args()

    out_dir = Path("data/ax_dumps") / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"辅助功能权限：{'有' if AX.AXIsProcessTrusted() else '没有（请在系统设置里给终端授权）'}")
    with (out_dir / "summary.txt").open("w", encoding="utf-8") as summary:
        for index in range(1, args.times + 1):
            line = dump_once(out_dir, index)
            print(line, flush=True)
            summary.write(line + "\n")
            summary.flush()
            if index < args.times:
                time.sleep(args.every)
    print(f"结果目录：{out_dir.resolve()}")


if __name__ == "__main__":
    main()
