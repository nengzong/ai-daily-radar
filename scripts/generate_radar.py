#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Daily Radar - 全球科技 × AI × 宝藏工具 × 限免羊毛 每日早报生成脚本

核心流程:
1. 并发扫描 25+ 个国内外高鲜度信源：
   - 全球 & 中文科技/AI 一线动态（OpenAI/DeepMind/HF/TechCrunch/The Verge/量子位/爱范儿/IT之家/蓝点网/极客公园等）
   - 宝藏工具与创作软件（小众软件/异次元/少数派/Product Hunt/V2EX 分享创造/AlternativeTo/剪辑效率工具等）
   - 今日限免 & 内购免费 & 羊毛福利（GoFans 果粉限免/SharewareOnSale/GiveawayOfTheDay/V2EX 优惠与免费赠送）
   - 开源神器与极客前沿（GitHub Trending/Hacker News/HF Daily Papers/QMReader/SoPilot X 热帖）
2. 自动执行 60 小时时效过滤 + 近 7 天历史日报跨天去重，杜绝炒冷饭
3. 按板块均衡采样，构建带价格/原价/Star/热度与完整摘要的高密度候选池
4. 调用 Gemini API (responseMimeType=application/json) 输出结构化 JSON 精选内容
5. 校验链接真实性后，由 Python 100% 确定性渲染:
   - reports/YYYY-MM-DD.md (完整版，适配网页静态站与邮件 HTML)
   - reports/YYYY-MM-DD.dingtalk.md (钉钉群精简版，告别正则解析错位)
