#!/usr/bin/env python3
import argparse
import asyncio
import ctypes
import os
import re
import ssl
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright
import win32gui
import win32ui


LOGIN_KEYWORDS = [
    "login",
    "log in",
    "sign in",
    "signin",
    "登录",
    "登陆",
    "用户名",
    "账号",
    "密码",
]


@dataclass
class CaptureResult:
    index: int
    url: str
    final_url: str
    description: str
    screenshot: Path | None


def normalize_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme:
        return f"https://{url}"
    return url


def url_candidates(url: str) -> list[str]:
    parsed = urlparse(url)
    if parsed.scheme:
        return [url]
    return [f"https://{url}", f"http://{url}"]


async def goto_url(page, url: str, timeout: int):
    last_error = None
    for target in url_candidates(url):
        try:
            response = await page.goto(target, wait_until="domcontentloaded", timeout=timeout * 1000)
            try:
                await page.wait_for_load_state("load", timeout=5000)
            except PlaywrightTimeoutError:
                pass
            return response
        except PlaywrightError as exc:
            last_error = exc
    raise last_error or RuntimeError("Unable to open URL")


def safe_filename(index: int, url: str) -> str:
    parsed = urlparse(normalize_url(url))
    name = parsed.netloc + parsed.path
    name = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("_")
    return f"{index:03d}_{name or 'site'}.png"


def probe_url(url: str, timeout: int) -> tuple[bool, str, str]:
    context = ssl._create_unverified_context()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
    )
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 Edg/124",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    last_error = ""
    for target in url_candidates(url):
        try:
            request = urllib.request.Request(target, headers=headers, method="GET")
            with opener.open(request, timeout=timeout) as response:
                status = response.status
                final_url = response.geturl()
                if 200 <= status < 400:
                    return True, final_url, f"HTTP {status}"
                return False, final_url, f"HTTP {status}"
        except urllib.error.HTTPError as exc:
            return False, target, f"HTTP {exc.code}"
        except Exception as exc:
            last_error = str(exc)
    return False, normalize_url(url), last_error or "无法连接"


def read_urls(input_file: Path | None, url: str | None) -> list[str]:
    urls = []
    if input_file:
        for line in input_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    if url:
        urls.append(url)
    if not urls:
        raise SystemExit("Please provide a URL or use --input urls.txt")
    return urls



def find_window_by_title(title_part: str) -> int:
    matched = []

    def callback(hwnd: int, _: object) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        class_name = win32gui.GetClassName(hwnd)
        if title_part in title and class_name == "Chrome_WidgetWin_1":
            matched.append(hwnd)

    win32gui.EnumWindows(callback, None)
    if not matched:
        raise RuntimeError("Browser window not found")
    return matched[0]


def capture_window(hwnd: int, output: Path) -> None:
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    width = right - left
    height = bottom - top

    hwnd_dc = win32gui.GetWindowDC(hwnd)
    src_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    mem_dc = src_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(src_dc, width, height)
    mem_dc.SelectObject(bitmap)

    result = ctypes.windll.user32.PrintWindow(hwnd, mem_dc.GetSafeHdc(), 2)
    if result != 1:
        result = ctypes.windll.user32.PrintWindow(hwnd, mem_dc.GetSafeHdc(), 0)

    bmp_info = bitmap.GetInfo()
    bmp_bits = bitmap.GetBitmapBits(True)
    image = Image.frombuffer(
        "RGB",
        (bmp_info["bmWidth"], bmp_info["bmHeight"]),
        bmp_bits,
        "raw",
        "BGRX",
        0,
        1,
    )
    image.save(output)

    win32gui.DeleteObject(bitmap.GetHandle())
    mem_dc.DeleteDC()
    src_dc.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwnd_dc)

    if result != 1:
        raise RuntimeError("Window screenshot failed")


async def detect_login(page) -> bool:
    try:
        text = (await page.locator("body").inner_text(timeout=3000)).lower()
    except PlaywrightError:
        text = ""

    if any(keyword.lower() in text for keyword in LOGIN_KEYWORDS):
        return True

    password_inputs = await page.locator("input[type='password']").count()
    if password_inputs > 0:
        return True

    login_like_inputs = await page.locator("input[name*='user' i], input[name*='login' i], input[name*='account' i]").count()
    return login_like_inputs > 0


