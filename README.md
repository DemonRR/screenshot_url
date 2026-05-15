# URL 批量截图脚本使用说明

该脚本用于批量打开 URL，使用 Microsoft Edge 截取真实浏览器窗口截图，并生成 Markdown 报告。

脚本文件：`screenshot_url.py`

## 功能说明

- 支持单个 URL 截图
- 支持从 TXT 文件批量读取 URL
- 使用 Microsoft Edge 打开网页
- 截图包含浏览器地址栏
- 支持多线程/并发批量截图
- 无法访问的网站也会截取真实 Edge 错误页
- 自动生成 Markdown 报告
- 报告格式简洁：序号、URL、结果、截图

## 环境要求

- Windows 系统
- 已安装 Microsoft Edge
- Python 3.10 或以上版本

## 安装依赖

```bash
pip install playwright pillow pywin32
python -m playwright install chromium
```

说明：虽然脚本使用的是系统 Edge，但 Playwright 仍需要安装浏览器驱动环境。

## URL 文件格式

新建一个 `urls.txt`，每行一个 URL：

```txt
http://39.173.18.66:5913
https://example.com
39.173.6.193
# 井号开头的行会被忽略
```

如果 URL 没有写 `http://` 或 `https://`，脚本会自动尝试访问。

## 批量截图

```bash
python screenshot_url.py -i urls.txt --out-dir result
```

执行后会生成：

```txt
result/
  report.md
  screenshots/
    001_39.173.18.66_5913.png
    002_example.com.png
```

## 多线程/并发截图

使用 `--concurrency` 指定并发数量：

```bash
python screenshot_url.py -i urls.txt --out-dir result --concurrency 3
```

并发越高，同时打开的 Edge 窗口越多，速度越快，但占用 CPU 和内存也越高。

推荐值：

```bash
--concurrency 3
```

如果机器性能较好，可以使用：

```bash
--concurrency 5
```

## 调整超时时间

如果网站响应慢，可以增加超时时间：

```bash
python screenshot_url.py -i urls.txt --out-dir result --timeout 15
```

默认超时时间是 15 秒。

## 调整截图等待时间

页面打开后，脚本会等待一段时间再截图。

```bash
python screenshot_url.py -i urls.txt --out-dir result --delay 3
```

如果错误页或页面内容加载较慢，可以加大 `--delay`：

```bash
python screenshot_url.py -i urls.txt --out-dir result --delay 5
```

## 单个 URL 截图

```bash
python screenshot_url.py http://39.173.18.66:5913 --out-dir result
```

## 自定义报告路径

```bash
python screenshot_url.py -i urls.txt --out-dir result --report result/my_report.md
```

## 自定义窗口大小

```bash
python screenshot_url.py -i urls.txt --out-dir result --width 1366 --height 900
```

## 推荐命令

普通批量截图：

```bash
python screenshot_url.py -i urls.txt --out-dir result --timeout 5 --delay 2 --concurrency 3
```

网站较慢时：

```bash
python screenshot_url.py -i urls.txt --out-dir result --timeout 15 --delay 5 --concurrency 3
```

## 报告格式

生成的 `report.md` 格式如下：

```md
1、http://39.173.18.66:5913
无法访问
![截图](screenshots/001_39.173.18.66_5913.png)

2、https://example.com
未找到登录口
![截图](screenshots/002_example.com.png)
```

## 结果说明

脚本目前会输出以下几类结果：

- `无法访问`
- `发现登录口`
- `未找到登录口`

## 注意事项

1. 截图是真实 Edge 窗口截图，不是网页 DOM 截图。
2. 无法访问的网站也会打开 Edge，并截取真实错误页。
3. 批量并发时会同时打开多个 Edge 窗口。
4. 如果截图太快导致页面没加载完，可以增加 `--delay`。
5. 如果网站连接慢，可以增加 `--timeout`。
6. 报告中的 URL 会使用 `urls.txt` 中的原始 URL，不会显示 `chrome-error://chromewebdata/`。