"""

import concurrent.futures
import datetime
import email.utils
import glob
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# 禁用全局 SSL 严格证书校验以避免个别源证书链异常
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

FRESHNESS_HOURS = 60  # 允许 60 小时内的内容（兼顾时区与周末更新节奏）
HISTORY_DEDUP_DAYS = 7  # 跨天去重窗口（天）

# 科技 / AI / 软件 / 工具 / 数码 / 创作宽口径关键词（用于综合大站去噪，不局限于窄垂直行业）
TECH_PRODUCT_KEYWORDS = re.compile(
    r"(\bai\b|\bllm\b|\bgpt\b|claude|gemini|openai|anthropic|deepmind|deepseek|qwen|千问|通义|豆包|kimi|"
    r"minimax|智谱|字节|腾讯|阿里|苹果|apple|iphone|ipad|macos|ios|android|windows|chrome|微软|谷歌|google|"
    r"马斯克|特斯拉|英伟达|nvidia|华为|小米|开源|软件|应用|\bapp\b|插件|浏览器|剪辑|剪视频|视频|修图|摄影|"
    r"音频|录屏|效率|笔记|输入法|工具|限免|免费|内购|优惠|羊毛|兑换码|\bagent\b|智能体|大模型|多模态|"
    r"sora|runway|midjourney|flux|可灵|即梦|cursor|copilot|codex|github|机器人|数码|硬件|耳机|相机|耳机|"
    r"steam|游戏|vision\s*pro|xr|vr|ar|网盘|nas|下载|终端|独立开发)",
    re.IGNORECASE,
)

# App Store AI/爆款工具精准匹配词（过滤日常社交/购物/政务/娱乐噪音，英文短词用词边界防止误匹配 Gmail/Mail/Billionaire）
APPSTORE_AI_KEYWORDS = re.compile(
    r"(\bai\b|chatgpt|\bgpt\b|claude|gemini|deepseek|豆包|千问|通义|元宝|kimi|grok|perplexity|manus|sora|cursor|"
    r"notebooklm|muse\s+from\s+meta|meta\s+ai|copilot|midjourney|即梦|可灵|海螺|星野|扣子|\bcoze\b|sakana|character\.ai|"
    r"\bpoe\b|mistral|le\s+chat|文心一言|讯飞星火|智谱清言|天工|秘塔|纳米|夸克|lovart|genie)",
    re.IGNORECASE,
)

# SoPilot / 社区噪音屏蔽词（币圈/炒股/房产/社会治安/纯情绪八卦/水贴）
NOISE_BLOCK_RE = re.compile(
    r"(币圈|空投|meme币|合约爆仓|以太坊|比特币|solana|doge|链上|交易所|城投债|降息|A股|美股开盘|"
    r"涨停|跌停|房产|楼市|房价|结婚|彩礼|相亲|男女对立|饭圈|娱乐八卦|立减金|信用卡还款|家宽|中转站|"
    r"拘留|警方|派出所|维权|上访|抗议|示威)",
    re.IGNORECASE,
)

# SoPilot 专用高纯度 AI / 工具 / 限免关键词（避免泛词如「视频」误放社会新闻）
SOPILOT_TECH_RE = re.compile(
    r"(\bai\b|\bllm\b|\bgpt\b|claude|gemini|openai|anthropic|deepmind|deepseek|qwen|千问|豆包|kimi|"
    r"minimax|智谱|英伟达|nvidia|开源|github|\bagent\b|智能体|大模型|多模态|cursor|copilot|codex|"
    r"sora|runway|midjourney|flux|可灵|即梦|剪视频|剪辑|限免|内购免费|独立开发|神器|插件|工作流)",
    re.IGNORECASE,
)

# 栏目定义（有序，按读者早上打开最想看的优先级排列）
SECTION_SPECS = [
    ("headline", "🔥 全球 & 中文科技热闻"),
    ("product", "🎬 宝藏工具 & 新鲜产品"),
    ("freebies", "🎁 今日限免 & 福利羊毛"),
    ("opensource", "🛠️ 开源神器 & 前沿玩法"),
    ("insight", "🧠 深度好玩 & 值得一看"),
    ("design", "🎨 设计与体验"),
]
SECTION_TITLE_MAP = dict(SECTION_SPECS)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def http_get(url, timeout=12):
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"[WARN] HTTP GET failed for {url}: {e}", file=sys.stderr)
        return None


def clean_html(text, max_len=500):
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len and len(text) > max_len:
        text = text[:max_len].rstrip() + "..."
    return text


def normalize_url(url):
    """规范化 URL 用于跨天与跨源去重。"""
    if not url:
        return ""
    url = url.strip()
    try:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = parsed.path.rstrip("/")
        qs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        kept_qs = [
            (k, v)
            for k, v in qs
            if not k.lower().startswith(("utm_", "ref", "fbclid", "gclid", "spm", "from", "source"))
        ]
        query = urllib.parse.urlencode(kept_qs)
        return f"{host}{path}" + (f"?{query}" if query else "")
    except Exception:
        return url.lower().rstrip("/")


def normalize_title(title):
    if not title:
        return ""
    t = re.sub(r"[\s\W_]+", "", title.lower())
    return t[:40]


def parse_datetime(raw_str):
    """解析常见 RSS/Atom/ISO/时间戳格式为 UTC datetime。"""
    if not raw_str:
        return None
    if isinstance(raw_str, (int, float)):
        ts = float(raw_str)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
        except Exception:
            return None

    s = str(raw_str).strip()
    if not s:
        return None
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(datetime.timezone.utc)
    except Exception:
        pass
    m = re.search(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        try:
            return datetime.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
        except Exception:
            pass
    return None


def is_fresh(dt, max_hours=FRESHNESS_HOURS):
    """若存在时间戳，判断其是否在新鲜窗口内；无时间戳默认放行。"""
    if dt is None:
        return True
    age_hours = (utc_now() - dt).total_seconds() / 3600.0
    return -12.0 <= age_hours <= max_hours


def load_recent_history(today_str, days=HISTORY_DEDUP_DAYS):
    """扫描近 N 天已发布的日报，提取历史 URL 与标题用于跨天去重。"""
    seen_urls = set()
    seen_titles = set()
    try:
        today_dt = datetime.datetime.strptime(today_str, "%Y-%m-%d").date()
    except Exception:
        return seen_urls, seen_titles

    for path in sorted(glob.glob("reports/????-??-??.md")):
        stem = Path(path).stem
        if stem == today_str:
            continue
        try:
            file_date = datetime.datetime.strptime(stem, "%Y-%m-%d").date()
        except Exception:
            continue
        delta = (today_dt - file_date).days
        if 1 <= delta <= days:
            try:
                content = Path(path).read_text(encoding="utf-8", errors="ignore")
                for url in re.findall(r"https?://[^\s\)\]>\"']+", content):
                    url = url.rstrip(".,;:)")
                    seen_urls.add(normalize_url(url))
                for title in re.findall(r"^(?:###\s+|\*\*|\*\s*\*\*|-\s*\*\*)([^\n*]{6,})", content, re.MULTILINE):
                    seen_titles.add(normalize_title(title))
            except Exception as e:
                print(f"[WARN] 读取历史日报 {path} 失败: {e}", file=sys.stderr)

    print(f"-> 已加载近 {days} 天历史去重指纹: {len(seen_urls)} 个链接 / {len(seen_titles)} 个标题")
    return seen_urls, seen_titles


def _first_elem(parent, tags, ns=None):
    for tag in tags:
        el = parent.find(tag, ns) if ns else parent.find(tag)
        if el is not None:
            return el
    return None


# ---------------------------------------------------------------------------
# 各信源抓取器
# ---------------------------------------------------------------------------

def fetch_rss_feed(
    source_name,
    url,
    category,
    region,
    max_items=6,
    keyword_filter=False,
    max_hours=FRESHNESS_HOURS,
    free_only=False,
):
    raw = http_get(url, timeout=12)
    if not raw:
        return source_name, False, []

    items = []
    parsed_any = False

    try:
        cleaned_xml = raw.lstrip("\ufeff \t\r\n")
        root = ET.fromstring(cleaned_xml)

        rss_items = root.findall(".//item")
        if rss_items:
            parsed_any = True
            for item in rss_items[: max_items * 5]:
                title = clean_html(item.findtext("title", ""), max_len=160)
                link = (item.findtext("link", "") or "").strip()
                desc_raw = item.findtext("description", "") or ""
                content_encoded = item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "") or ""
                desc = clean_html(content_encoded if len(content_encoded) > len(desc_raw) else desc_raw, max_len=500)
                pub_raw = (
                    item.findtext("pubDate", "")
                    or item.findtext("{http://purl.org/dc/elements/1.1/}date", "")
                    or ""
                )
                pub_dt = parse_datetime(pub_raw)
                if not title or not link:
                    continue
                if not is_fresh(pub_dt, max_hours=max_hours):
                    continue
                if free_only and not re.search(r"(100%\s*discount|限免|100%\s*off|giveaway)", title, re.IGNORECASE):
                    continue
                if keyword_filter and not TECH_PRODUCT_KEYWORDS.search(f"{title} {desc}"):
                    continue
                items.append({
                    "category": category,
                    "region": region,
                    "source": source_name,
                    "title": title,
                    "url": link,
                    "summary": desc,
                    "metrics": "🎁 限时免费" if category == "freebies" else "",
                    "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                })
                if len(items) >= max_items:
                    break

        if not rss_items:
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            atom_entries = root.findall("atom:entry", ns) or root.findall(".//entry")
            if atom_entries:
                parsed_any = True
                for entry in atom_entries[: max_items * 5]:
                    title_el = _first_elem(entry, ("atom:title",), ns)
                    if title_el is None:
                        title_el = entry.find("title")
                    title = clean_html(title_el.text if title_el is not None else "", max_len=160)

                    link = ""
                    for link_el in entry.findall("atom:link", ns) + entry.findall("link"):
                        rel = link_el.attrib.get("rel", "alternate")
                        href = link_el.attrib.get("href", "").strip()
                        if href and rel in ("alternate", ""):
                            link = href
                            break
                        if href and not link:
                            link = href

                    summary_el = _first_elem(entry, ("atom:summary", "atom:content"), ns)
                    if summary_el is None:
                        summary_el = _first_elem(entry, ("summary", "content"))
                    desc = clean_html(summary_el.text if summary_el is not None else "", max_len=500)

                    pub_el = _first_elem(entry, ("atom:published", "atom:updated"), ns)
                    if pub_el is None:
                        pub_el = _first_elem(entry, ("published", "updated"))
                    pub_dt = parse_datetime(pub_el.text if pub_el is not None else "")
                    if not title or not link:
                        continue
                    if not is_fresh(pub_dt, max_hours=max_hours):
                        continue
                    if free_only and not re.search(r"(100%\s*discount|限免|100%\s*off|giveaway)", title, re.IGNORECASE):
                        continue
                    if keyword_filter and not TECH_PRODUCT_KEYWORDS.search(f"{title} {desc}"):
                        continue
                    items.append({
                        "category": category,
                        "region": region,
                        "source": source_name,
                        "title": title,
                        "url": link,
                        "summary": desc,
                        "metrics": "🎁 限时免费" if category == "freebies" else "",
                        "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                    })
                    if len(items) >= max_items:
                        break
    except Exception:
        item_blocks = re.findall(r"<item>(.*?)</item>", raw, re.DOTALL)
        if item_blocks:
            parsed_any = True
            for block in item_blocks[: max_items * 5]:
                title_m = re.search(r"<title>(.*?)</title>", block, re.DOTALL)
                link_m = re.search(r"<link>(.*?)</link>", block, re.DOTALL)
                desc_m = re.search(r"<description>(.*?)</description>", block, re.DOTALL)
                pub_m = re.search(r"<pubDate>(.*?)</pubDate>", block, re.DOTALL)
                if not (title_m and link_m):
                    continue
                title = clean_html(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", title_m.group(1), flags=re.DOTALL), 160)
                link = clean_html(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", link_m.group(1), flags=re.DOTALL), 300)
                desc = clean_html(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", desc_m.group(1), flags=re.DOTALL), 500) if desc_m else ""
                pub_dt = parse_datetime(pub_m.group(1) if pub_m else "")
                if not is_fresh(pub_dt, max_hours=max_hours):
                    continue
                if free_only and not re.search(r"(100%\s*discount|限免|100%\s*off|giveaway)", title, re.IGNORECASE):
                    continue
                if keyword_filter and not TECH_PRODUCT_KEYWORDS.search(f"{title} {desc}"):
                    continue
                items.append({
                    "category": category,
                    "region": region,
                    "source": source_name,
                    "title": title,
                    "url": link,
                    "summary": desc,
                    "metrics": "🎁 限时免费" if category == "freebies" else "",
                    "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                })
                if len(items) >= max_items:
                    break

    return source_name, parsed_any, items


def fetch_gofans_freebies():
    """抓取 GoFans 果粉限免首页当日 Apple iOS/macOS 正版限免应用。"""
    source_name = "GoFans 果粉限免"
    raw = http_get("https://gofans.cn/", timeout=12)
    if not raw:
        return source_name, False, []
    blocks = re.split(r'<div class="media-content"[^>]*>', raw)[1:]
    if not blocks:
        return source_name, False, []

    items = []
    for block in blocks[:20]:
        chunk = block.split("</div></div></div>")[0]
        href_m = re.search(r'href="(/app/[^"]+)"', chunk)
        title_m = re.search(r"<strong[^>]*>(.*?)</strong>", chunk, re.DOTALL)
        if not (href_m and title_m):
            continue
        app_name = clean_html(title_m.group(1), 100)
        url = f"https://gofans.cn{href_m.group(1)}"
        plat = "macOS" if "Mac_svg" in chunk else "iOS"
        plain = clean_html(re.sub(r"<svg.*?</svg>", " ", chunk, flags=re.DOTALL), 280)
        # 优先只要真正限免（含 Free 或 0.00）
        if "Free" not in plain and "免费" not in plain:
            continue
        # 提取原价（如 Free 168.00）
        price_m = re.search(r"Free\s+(\d+(?:\.\d+)?)", plain)
        orig_price = float(price_m.group(1)) if price_m else 0.0
        # 尝试提取类别（macOS / iOS 后的词）
        cat_m = re.search(r"(?:macOS|iOS)\s+(\S+)", plain)
        app_cat = cat_m.group(1) if cat_m else ""
        price_label = f"原价 ¥{int(orig_price) if orig_price.is_integer() else orig_price} → 限免" if orig_price > 0 else "限时免费"
        items.append((
            orig_price,
            {
                "category": "freebies",
                "region": "cn",
                "source": "GoFans 果粉限免",
                "title": f"[{plat} 限免] {app_name}",
                "url": url,
                "summary": f"{plat} 应用《{app_name}》（分类：{app_cat or '工具/效率'}）今日 App Store 限时免费，{price_label}。详情页提供 App Store 直达链接与历史价格。",
                "metrics": f"🎁 {plat} · {price_label}",
                "published": utc_now().strftime("%Y-%m-%d"),
            },
        ))

    # 按原价从高到低排，高价值工具/效率/视频/摄影类更靠前
    items.sort(key=lambda x: x[0], reverse=True)
    return source_name, True, [x[1] for x in items[:8]]


def fetch_v2ex_node(source_name, node_name, category, max_items=5, filter_noise=True, free_boost=False):
    raw = http_get(f"https://www.v2ex.com/api/topics/show.json?node_name={node_name}", timeout=10)
    if not raw:
        return source_name, False, []
    try:
        topics = json.loads(raw)
        if not isinstance(topics, list):
            return source_name, False, []
        scored = []
        for t in topics[:20]:
            title = clean_html(t.get("title") or "", 150)
            content = clean_html(t.get("content") or "", 420)
            url = t.get("url") or ""
            replies = int(t.get("replies") or 0)
            created_dt = parse_datetime(t.get("created"))
            if not title or not url:
                continue
            if not is_fresh(created_dt, max_hours=72):
                continue
            combined = f"{title} {content}"
            if filter_noise and NOISE_BLOCK_RE.search(combined):
                continue
            is_freebie = bool(re.search(r"(限免|免费|内购|兑换码|送码|白嫖|coupon|折扣|开源)", combined, re.IGNORECASE))
            if free_boost and not is_freebie and not TECH_PRODUCT_KEYWORDS.search(combined):
                continue
            weight = replies + (40 if is_freebie else 0)
            item_cat = "freebies" if (free_boost and is_freebie) else category
            scored.append((
                weight,
                {
                    "category": item_cat,
                    "region": "cn",
                    "source": source_name,
                    "title": title,
                    "url": url,
                    "summary": content or title,
                    "metrics": f"💬 {replies} 讨论" + (" · 🎁 含免费/福利" if is_freebie else ""),
                    "published": created_dt.strftime("%Y-%m-%d %H:%M UTC") if created_dt else "",
                },
            ))
        scored.sort(key=lambda x: x[0], reverse=True)
        return source_name, True, [x[1] for x in scored[:max_items]]
    except Exception as e:
        print(f"[WARN] V2EX {node_name} fetch error: {e}", file=sys.stderr)
        return source_name, False, []


def fetch_qmreader():
    source_name = "QMReader 顶级通讯聚合"
    raw = http_get("https://rss.qiaomu.ai/api/entries", timeout=15)
    if not raw:
        return source_name, False, []
    try:
        data = json.loads(raw)
        entries = data.get("entries", [])
        source_meta = {
            "producthunt": ("Product Hunt", "product", 5),
            "simonwillison": ("Simon Willison", "insight", 2),
            "latentspace": ("Latent Space", "insight", 2),
            "interconnects": ("Interconnects", "insight", 1),
            "oneusefulthing": ("Ethan Mollick", "insight", 2),
            "importai": ("Import AI", "insight", 1),
            "tldrai": ("TLDR AI", "media_en", 2),
            "bensbites": ("Ben's Bites", "media_en", 2),
            "superhuman_ai": ("Superhuman AI", "media_en", 2),
            "aibreakfast": ("AI Breakfast", "media_en", 2),
            "nlp-elvis": ("DAIR.AI / Elvis", "opensource", 2),
            "whytryai": ("Why Try AI", "product", 2),
            "xnews": ("X AI 热闻", "media_en", 2),
            "cogrev-zh": ("Cognitive Revolution", "insight", 1),
            "nopriors-zh": ("No Priors", "insight", 1),
        }
        per_source_count = {}
        items = []
        for e in entries:
            sid = e.get("sourceId", "")
            if sid not in source_meta:
                continue
            label, cat, cap = source_meta[sid]
            if per_source_count.get(sid, 0) >= cap:
                continue
            pub_dt = parse_datetime(e.get("published") or e.get("publishedTs"))
            if not is_fresh(pub_dt):
                continue
            title = clean_html(e.get("titleZh") or e.get("title") or "", 160)
            link = (e.get("link") or "").strip()
            summary = clean_html(e.get("summaryZh") or e.get("summary") or "", 480)
            if not title or not link:
                continue
            per_source_count[sid] = per_source_count.get(sid, 0) + 1
            items.append({
                "category": cat,
                "region": "global",
                "source": label,
                "title": title,
                "url": link,
                "summary": summary,
                "metrics": "",
                "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
            })
        return source_name, True, items
    except Exception as e:
        print(f"[WARN] QMReader parse error: {e}", file=sys.stderr)
        return source_name, False, []


def fetch_github_trending():
    source_name = "GitHub Trending"
    raw = http_get("https://github.com/trending?since=daily", timeout=12)
    if not raw:
        return source_name, False, []
    articles = re.findall(r'<article class="Box-row">(.*?)</article>', raw, re.DOTALL)
    if not articles:
        return source_name, False, []

    items = []
    for art in articles[:10]:
        h2 = re.search(r'<h2[^>]*>.*?href="(/[^"]+)"[^>]*>(.*?)</a>', art, re.DOTALL)
        if not h2:
            continue
        repo = h2.group(1).strip("/")
        desc_m = re.search(r'<p class="col-9[^>]*>(.*?)</p>', art, re.DOTALL)
        desc = clean_html(desc_m.group(1), 400) if desc_m else ""
        stars_m = re.search(r"([\d,]+)\s+stars today", art)
        stars_today = stars_m.group(1) if stars_m else ""
        lang_m = re.search(r'itemprop="programmingLanguage">([^<]+)<', art)
        lang = lang_m.group(1).strip() if lang_m else ""
        metrics = f"⭐ +{stars_today} stars today" if stars_today else ""
        if lang:
            metrics = f"{lang} · {metrics}" if metrics else lang
        items.append({
            "category": "opensource",
            "region": "global",
            "source": "GitHub Trending",
            "title": repo,
            "url": f"https://github.com/{repo}",
            "summary": desc or "今日 GitHub Trending 热门开源仓库",
            "metrics": metrics,
            "published": utc_now().strftime("%Y-%m-%d"),
        })
    return source_name, True, items[:7]


def fetch_hackernews():
    source_name = "Hacker News"
    raw = http_get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=10)
    if not raw:
        return source_name, False, []
    try:
        ids = json.loads(raw)[:26]

        def get_item(sid):
            item_raw = http_get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=6)
            return json.loads(item_raw) if item_raw else None

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(get_item, ids))

        scored = []
        for d in results:
            if not d or d.get("type") != "story":
                continue
            title = (d.get("title") or "").strip()
            url = d.get("url") or f"https://news.ycombinator.com/item?id={d.get('id')}"
            score = int(d.get("score") or 0)
            comments = int(d.get("descendants") or 0)
            if score < 90:
                continue
            is_match = bool(TECH_PRODUCT_KEYWORDS.search(title))
            weight = score + (160 if is_match else 0)
            if not is_match and score < 260:
                continue
            pub_dt = parse_datetime(d.get("time"))
            cat = "product" if "Show HN" in title else ("opensource" if "github.com" in url else "media_en")
            scored.append((
                weight,
                {
                    "category": cat,
                    "region": "global",
                    "source": "Hacker News",
                    "title": title,
                    "url": url,
                    "summary": clean_html(d.get("text") or "", 400)
                    or f"Hacker News 热门讨论（{score} 赞，{comments} 评论，讨论页: https://news.ycombinator.com/item?id={d.get('id')}）",
                    "metrics": f"▲ {score} pts · 💬 {comments}",
                    "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                },
            ))

        scored.sort(key=lambda x: x[0], reverse=True)
        return source_name, True, [x[1] for x in scored[:6]]
    except Exception as e:
        print(f"[WARN] HN fetch error: {e}", file=sys.stderr)
        return source_name, False, []


def fetch_hf_daily_papers():
    source_name = "Hugging Face Daily Papers"
    raw = http_get("https://huggingface.co/api/daily_papers", timeout=12)
    if not raw:
        return source_name, False, []
    try:
        papers = json.loads(raw)
        if not isinstance(papers, list):
            return source_name, False, []
        scored = []
        for p in papers:
            paper = p.get("paper") or {}
            pid = paper.get("id") or ""
            title = clean_html(p.get("title") or paper.get("title") or "", 160)
            summary = clean_html(p.get("summary") or paper.get("summary") or "", 420)
            upvotes = int(paper.get("upvotes") or 0)
            num_comments = int(p.get("numComments") or 0)
            if not pid or not title:
                continue
            scored.append((
                upvotes * 10 + num_comments,
                {
                    "category": "opensource",
                    "region": "global",
                    "source": "HF Daily Papers",
                    "title": title,
                    "url": f"https://huggingface.co/papers/{pid}",
                    "summary": summary,
                    "metrics": f"👍 {upvotes} upvotes" if upvotes > 0 else "Daily Featured Paper",
                    "published": (p.get("publishedAt") or "")[:10],
                },
            ))
        scored.sort(key=lambda x: x[0], reverse=True)
        return source_name, True, [x[1] for x in scored[:3]]
    except Exception as e:
        print(f"[WARN] HF Daily Papers parse error: {e}", file=sys.stderr)
        return source_name, False, []


def fetch_sopilot():
    source_name = "SoPilot X/Twitter AI 热帖"
    raw = http_get("https://sopilot.net/rss/hottweets", timeout=12)
    if not raw:
        return source_name, False, []
    items = []
    try:
        root = ET.fromstring(raw.lstrip("\ufeff \t\r\n"))
        for item in root.findall(".//item"):
            author = clean_html(item.findtext("title", ""), 80)
            pub_dt = parse_datetime(item.findtext("pubDate", ""))
            if not is_fresh(pub_dt, max_hours=36):
                continue
            desc_raw = item.findtext("description", "") or ""
            orig_m = re.search(r"原推链接[:：]\s*(https?://x\.com/\S+)", desc_raw)
            link = orig_m.group(1).strip() if orig_m else ""
            if not link:
                continue
            body = re.split(r"(?:❤️|预测爆火概率|原推链接)", desc_raw)[0]
            body = clean_html(body, 420)
            if len(body) < 25:
                continue
            if NOISE_BLOCK_RE.search(body):
                continue
            if not SOPILOT_TECH_RE.search(body):
                continue
            likes_m = re.search(r"❤️\s*(\d+)", desc_raw)
            views_m = re.search(r"👀\s*(\d+)", desc_raw)
            metrics_parts = []
            if likes_m:
                metrics_parts.append(f"❤️ {likes_m.group(1)}")
            if views_m:
                v = int(views_m.group(1))
                metrics_parts.append(f"👀 {v // 1000}k" if v >= 1000 else f"👀 {v}")
            items.append({
                "category": "x_circle",
                "region": "cn",
                "source": f"X / {author}",
                "title": body[:65] + ("..." if len(body) > 65 else ""),
                "url": link,
                "summary": body,
                "metrics": " · ".join(metrics_parts),
                "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
            })
            if len(items) >= 6:
                break
        return source_name, True, items
    except Exception as e:
        print(f"[WARN] SoPilot parse error: {e}", file=sys.stderr)
        return source_name, False, []


def fetch_dex_weekly():
    """检查 G 组 DEX 周刊（周更，7 天内且未取材才抓正文）。"""
    raw = http_get("https://quaily.com/dingyi/feed/atom", timeout=10)
    if not raw:
        return None
    try:
        root = ET.fromstring(raw.lstrip("\ufeff \t\r\n"))
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entry = root.find("atom:entry", ns)
        if entry is None:
            return None
        title = clean_html(entry.findtext("atom:title", "", ns), 120)
        link_el = entry.find("atom:link", ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        pub_dt = parse_datetime(entry.findtext("atom:published", "", ns))
        if pub_dt and (utc_now() - pub_dt).days > 7:
            print(f"-> DEX 周刊最新一期已超 7 天 ({pub_dt.date()})，跳过")
            return None
        issue_m = re.search(r"/p/(\d+)", link)
        if not issue_m:
            return None
        issue_id = issue_m.group(1)
        for rp in glob.glob("reports/????-??-??.md"):
            try:
                if f"quaily.com/dingyi/p/{issue_id}" in Path(rp).read_text(encoding="utf-8", errors="ignore"):
                    print(f"-> DEX 周刊 #{issue_id} 之前已取材，跳过")
                    return None
            except Exception:
                pass
        page_html = http_get(link, timeout=12) or ""
        article_m = re.search(r"<article[^>]*>(.*?)</article>", page_html, re.DOTALL | re.IGNORECASE)
        body_html = article_m.group(1) if article_m else page_html
        body_with_links = re.sub(
            r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            r" \2 (\1) ",
            body_html,
            flags=re.DOTALL | re.IGNORECASE,
        )
        excerpt = clean_html(body_with_links, max_len=3500)
        return {"title": title, "link": link, "issue": issue_id, "excerpt": excerpt}
    except Exception as e:
        print(f"[WARN] DEX weekly check error: {e}", file=sys.stderr)
        return None


def fetch_appstore_ai_moves(date_str):
    """更新 App Store 5 区快照，仅提取 AI 应用的真实新进榜/排名跃升，彻底屏蔽日常/娱乐噪音。"""
    regions = ["cn", "us", "jp", "gb", "hk"]
    current = {}

    def fetch_region(r):
        url = f"https://rss.applemarketingtools.com/api/v2/{r}/apps/top-free/50/apps.json"
        raw = http_get(url, timeout=10)
        if not raw:
            return r, None
        try:
            data = json.loads(raw)
            items = data.get("feed", {}).get("results", [])
            return r, [{"rank": i + 1, "id": str(app.get("id")), "name": app.get("name", "")} for i, app in enumerate(items)]
        except Exception:
            return r, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for r, apps in ex.map(fetch_region, regions):
            if apps:
                current[r] = apps

    snapshot_path = "reports/appstore-snapshot.json"
    old_regions = {}
    if os.path.exists(snapshot_path):
        try:
            with open(snapshot_path, "r", encoding="utf-8") as f:
                old_regions = json.load(f).get("regions", {})
        except Exception:
            pass

    ai_moves = {}
    for r in regions:
        old_map = {item["id"]: item for item in old_regions.get(r, [])}
        moves = []
        for item in current.get(r, []):
            name = item["name"]
            if not APPSTORE_AI_KEYWORDS.search(name):
                continue
            old_item = old_map.get(item["id"])
            if not old_item:
                moves.append(f"新进榜 #{item['rank']}: {name}")
            elif old_item["rank"] - item["rank"] >= 5:
                moves.append(f"跃升 {old_item['rank']}→{item['rank']}: {name}")
            elif item["rank"] <= 10:
                moves.append(f"Top10 (#{item['rank']}): {name}")
        if moves:
            ai_moves[r] = moves[:5]

    if current:
        try:
            os.makedirs("reports", exist_ok=True)
            with open(snapshot_path, "w", encoding="utf-8") as f:
                json.dump({"date": date_str, "note": "top-free 50", "regions": current}, f, ensure_ascii=False, indent=1)
        except Exception as e:
            print(f"[WARN] Write appstore snapshot failed: {e}", file=sys.stderr)

    return ai_moves


def fetch_all_signals(date_str):
    seen_urls, seen_titles = load_recent_history(date_str)

    # (source_name, url, category, region, max_items, keyword_filter, max_hours, free_only)
    rss_specs = [
        # 1. 顶级 AI 实验室（去掉枯燥的硬件/电厂公关稿源）
        ("OpenAI News", "https://openai.com/news/rss.xml", "labs", "global", 3, False, FRESHNESS_HOURS, False),
        ("Google DeepMind", "https://deepmind.google/blog/rss.xml", "labs", "global", 3, False, FRESHNESS_HOURS, False),
        ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml", "labs", "global", 3, False, FRESHNESS_HOURS, False),
        # 2. 全球一线科技 & AI 媒体
        ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/", "media_en", "global", 5, False, FRESHNESS_HOURS, False),
        ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "media_en", "global", 5, False, FRESHNESS_HOURS, False),
        ("The Decoder", "https://the-decoder.com/feed/", "media_en", "global", 4, False, FRESHNESS_HOURS, False),
        ("MIT Tech Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed", "media_en", "global", 3, False, FRESHNESS_HOURS, False),
        # 3. 宝藏工具 / 剪辑 / 效率 / 新产品（不加窄关键词过滤！）
        ("小众软件 Appinn", "https://www.appinn.com/feed/", "product", "cn", 6, False, 72, False),
        ("异次元软件世界", "https://www.iplaysoft.com/feed", "product", "cn", 4, False, 96, False),
        ("少数派 sspai", "https://sspai.com/feed", "product", "cn", 5, False, 72, False),
        ("Product Hunt", "https://www.producthunt.com/feed", "product", "global", 5, False, 72, False),
        ("AlternativeTo News", "https://alternativeto.net/news/feed/", "product", "global", 4, False, 72, False),
        # 4. 正版软件限免 / 100% 免费福利
        ("SharewareOnSale", "https://sharewareonsale.com/feed", "freebies", "global", 5, False, 48, True),
        ("GiveawayOfTheDay", "https://www.giveawayoftheday.com/feed/", "freebies", "global", 3, False, 48, False),
        # 5. 中文一线科技 / AI / 数码快讯
        ("量子位", "https://www.qbitai.com/feed", "media_zh", "cn", 5, False, FRESHNESS_HOURS, False),
        ("爱范儿 ifanr", "https://www.ifanr.com/feed", "media_zh", "cn", 5, False, FRESHNESS_HOURS, False),
        ("IT之家", "https://www.ithome.com/rss/", "media_zh", "cn", 6, True, 36, False),
        ("蓝点网", "https://www.landiannews.com/feed", "media_zh", "cn", 5, False, FRESHNESS_HOURS, False),
        ("极客公园", "https://www.geekpark.net/rss", "media_zh", "cn", 4, True, FRESHNESS_HOURS, False),
        ("宝玉的分享", "https://baoyu.io/feed.xml", "media_zh", "cn", 3, False, 72, False),
    ]

    total_planned = len(rss_specs) + 8
    print(f"-> 并发扫描 {total_planned} 个全领域信源（全球/中文科技、宝藏软件、限免羊毛、GitHub、Product Hunt、X 热帖等）...")

    sources_ok = []
    sources_failed = []
    raw_signals = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        futures = [ex.submit(fetch_rss_feed, *args) for args in rss_specs]
        qm_future = ex.submit(fetch_qmreader)
        gh_future = ex.submit(fetch_github_trending)
        hn_future = ex.submit(fetch_hackernews)
        hf_future = ex.submit(fetch_hf_daily_papers)
        sp_future = ex.submit(fetch_sopilot)
        gofans_future = ex.submit(fetch_gofans_freebies)
        v2_create_future = ex.submit(fetch_v2ex_node, "V2EX 分享创造", "create", "product", 5, True, False)
        v2_deals_future = ex.submit(fetch_v2ex_node, "V2EX 优惠/限免", "deals", "freebies", 4, True, True)
        dex_future = ex.submit(fetch_dex_weekly)
        app_future = ex.submit(fetch_appstore_ai_moves, date_str)

        all_source_futures = [
            gofans_future,
            v2_create_future,
            v2_deals_future,
        ] + futures + [
            qm_future,
            gh_future,
            hn_future,
            hf_future,
            sp_future,
        ]
        qm_ok = False
        for fut in all_source_futures:
            try:
                name, ok, items = fut.result()
                if fut is qm_future:
                    qm_ok = ok
                if ok:
                    sources_ok.append(name)
                    raw_signals.extend(items)
                else:
                    sources_failed.append(name)
            except Exception as e:
                print(f"[WARN] Source future failed: {e}", file=sys.stderr)

        if not qm_ok:
            name, ok, items = fetch_rss_feed(
                "Simon Willison", "https://simonwillison.net/atom/everything/", "insight", "global", 3, False
            )
            if ok:
                sources_ok.append(name)
                raw_signals.extend(items)

        dex_item = dex_future.result()
        ai_app_moves = app_future.result()

    # 去重（跨天 + 当日跨源）
    deduped = []
    batch_urls = set()
    batch_titles = set()
    dropped_history = 0

    for item in raw_signals:
        nu = normalize_url(item.get("url", ""))
        nt = normalize_title(item.get("title", ""))
        if not nu:
            continue
        if nu in seen_urls or (nt and nt in seen_titles):
            dropped_history += 1
            continue
        if nu in batch_urls or (nt and nt in batch_titles):
            continue
        batch_urls.add(nu)
        if nt:
            batch_titles.add(nt)
        deduped.append(item)

    # 按板块均衡采样，确保「中文科技 + 全球热点 + 宝藏工具 + 限免羊毛 + 开源前沿」都有充足好料
    quotas = {
        "media_zh": 18,
        "product": 18,
        "freebies": 14,
        "media_en": 12,
        "labs": 8,
        "opensource": 12,
        "insight": 8,
        "x_circle": 6,
    }
    buckets = {k: [] for k in quotas}
    overflow = []
    for item in deduped:
        cat = item.get("category", "media_en")
        if cat in buckets and len(buckets[cat]) < quotas[cat]:
            buckets[cat].append(item)
        else:
            overflow.append(item)

    selected = []
    for cat in ("media_zh", "labs", "media_en", "product", "freebies", "opensource", "insight", "x_circle"):
        selected.extend(buckets[cat])

    if len(selected) < 85:
        selected.extend(overflow[: 85 - len(selected)])

    for idx, item in enumerate(selected, 1):
        item["id"] = f"S{idx:02d}"

    stats = {
        "sources_ok": sources_ok,
        "sources_failed": sources_failed,
        "total_sources": len(sources_ok) + len(sources_failed),
        "raw_count": len(raw_signals),
        "dropped_history": dropped_history,
        "candidate_count": len(selected),
    }
    print(
        f"-> 抓取完成: 成功 {len(sources_ok)}/{stats['total_sources']} 个信源 | "
        f"原始 {len(raw_signals)} 条 | 过滤历史重复 {dropped_history} 条 | "
        f"入池精选候选 {len(selected)} 条"
    )
    return ai_app_moves, selected, dex_item, stats


# ---------------------------------------------------------------------------
# Gemini 结构化 JSON 推理
# ---------------------------------------------------------------------------

def call_gemini_json(prompt, api_key, max_retries=3):
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    def build_payload(use_thinking_budget=True):
        gen_cfg = {
            "temperature": 0.5,
            "maxOutputTokens": 16384,
            "responseMimeType": "application/json",
        }
        if use_thinking_budget and "2.5" in model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 1024}
        return {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }

    use_thinking = True
    for attempt in range(1, max_retries + 1):
        payload = build_payload(use_thinking_budget=use_thinking)
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120, context=SSL_CTX) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                candidate = (res_data.get("candidates") or [{}])[0]
                finish_reason = candidate.get("finishReason", "")
                parts = candidate.get("content", {}).get("parts", [])
                text_parts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
                text = "\n".join(text_parts).strip()
                if not text and parts:
                    text = parts[-1].get("text", "").strip()
                if finish_reason == "MAX_TOKENS":
                    print("[WARN] Gemini 响应触及 MAX_TOKENS", file=sys.stderr)
                return parse_json_response(text)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")
            except Exception:
                pass
            print(f"[WARN] HTTP {e.code} on attempt {attempt}:\n{err_body[:600]}", file=sys.stderr)
            if e.code == 400 and use_thinking and "thinkingConfig" in err_body:
                use_thinking = False
                continue
            if e.code in (429, 500, 503) and attempt < max_retries:
                wait_sec = attempt * 15
                print(f"-> 遇到配额或服务波动，等待 {wait_sec} 秒后重试...")
                time.sleep(wait_sec)
            else:
                raise
        except json.JSONDecodeError as e:
            print(f"[WARN] JSON 解析失败 (attempt {attempt}): {e}", file=sys.stderr)
            if attempt >= max_retries:
                raise
            time.sleep(5)


def parse_json_response(text):
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


def build_prompt(date_str, signals, dex_item, ai_app_moves):
    dex_block = ""
    if dex_item:
        dex_block = f"""