async def capture_one(p, index: int, url: str, screenshot_dir: Path, width: int, height: int, delay: float, timeout: int) -> CaptureResult:
    reachable, final_url, probe_message = await asyncio.to_thread(probe_url, url, timeout)
    target_url = final_url or normalize_url(url)
    output = screenshot_dir / safe_filename(index, target_url)
    marker = f"screenshot-{uuid.uuid4()}"
    browser = None
    page = None

    try:
        browser = await p.chromium.launch(
            channel="msedge",
            headless=False,
            args=[
                f"--window-size={width},{height}",
                "--disable-gpu",
                "--disable-features=CalculateNativeWinOcclusion",
            ],
        )
        page = await browser.new_page(no_viewport=True)
        await page.goto("about:blank", wait_until="domcontentloaded", timeout=5000)
        await page.evaluate("title => document.title = title", marker)
        await asyncio.sleep(0.5)
        hwnd = find_window_by_title(marker)

        response = None
        navigation_error = None
        try:
            response = await page.goto(target_url, wait_until="domcontentloaded", timeout=timeout * 1000)
            try:
                await page.wait_for_load_state("load", timeout=5000)
            except PlaywrightTimeoutError:
                pass
        except PlaywrightError:
            navigation_error = True

        await asyncio.sleep(delay)
        capture_window(hwnd, output)

        if navigation_error:
            return CaptureResult(index, url, target_url, "无法访问", output)

        status = response.status if response else None
        has_login = await detect_login(page)
        if not reachable:
            description = "无法访问"
        elif status and status >= 400:
            description = "无法访问"
        else:
            description = "发现登录口" if has_login else "未找到登录口"
        report_url = target_url if description == "无法访问" else page.url or target_url
        return CaptureResult(index, url, report_url, description, output)
    except Exception:
        return CaptureResult(index, url, target_url, "无法访问", None)
    finally:
        if page:
            await page.close()
        if browser:
            await browser.close()


def screenshot_markdown_path(report: Path, screenshot: Path) -> str:
    return os.path.relpath(screenshot, report.parent).replace("\\", "/")


def write_report(report: Path, results: list[CaptureResult]) -> None:
    lines = []
    for result in results:
        title_url = result.url
        lines.append(f"{result.index}、{title_url}")
        lines.append(result.description)
        if result.screenshot:
            lines.append(f"![截图]({screenshot_markdown_path(report, result.screenshot)})")
        else:
            lines.append("截图失败")
        lines.append("")
    report.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


async def run(urls: list[str], out_dir: Path, report: Path, width: int, height: int, delay: float, timeout: int, concurrency: int) -> list[CaptureResult]:
    screenshot_dir = out_dir / "screenshots"
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(p, index: int, url: str) -> CaptureResult:
        async with semaphore:
            print(f"[{index}/{len(urls)}] Capturing {url}")
            return await capture_one(p, index, url, screenshot_dir, width, height, delay, timeout)

    async with async_playwright() as p:
        tasks = [worker(p, index, url) for index, url in enumerate(urls, start=1)]
        results = await asyncio.gather(*tasks)

    results.sort(key=lambda item: item.index)
    write_report(report, results)
    return results


def main() -> None:
    ctypes.windll.user32.SetProcessDPIAware()

    parser = argparse.ArgumentParser(description="Open URLs in Microsoft Edge, capture browser-window screenshots, and generate a Markdown report.")
    parser.add_argument("url", nargs="?", help="Single URL to open, for example: https://example.com")
    parser.add_argument("-i", "--input", type=Path, help="TXT file containing one URL per line")
    parser.add_argument("--out-dir", type=Path, default=Path("url_screenshots"), help="Output directory, default: url_screenshots")
    parser.add_argument("--report", type=Path, help="Markdown report path, default: <out-dir>/report.md")
    parser.add_argument("--width", type=int, default=1366, help="Browser window width, default: 1366")
    parser.add_argument("--height", type=int, default=900, help="Browser window height, default: 900")
    parser.add_argument("--delay", type=float, default=2.0, help="Seconds to wait before taking each screenshot, default: 2")
    parser.add_argument("--timeout", type=int, default=15, help="Page open timeout in seconds, default: 15")
    parser.add_argument("--concurrency", type=int, default=3, help="Number of concurrent browser windows, default: 3")
    args = parser.parse_args()

    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    report = (args.report or out_dir / "report.md").expanduser().resolve()
    report.parent.mkdir(parents=True, exist_ok=True)

    urls = read_urls(args.input, args.url)
    concurrency = max(1, args.concurrency)
    asyncio.run(run(urls, out_dir, report, args.width, args.height, args.delay, args.timeout, concurrency))
    print(f"Report saved to: {report}")


if __name__ == "__main__":
    main()
