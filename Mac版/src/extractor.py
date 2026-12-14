# -*- coding: utf-8 -*-
"""
Levi Extract - TVBox 接口本地包提取核心模块

职责：
1. 下载并解析接口 JSON（兼容 BOM / GBK / 尾逗号 / 注释）
2. 递归扫描配置中所有「文件型资源」（jar / live / epg / 图片 / json 等）
3. 并发下载到本地包目录，并校验 spider 的 md5
4. 把配置里的远程地址重写为本地相对路径，生成可直接使用的 config.json
5. 生成提取报告，并可选打包为 zip

作者：Levi Extract
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import url2pathname

import requests

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# 认定为「可下载文件」的扩展名（在线 API 接口通常没有这些后缀，因此会被跳过）
FILE_EXTS = {
    ".jar", ".txt", ".m3u", ".m3u8", ".json", ".xml", ".gz",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico",
    ".js", ".css", ".zip", ".apk", ".so", ".csv", ".yml", ".yaml",
}

CATEGORY_BY_EXT = {
    ".jar": "jar",
    ".txt": "live", ".m3u": "live", ".m3u8": "live",
    ".xml": "epg", ".gz": "epg",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".webp": "image", ".gif": "image", ".bmp": "image",
    ".svg": "image", ".ico": "image",
    ".json": "config", ".js": "static", ".css": "static",
    ".zip": "other", ".apk": "other", ".so": "other",
    ".csv": "other", ".yml": "other", ".yaml": "other",
}

INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

LogCB = Callable[[str, str], None]          # (message, level)
ProgressCB = Callable[[int, int, str], None]  # (done, total, message)


# --------------------------------------------------------------------------- #
# 数据结构
# --------------------------------------------------------------------------- #
@dataclass
class Resource:
    url: str                      # 实际下载地址（已解析绝对地址）
    full_text: str                # 配置中出现的原始字符串
    suffix: str                   # ;md5;xxxx 之类的附加后缀
    filename: str                 # 保存到本地的文件名
    category: str                 # jar / live / epg / image / ...
    md5: str = ""
    size: int = 0
    ok: bool = False
    error: str = ""

    @property
    def local_rel(self) -> str:
        return f"./{self.category}/{self.filename}{self.suffix}"


@dataclass
class ExtractResult:
    success: bool = False
    package_dir: Path | None = None
    zip_path: Path | None = None
    resources: list[Resource] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    message: str = ""


# --------------------------------------------------------------------------- #
# 工具函数
# --------------------------------------------------------------------------- #
def safe_name(name: str, fallback: str = "resource") -> str:
    """把 URL 里的文件名清洗成 Windows 合法文件名。"""
    name = unquote(name or "").strip()
    name = INVALID_CHARS.sub("_", name)
    name = name.strip(" .")
    return name or fallback


def decode_text(data: bytes) -> str:
    """按 BOM / UTF-8 / GB18030 顺序解码文本。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    for enc in ("utf-8", "gb18030", "utf-16"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _strip_json_noise(text: str) -> str:
    """移除 JSON 外的 // 与 /* */ 注释以及尾逗号（保留字符串内部内容）。"""
    out: list[str] = []
    i, n = 0, len(text)
    in_str, escaped = False, False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    # 去掉 } / ] 前的逗号
    cleaned = re.sub(r",(\s*[\]}])", r"\1", cleaned)
    return cleaned


def loads_json_loose(text: str) -> Any:
    """宽松解析 JSON：先严格解析，失败再清洗注释与尾逗号。"""
    text = text.lstrip("\ufeff").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 有时接口返回内容被包裹在其他文本里，截取第一个 { 或 [ 到最后一个 } 或 ]
    start_candidates = [p for p in (text.find("{"), text.find("[")) if p >= 0]
    end_candidates = [p for p in (text.rfind("}"), text.rfind("]")) if p >= 0]
    if start_candidates and end_candidates:
        sliced = text[min(start_candidates): max(end_candidates) + 1]
        try:
            return json.loads(sliced)
        except json.JSONDecodeError:
            sliced = _strip_json_noise(sliced)
            return json.loads(sliced)
    return json.loads(_strip_json_noise(text))


def _classify(ext: str) -> str:
    return CATEGORY_BY_EXT.get(ext, "other")


def parse_resource_text(text: str, base_url: str) -> tuple[str, str, str, str] | None:
    """
    识别一段字符串是否为可下载的文件资源。
    返回 (绝对地址, 后缀, md5, 扩展名)；不是资源则返回 None。
    """
    if not isinstance(text, str):
        return None
    raw = text.strip()
    if not raw or raw.startswith(("data:", "javascript:", "about:", "#")):
        return None

    # 只保留 ; 之前的主体与 ; 之后的附加信息；| 后面通常是备用地址，丢弃
    main = re.split(r"\|", raw, maxsplit=1)[0]
    if ";" in main:
        candidate, tail = main.split(";", 1)
        suffix = ";" + tail
    else:
        candidate, suffix = main, ""

    candidate = candidate.strip()
    if not candidate:
        return None

    md5_match = re.search(r";md5;([0-9a-fA-F]{32})", suffix)
    md5 = md5_match.group(1).lower() if md5_match else ""

    parsed = urlparse(candidate)
    scheme = parsed.scheme.lower()
    is_relative = candidate.startswith(("./", "../", "/"))
    if scheme not in ("http", "https", "file") and not is_relative:
        return None

    ext = Path(unquote(parsed.path)).suffix.lower()
    if ext not in FILE_EXTS:
        return None

    if scheme == "file":
        absolute = candidate
    else:
        absolute = urljoin(base_url, candidate)

    return absolute, suffix, md5, ext


def walk_strings(obj: Any):
    """递归产出容器中的每一个字符串。"""
    if isinstance(obj, dict):
        for value in obj.values():
            yield from walk_strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_strings(value)
    elif isinstance(obj, str):
        yield obj


def walk_strings_with_path(obj: Any, path: tuple = ()):
    """递归产出 (字符串, 所在路径)，用于识别 sites[].api 这类字段。"""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from walk_strings_with_path(value, path + (key,))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from walk_strings_with_path(value, path + (index,))
    elif isinstance(obj, str):
        yield obj, path


def is_api_field(path: tuple) -> bool:
    """判断字符串是否位于 sites[].api / sites[].search 位置。"""
    if not path:
        return False
    last = str(path[-1]).lower()
    if last not in ("api", "search"):
        return False
    return any(str(part).lower() == "sites" for part in path[:-1])


def label_from_path(obj: Any, path: tuple) -> str:
    """取所在站点的 key 或 name，用作接口 JSON 文件名。"""
    cur = obj
    for part in path[:-1]:
        try:
            cur = cur[part]
        except (KeyError, IndexError, TypeError):
            return ""
    if isinstance(cur, dict):
        return str(cur.get("key") or cur.get("name") or "")
    return ""


def rewrite_config(obj: Any, mapping: dict[str, str]) -> Any:
    """把配置里的远程地址替换为本地相对路径。"""
    if isinstance(obj, dict):
        return {k: rewrite_config(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rewrite_config(v, mapping) for v in obj]
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    return obj


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.2f} MB"


# --------------------------------------------------------------------------- #
# 提取器
# --------------------------------------------------------------------------- #
class TVBoxExtractor:
    def __init__(
        self,
        log_cb: LogCB | None = None,
        progress_cb: ProgressCB | None = None,
        cancel_event: threading.Event | None = None,
        timeout: int = 20,
        workers: int = 8,
        max_size_mb: int = 200,
        user_agent: str = DEFAULT_UA,
        rewrite_paths: bool = True,
        make_zip: bool = True,
        snapshot_apis: bool = True,
    ):
        self.log_cb = log_cb or (lambda m, l="INFO": None)
        self.progress_cb = progress_cb or (lambda d, t, m: None)
        self.cancel_event = cancel_event or threading.Event()
        self.timeout = timeout
        self.workers = max(1, workers)
        self.max_size = max_size_mb * 1024 * 1024
        self.user_agent = user_agent or DEFAULT_UA
        self.rewrite_paths = rewrite_paths
        self.make_zip = make_zip
        self.snapshot_apis = snapshot_apis
        self._local = threading.local()

    def log(self, msg: str, level: str = "INFO") -> None:
        self.log_cb(msg, level)

    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": self.user_agent})
            self._local.session = s
        return s

    def _fetch_bytes(self, url: str) -> bytes:
        if url.lower().startswith("file://"):
            path = Path(url2pathname(urlparse(url).path))
            if not path.is_file():
                raise FileNotFoundError(f"本地文件不存在：{path}")
            return path.read_bytes()
        resp = self._session().get(url, timeout=self.timeout, allow_redirects=True)
        resp.raise_for_status()
        return resp.content

    def _fetch_config(self, url: str) -> tuple[Any, str]:
        """下载接口配置，返回 (解析后的对象, 原始文本)。"""
        if url.lower().startswith("file://"):
            base = url
        else:
            base = url
        self.log(f"正在获取接口配置：{url}")
        data = self._fetch_bytes(url)
        text = decode_text(data)
        self.log(f"配置下载完成，大小 {human_size(len(data))}", "OK")
        obj = loads_json_loose(text)
        return obj, text

    def _collect(self, obj: Any, base_url: str) -> tuple[list[Resource], list[str]]:
        resources: list[Resource] = []
        skipped: list[str] = []
        seen_urls: set[str] = set()
        used_names: dict[str, int] = {}
        api_index = 0

        for text, path in walk_strings_with_path(obj):
            if self.cancel_event.is_set():
                break
            info = parse_resource_text(text, base_url)
            if info:
                url, suffix, md5, ext = info
                key = url + suffix
                if key in seen_urls:
                    continue
                seen_urls.add(key)

                filename = safe_name(Path(unquote(urlparse(url).path)).name, f"resource_{len(resources) + 1}{ext}")
                if filename in used_names:
                    used_names[filename] += 1
                    stem, dot, tail = filename.rpartition(".")
                    filename = f"{stem}_{used_names[filename]}{dot}{tail}" if dot else f"{filename}_{used_names[filename]}"
                else:
                    used_names[filename] = 1

                resources.append(Resource(
                    url=url,
                    full_text=text,
                    suffix=suffix,
                    filename=filename,
                    category=_classify(ext),
                    md5=md5,
                ))
                continue

            # 动态接口：sites[].api 通常没有文件后缀，但返回的正是每个接口的 JSON。
            # 抓取其响应并保存为 api/<站点>.json，然后重写为本地路径。
            if self.snapshot_apis and is_api_field(path):
                candidate = text.strip()
                parsed = urlparse(candidate)
                if (
                    parsed.scheme.lower() in ("http", "https")
                    and parsed.netloc
                    and candidate not in seen_urls
                    and not any(p in candidate for p in ("{", "}", "%s", "<", ">"))
                ):
                    seen_urls.add(candidate)
                    api_index += 1
                    label = label_from_path(obj, path)
                    filename = safe_name(label, f"api_{api_index:02d}")
                    if not filename.lower().endswith(".json"):
                        filename += ".json"
                    if filename in used_names:
                        used_names[filename] += 1
                        filename = f"{filename[:-5]}_{used_names[filename]}.json"
                    else:
                        used_names[filename] = 1

                    resources.append(Resource(
                        url=candidate,
                        full_text=text,
                        suffix="",
                        filename=filename,
                        category="api",
                    ))
                    continue

            # 记录其余被跳过的在线地址
            parsed = urlparse(text.strip())
            if parsed.scheme.lower() in ("http", "https") and parsed.netloc and len(text) < 500:
                if text not in skipped:
                    skipped.append(text)

        return resources, skipped

    def _download(self, res: Resource, package_dir: Path) -> None:
        if self.cancel_event.is_set():
            res.error = "已取消"
            return
        try:
            data = self._fetch_bytes(res.url)
            if len(data) > self.max_size:
                raise ValueError(f"文件超过 {self.max_size // 1024 // 1024} MB 限制")

            # 接口快照：必须是合法 JSON 才保存，避免把错误页/HTML 当成接口数据
            if res.category == "api":
                text = decode_text(data).strip()
                try:
                    loaded = loads_json_loose(text)
                except Exception as exc:  # noqa: BLE001
                    raise ValueError(f"接口响应不是 JSON：{exc}") from exc
                dest = package_dir / "api" / res.filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(loaded, ensure_ascii=False, indent=2), encoding="utf-8")
                res.size = dest.stat().st_size
                res.ok = True
                self.log(f"✓ api/{res.filename}  (接口 JSON 快照)", "OK")
                return

            if res.md5:
                actual = hashlib.md5(data).hexdigest()
                if actual != res.md5:
                    self.log(f"MD5 不匹配：{res.filename}（配置 {res.md5} / 实际 {actual}）", "WARN")
                else:
                    self.log(f"MD5 校验通过：{res.filename}", "OK")
            dest = package_dir / res.category / res.filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            res.size = len(data)
            res.ok = True
            self.log(f"✓ {res.category}/{res.filename}  ({human_size(len(data))})", "OK")
        except Exception as exc:  # noqa: BLE001 - 单个资源失败不应中断整体
            res.error = str(exc)
            self.log(f"✗ 下载失败 {res.filename}：{exc}", "ERROR")

    def extract(self, config_url: str, output_root: Path) -> ExtractResult:
        result = ExtractResult()
        output_root = Path(output_root)
        output_root.mkdir(parents=True, exist_ok=True)

        try:
            obj, original_text = self._fetch_config(config_url)
            if not isinstance(obj, (dict, list)):
                raise ValueError("接口返回的内容不是 JSON 对象或数组")

            base_url = config_url
            resources, skipped = self._collect(obj, base_url)
            result.skipped = skipped
            api_count = sum(1 for r in resources if r.category == "api")
            self.log(
                f"发现 {len(resources)} 个待提取资源（其中 {api_count} 个接口 JSON），"
                f"{len(skipped)} 个其他在线地址（已跳过）",
                "INFO",
            )

            # 生成输出目录名
            stem = safe_name(Path(unquote(urlparse(config_url).path)).stem, "tvbox")
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            package_name = f"{stem}_{stamp}"
            package_dir = output_root / package_name
            package_dir.mkdir(parents=True, exist_ok=True)
            result.package_dir = package_dir

            # 保存原始配置备份
            (package_dir / "config.original.json").write_text(original_text, encoding="utf-8")

            # 并发下载
            total = len(resources)
            done = 0
            if total:
                with ThreadPoolExecutor(max_workers=self.workers) as pool:
                    futures = {pool.submit(self._download, res, package_dir): res for res in resources}
                    for future in as_completed(futures):
                        res = futures[future]
                        try:
                            future.result()
                        except Exception as exc:  # noqa: BLE001
                            res.error = str(exc)
                            self.log(f"✗ 任务异常 {res.filename}：{exc}", "ERROR")
                        done += 1
                        self.progress_cb(done, total, f"下载资源 {done}/{total}")

            result.resources = resources

            # 重写配置并保存
            if self.rewrite_paths:
                mapping = {res.full_text: res.local_rel for res in resources if res.ok}
                local_obj = rewrite_config(obj, mapping)
            else:
                local_obj = obj
            config_path = package_dir / "config.json"
            config_path.write_text(
                json.dumps(local_obj, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.log(f"已生成本地配置：{config_path.name}", "OK")

            # 生成报告
            report = self._build_report(config_url, package_name, resources, skipped)
            (package_dir / "提取报告.txt").write_text(report, encoding="utf-8")

            # 打包 zip
            if self.make_zip and not self.cancel_event.is_set():
                zip_path = output_root / f"{package_name}.zip"
                self.log(f"正在打包 {zip_path.name} ...")
                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                    for file in sorted(package_dir.rglob("*")):
                        if file.is_file():
                            zf.write(file, file.relative_to(package_dir.parent))
                result.zip_path = zip_path
                self.log(f"打包完成：{zip_path.name} ({human_size(zip_path.stat().st_size)})", "OK")

            ok_count = sum(1 for r in resources if r.ok)
            result.success = True
            result.message = f"完成：成功 {ok_count}/{total} 个文件"
            self.log(result.message, "OK")
            return result

        except Exception as exc:  # noqa: BLE001
            result.message = str(exc)
            self.log(f"提取失败：{exc}", "ERROR")
            return result

    def _build_report(
        self,
        config_url: str,
        package_name: str,
        resources: list[Resource],
        skipped: list[str],
    ) -> str:
        ok = [r for r in resources if r.ok]
        failed = [r for r in resources if not r.ok]
        total_size = sum(r.size for r in ok)
        lines = [
            "Levi Extract - TVBox 本地包提取报告",
            "=" * 60,
            f"源接口地址：{config_url}",
            f"提取时间　：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"本地包名称：{package_name}",
            f"成功文件　：{len(ok)} 个，合计 {human_size(total_size)}",
            f"失败文件　：{len(failed)} 个",
            "",
            "【目录结构】",
            "config.json          可直接导入 TVBox 的本地配置（路径已本地化）",
            "config.original.json 原始接口配置备份",
            "api/                 每个站点接口返回的 JSON 快照",
            "jar/                 爬虫扩展 JAR 包",
            "live/                直播源 txt / m3u",
            "epg/                 节目单 xml / gz",
            "image/               壁纸与台标",
            "config/              配置类 json 文件",
            "static/              js / css 静态资源",
            "other/               其他资源",
            "",
            "【已下载文件】",
        ]
        for r in ok:
            lines.append(f"  [OK]   {r.category}/{r.filename}  {human_size(r.size)}  <- {r.url}")
        if failed:
            lines.append("")
            lines.append("【下载失败】")
            for r in failed:
                lines.append(f"  [FAIL] {r.filename}  原因：{r.error}")
        if skipped:
            lines.append("")
            lines.append("【跳过的在线接口】（动态 API，无需/无法本地化）")
            for url in skipped:
                lines.append(f"  - {url}")
        lines.append("")
        lines.append("提示：把整个文件夹拷贝到电视上，TVBox 配置地址选择其中的 config.json 即可离线使用。")
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 命令行自测入口
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python extractor.py <配置URL> [输出目录]")
        raise SystemExit(1)
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("output")
    extractor = TVBoxExtractor(
        log_cb=lambda m, l: print(f"[{l}] {m}"),
        progress_cb=lambda d, t, m: None,
    )
    r = extractor.extract(sys.argv[1], out)
    print(r.message)
    raise SystemExit(0 if r.success else 1)