### 本周 DEX 设计周刊新刊（可选加餐，仅当有真正惊艳的产品交互/设计工具时选 1-2 条填入 design，否则省略）：
- 期号：#{dex_item['issue']}
- 链接：{dex_item['link']}
- 正文摘录：{dex_item['excerpt']}
"""

    app_block = (
        json.dumps(ai_app_moves, ensure_ascii=False, indent=1)
        if ai_app_moves
        else "（今日无显著 AI 应用榜单异动，appstore_ai_note 请留空字符串）"
    )

    return f"""你是一位品味极佳的科技/数码/效率/AI 早报主编（风格类似「少数派 + 爱范儿早报 + 小众软件 + 顶级科技快讯」的精华结合体）。
今天是 {date_str}。你的唯一目标是：**写出让读者每天早上刷到就眼前一亮、忍不住想点开试玩、领限免、转发给朋友的高密度早报**！

### 选材偏好（极其重要！站在真实读者的阅读欲望挑内容）
1. **精选 12~15 条**真正有趣、有用、有聊头的内容，国内外均衡（中文一手热点与全球最新动态都要有，各占 40%~60% 均可）：
   - **一定要选读者真正有感的东西**：大厂重磅新模型/新功能、爆火的剪视频/修图/音频/效率/写作新软件、独立开发者做的好玩神器、**正版 App 限时免费 / 内购免费 / 免费羊毛**、GitHub 爆火开源工具、苹果/谷歌/微软/数码消费电子大新闻、AI 有趣玩法与真实翻车瓜。
   - **坚决淘汰枯燥无聊的通稿**：像“某地建天然气电厂”、“某公司追加建厂投资”、“服务器机架互联架构”、“某行业杂志发刊预告”、“某企业高管例行发言”、“纯学术无实操价值的冷门论文”——除非是颠覆全行业的特大新闻，否则**一律丢弃**！
   - **同一事件多源只留 1 条**信息量最全的，绝不重复。
2. **严格按 5 大核心栏目组织**（使用下方指定 `key`）：
   - `headline`（🔥 全球 & 中文科技热闻，3~4 条）：今天全球和中文科技/AI/数码圈最值得聊的头条大事件或爆火新闻。
   - `product`（🎬 宝藏工具 & 新鲜产品，3~4 条）：**重点挖掘**最新出的剪视频、修图、音视频处理、效率神器、AI 新产品、跨平台工具、独立开发好玩小软件（告诉读者它是干嘛的、好用在哪）。
   - `freebies`（🎁 今日限免 & 福利羊毛，2~4 条）：从候选池的限免/优惠条目中，**挑出真正实用、原价高、值得顺手领的 App 限免 / 内购免费 / 正版软件赠送 / 免费额度福利**（优先挑摄影录像、效率工具、影音处理、实用小工具，拒绝凑数垃圾软件；明确写清 **平台 + 原价 → 免费**）。如果今天确实一条值得领的都没有再省略。
   - `opensource`（🛠️ 开源神器 & 前沿玩法，2~3 条）：GitHub 今日星标飙升的实用开源项目、Hacker News / X 圈一线高赞工具或神仙工作流。
   - `insight`（🧠 深度好玩 & 值得一看，1~2 条，宁缺毋滥）：有意思的深度观察、科技圈热议话题、避坑指南或好玩的复古/创意项目。
   - `design`（🎨 设计与体验，0~2 条）：仅当下方有 DEX 周刊新刊且有高价值内容时填写，否则省略。

### 写作风格铁律（决定读者想不想点开！）
1. **像靠谱懂行的朋友聊天，说人话、直接给干货**：
   - `summary`（2~3 句，70~130 字）：讲清「这东西具体能干嘛 / 发生了什么 / 关键亮点或价格（如原价 ¥168 今日限免、GitHub 一天暴涨 1400 Star、免费开源支持 Mac/Win 等）」。
   - `takeaway`（1 句，25~60 字）：**让人想立刻点开的一句话看点**——比如“剪视频/转格式刚需，原价 148 元今天 0 元白嫖，手慢无”、“把 PopClip + Paste + Bartender 三合一还免费开源，Mac 党直接省几百块”、“终于不用装虚拟机就能在 Windows 上跑 Mac 应用了”。
2. **严禁八股公文和强行拔高**：
   - **绝对禁止**出现「对我们……具有重要参考价值」「为我们提供了新思路」「标志着……迈向新阶段」「赋能千行百业」「多维度进展」「值得持续关注」「推动行业高质量发展」等任何 AI 公文废话！
   - **绝对禁止**强行往任何特定公司或垂直行业（如建筑、楼宇、设施管理等）硬凑！
3. **严格忠于素材**：每条必须填写对应的 `signal_id`（如 `S05`）并原样使用素材里的 `url`（DEX 周刊条目填 `DEX`）；绝不编造价格、功能或链接。

### 严格 JSON 输出格式
请直接输出一个合法的 JSON 对象（不要包含任何多余说明文字）：
{{
  "headline": "今日最吸睛的一句话封面导语（16~30 字，点出今天最让人想点开的 1~2 件事）",
  "tldr": [
    "必看 1：具体事件/工具/限免 + 核心亮点（28~55 字）",
    "必看 2：具体事件/工具/限免 + 核心亮点（28~55 字）",
    "必看 3：具体事件/工具/限免 + 核心亮点（28~55 字）"
  ],
  "sections": [
    {{
      "key": "headline",
      "items": [
        {{
          "signal_id": "S01",
          "title": "自然吸睛的中文标题（保留核心产品/软件英文名）",
          "source": "信源名称",
          "tags": ["标签1", "标签2"],
          "summary": "2~3 句具体干货摘要（包含关键功能、数据或原价/平台）。",
          "takeaway": "1 句接地气的看点/种草理由，让人立刻想点开。",
          "url": "https://..."
        }}
      ]
    }}
  ],
  "appstore_ai_note": "可选：若下方有值得关注的 AI 应用榜单大动静，用 1 句概括；没有就返回空字符串"
}}

### 今日候选素材池（共 {len(signals)} 条，已做近 7 天去重与时效过滤）：
{json.dumps(signals, ensure_ascii=False, indent=1)}
{dex_block}
### App Store AI 应用榜单参考（仅作补充，无大动静可不写）：
{app_block}
"""


# ---------------------------------------------------------------------------
# 校验与确定性渲染（完整版 Markdown + 钉钉精简版 Markdown）
# ---------------------------------------------------------------------------

def sanitize_and_ground(data, signals, dex_item):
    """校验模型输出 JSON，并将每条 URL 锚定回真实抓取到的候选链接，杜绝幻觉。"""
    sig_map = {s["id"]: s for s in signals}
    valid_urls = {s["url"] for s in signals}

    headline = str(data.get("headline") or "").strip()
    tldr = [str(x).strip() for x in (data.get("tldr") or []) if str(x).strip()][:4]
    appstore_ai_note = str(data.get("appstore_ai_note") or "").strip()

    raw_sections = data.get("sections") or []
    grouped = {k: [] for k, _ in SECTION_SPECS}
    seen_item_urls = set()

    total_items = 0
    global_items = 0
    used_sources = set()

    for sec in raw_sections:
        key = str(sec.get("key") or "").strip().lower()
        if key not in grouped:
            continue
        if key == "design" and not dex_item:
            continue

        for raw_item in sec.get("items") or []:
            sid = str(raw_item.get("signal_id") or "").strip()
            title = str(raw_item.get("title") or "").strip()
            summary = str(raw_item.get("summary") or "").strip()
            takeaway = str(raw_item.get("takeaway") or "").strip()
            url = str(raw_item.get("url") or "").strip()
            source = str(raw_item.get("source") or "").strip()
            tags = [str(t).strip() for t in (raw_item.get("tags") or []) if str(t).strip()][:3]

            if not title or (not summary and not takeaway):
                continue

            if sid in sig_map:
                orig = sig_map[sid]
                url = orig["url"]
                if not source:
                    source = orig["source"]
                region = orig["region"]
                metrics = orig.get("metrics", "")
            elif key == "design" and dex_item:
                if not url.startswith("http"):
                    url = dex_item["link"]
                if not source:
                    source = f"DEX 周刊 #{dex_item['issue']}"
                region = "cn"
                metrics = ""
            else:
                matched = next((s for s in signals if normalize_url(s["url"]) == normalize_url(url)), None)
                if matched:
                    url = matched["url"]
                    source = source or matched["source"]
                    region = matched["region"]
                    metrics = matched.get("metrics", "")
                elif url in valid_urls:
                    region = "global"
                    metrics = ""
                else:
                    print(f"[WARN] 丢弃无法锚定真实信源的条目: {title} ({sid} / {url})", file=sys.stderr)
                    continue

            nu = normalize_url(url)
            if nu in seen_item_urls:
                continue
            seen_item_urls.add(nu)

            grouped[key].append({
                "title": title,
                "source": source,
                "tags": tags,
                "summary": summary,
                "takeaway": takeaway,
                "url": url,
                "region": region,
                "metrics": metrics,
            })

            if key != "design":
                total_items += 1
                if region == "global":
                    global_items += 1
            used_sources.add(source)

    ordered_sections = []
    for key, sec_title in SECTION_SPECS:
        if grouped[key]:
            ordered_sections.append({
                "key": key,
                "title": sec_title,
                "items": grouped[key],
            })

    if total_items == 0:
        raise ValueError("模型未产出任何可校验的有效条目")

    global_pct = round(global_items * 100 / total_items) if total_items else 0
    return {
        "headline": headline,
        "tldr": tldr,
        "sections": ordered_sections,
        "appstore_ai_note": appstore_ai_note,
        "total_items": total_items,
        "global_pct": global_pct,
        "used_sources_count": len(used_sources),
    }


def render_full_markdown(date_str, report, dex_item, stats):
    """确定性渲染 reports/YYYY-MM-DD.md（兼容网页站 build_site.py 与邮件 md2html.py）。"""
    lines = [
        f"# AI Daily Radar · {date_str}",
        f"> 共 {report['total_items']} 条精选 ｜ 扫描 {len(stats['sources_ok'])}/{stats['total_sources']} 个信源 ｜ 全球信源占比 {report['global_pct']}%",
        "",
    ]

    lines.append("## 📌 今日必看 (TL;DR)")
    if report["headline"]:
        lines.append(f"**今日主旋律**：{report['headline']}")
        lines.append("")
    for bullet in report["tldr"]:
        lines.append(f"- {bullet}")
    lines.append("")

    for sec in report["sections"]:
        lines.append(f"## {sec['title']}")
        if sec["key"] == "design" and dex_item:
            lines.append(f"> 本期来源：[DEX 周刊 #{dex_item['issue']}]({dex_item['link']})")
            lines.append("")

        for it in sec["items"]:
            tag_str = " · ".join(f"`{t}`" for t in it["tags"])
            meta_parts = [it["source"]]
            if it.get("metrics"):
                meta_parts.append(it["metrics"])
            meta_str = " ｜ ".join(p for p in meta_parts if p)

            lines.append(f"### {it['title']}")
            if meta_str or tag_str:
                info_line = f"> 来源：{meta_str}" + (f" ｜ {tag_str}" if tag_str else "")
                lines.append(info_line)
            if it["summary"]:
                lines.append(f"摘要：{it['summary']}")
            if it["takeaway"]:
                lines.append(f"看点：{it['takeaway']}")
            lines.append(f"链接：{it['url']}")
            lines.append("")

    if report["appstore_ai_note"]:
        lines.append("## 📱 AI 应用榜单速览")
        lines.append(report["appstore_ai_note"])
        lines.append("")

    lines.append("## 📡 信源扫描概况")
    lines.append(
        f"- 本期共扫描 **{len(stats['sources_ok'])}/{stats['total_sources']}** 个信源，"
        f"抓取原始信号 {stats['raw_count']} 条，自动过滤近 {HISTORY_DEDUP_DAYS} 天重复 {stats['dropped_history']} 条，"
        f"从 {stats['candidate_count']} 条新鲜候选中精选 {report['total_items']} 条。"
    )
    if stats["sources_ok"]:
        lines.append(f"- 正常获取：{', '.join(stats['sources_ok'])}")
    if stats["sources_failed"]:
        lines.append(f"- 本日未获取：{', '.join(stats['sources_failed'])}")
    if not dex_item:
        lines.append("- DEX 周刊：本周暂无新刊或本期已取材")
    lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_dingtalk_markdown(date_str, report, dex_item, stats):
    """直接从结构化数据渲染钉钉群版 Markdown，彻底告别正则解析崩坏，每条均可直接点开。"""
    lines = [
        f"## 📡 AI & 科技早报 · {date_str}",
        f"> 共 {report['total_items']} 条精选 ｜ 扫描 {len(stats['sources_ok'])}/{stats['total_sources']} 源 ｜ 全球占比 {report['global_pct']}%",
        "",
    ]

    if report["headline"]:
        lines.append(f"**今日主旋律**：{report['headline']}")
        lines.append("")

    if report["tldr"]:
        lines.append("### 📌 今日必看")
        for bullet in report["tldr"]:
            lines.append(f"- {bullet}")
        lines.append("")

    for sec in report["sections"]:
        lines.append(f"### {sec['title']}")
        if sec["key"] == "design" and dex_item:
            lines.append(f"> 本期来源：[DEX 周刊 #{dex_item['issue']}]({dex_item['link']})")
        for it in sec["items"]:
            blurb = it["takeaway"] or it["summary"]
            src_badge = f"（{it['source']}）" if it["source"] else ""
            # 防止标题内的半角中括号破坏钉钉 Markdown 链接解析
            safe_title = it["title"].replace("[", "【").replace("]", "】")
            lines.append(f"- **[{safe_title}]({it['url']})**{src_badge} — {blurb}")
        lines.append("")

    if report["appstore_ai_note"]:
        lines.append("### 📱 AI 应用榜单速览")
        lines.append(report["appstore_ai_note"])
        lines.append("")

    lines.append(
        f"> 完整日报:https://github.com/nengzong/ai-daily-radar/blob/main/reports/{date_str}.md (需仓库权限)"
    )

    text = "\n".join(lines).strip() + "\n"
    if len(text.encode("utf-8")) > 15000:
        print("[WARN] 钉钉版略长，请留意字节上限", file=sys.stderr)
    return text


def main():
    dry_run = os.environ.get("DRY_RUN_FETCH_ONLY") == "1"
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not dry_run and not api_key:
        print("[ERROR] GEMINI_API_KEY environment variable not set!", file=sys.stderr)
        sys.exit(1)

    today_str = os.environ.get("RADAR_DATE") or datetime.datetime.now().strftime("%Y-%m-%d")
    print(f"=== 开始生成 AI Daily Radar 日报 ({today_str}) ===")

    ai_app_moves, signals, dex_item, stats = fetch_all_signals(today_str)
    if not signals:
        print("[ERROR] 所有信源均未抓到有效候选信号，终止生成", file=sys.stderr)
        sys.exit(1)

    if dry_run:
        print("\n=== DRY_RUN_FETCH_ONLY 模式：各板块候选预览 ===")
        by_cat = {}
        for s in signals:
            by_cat.setdefault(s["category"], []).append(s)
        for cat, items in by_cat.items():
            print(f"\n[{cat}] ({len(items)} 条)")
            for s in items[:4]:
                print(f"  {s['id']} ({s['source']}): {s['title']} {s['metrics']}")
        if dex_item:
            print(f"\nDEX 周刊新刊: #{dex_item['issue']} {dex_item['title']}")
        if ai_app_moves:
            print(f"\nApp Store AI 异动: {json.dumps(ai_app_moves, ensure_ascii=False)}")
        return

    try:
        print("-> 正在调用 Gemini 输出结构化 JSON 精选日报...")
        prompt = build_prompt(today_str, signals, dex_item, ai_app_moves)
        raw_json = call_gemini_json(prompt, api_key)
        report = sanitize_and_ground(raw_json, signals, dex_item)

        full_md = render_full_markdown(today_str, report, dex_item, stats)
        dingtalk_md = render_dingtalk_markdown(today_str, report, dex_item, stats)

        os.makedirs("reports", exist_ok=True)
        full_path = f"reports/{today_str}.md"
        dingtalk_path = f"reports/{today_str}.dingtalk.md"

        with open(full_path, "w", encoding="utf-8") as f:
            f.write(full_md)
        with open(dingtalk_path, "w", encoding="utf-8") as f:
            f.write(dingtalk_md)

        print(
            f"[SUCCESS] 成功写入 {full_path} ({os.path.getsize(full_path)} 字节) "
            f"和 {dingtalk_path} ({os.path.getsize(dingtalk_path)} 字节)，共 {report['total_items']} 条精选"
        )
    except Exception as e:
        print(f"[ERROR] 日报生成失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
