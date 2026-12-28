# -*- coding: utf-8 -*-
# GetAV TVBox Spider
# 作者：海豚佬
"""
结构（2026-12-19 实测 getav.co/zh，免登录直取）：
- 一级分类：最新 latest / 热门 hot / 新片上市 new-releases / 无码 uncensored /
  有码 censored / 中文字幕 subtitle / 4K，列表 ?page=<n>，每页 40 条（热门 24）
- 卡片 /zh/videos/<番号小写>，封面 static.worldstatic.com avif，备注为时长
- 详情页 RSC 数据内含播放源 deliveries：type=raw_1080p/720p/480p/240p/4k（原片）、
  uc-u_*（AI去码），url 为 HLS m3u8（AES-128，分片免 Referer，实测 206）；
  previewVideoUrl 是预览片，不取。免登录、无需会员即可取到完整流
- 搜索 /zh/search?q=<关键词>&page=<n>
未验证：多分集（totalParts>1）时各集源的对应关系、字幕源 type 命名。
"""
import sys
import re
import json
from urllib.parse import quote

try:
    import requests
except Exception:
    requests = None

AUTHOR = "海豚佬"

# 双壳兼容基类（OK影视/影视仓严格按 base.spider 反射检查，纯独立类判无数据）
try:
    sys.path.append("..")
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self):
            return ""

        def localProxy(self, param=None, *args, **kwargs):
            return [404, "text/plain", b"", None]

        def init(self, extend=""):
            return self

        def destroy(self):
            return None


class Spider(_BaseSpider):
    AUTHOR = "海豚佬"
    host = "https://getav.co"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://getav.co/zh",
    }
    CLASSES = [("latest", "最新"), ("hot", "热门"), ("new-releases", "新片上市"),
               ("uncensored", "无码"), ("censored", "有码"), ("subtitle", "中文字幕"),
               ("4k", "4K"), ("series", "系列"), ("studios", "片商"),
               ("directors", "导演")]
    _session = None

    def __init__(self, *args, **kwargs):
        try:
            _BaseSpider.__init__(self)
        except Exception:
            pass
        self.name = "GetAV"
        self.headers = self.header

    def init(self, extend=""):
        try:
            ext = json.loads(extend) if isinstance(extend, str) and extend else extend
            if isinstance(ext, dict) and ext.get("host"):
                self.host = str(ext["host"]).rstrip("/")
        except Exception:
            pass
        return self

    def destroy(self):
        return None

    def action(self, action):
        return ""

    def getName(self):
        return "GetAV"

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4)(\?|$)", url or "", re.I)) or "deliveries" in (url or "")

    def manualVideoCheck(self):
        return False

    def _get(self, url):
        if url.startswith("/"):
            url = self.host + url
        for _ in range(3):
            try:
                if requests:
                    if self._session is None:
                        self._session = requests.Session()
                    r = self._session.get(url, headers=self.header, timeout=25)
                    text = r.content.decode("utf-8", "ignore")
                else:
                    import urllib.request, http.cookiejar
                    if self._session is None:
                        self._session = urllib.request.build_opener(
                            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
                    req = urllib.request.Request(url, headers=self.header)
                    text = self._session.open(req, timeout=25).read().decode("utf-8", "ignore")
                if len(text) > 3000:
                    return text
            except Exception:
                continue
        return ""

    def _covers(self, html):
        """页面懒加载：只有前几张有 <img>，其余是占位 div。
        全量封面在 RSC 数据里（"img":null,"localImg":"/images/cover/xxx.jpg"）。"""
        s = html.replace('\\"', '"').replace('\\/', '/')
        out = {}
        for m in re.finditer(r'"id":"([^"]+)"', s):
            vid = m.group(1).lower()
            seg = s[m.start():m.start() + 700]
            mi = re.search(r'"img":(null|"[^"]*")', seg)
            ml = re.search(r'"localImg":(null|"[^"]*")', seg)
            if not mi and not ml:
                continue
            img = mi.group(1) if mi else 'null'
            loc = ml.group(1) if ml else 'null'
            val = ""
            if img != "null":
                val = img.strip('"')
            elif loc != "null":
                val = loc.strip('"')
            if val:
                out[vid] = val if val.startswith("http") else self.host + val
        return out

    @staticmethod
    def _txt(s):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()

    def _items(self, html):
        # 每卡两个链接：封面链接（仅前几张有 img，其余懒加载占位）+ 标题链接（h3 title）
        covers = self._covers(html)
        found, order = {}, []
        for m in re.finditer(r'href="(/zh/videos/([a-z0-9\-]+))"(.*?)</a>', html, re.S):
            href, vid, inner = m.group(1), m.group(2), m.group(3)
            if vid not in found:
                found[vid] = {"vod_id": href, "vod_name": "", "vod_pic": "", "vod_remarks": ""}
                order.append(vid)
            item = found[vid]
            img = re.search(r'<img[^>]+src="([^"]+)"[^>]+alt="([^"]*)"', inner)
            if img:
                item["vod_pic"] = img.group(1).replace("&amp;", "&")
                item["vod_name"] = item["vod_name"] or img.group(2)
            h3 = re.search(r'<h3[^>]+title="([^"]*)"', inner)
            if h3:
                item["vod_name"] = h3.group(1)
            dur = re.search(r"(\d+:\d{2}:\d{2}|\d+:\d{2})", self._txt(inner))
            if dur and not item["vod_remarks"]:
                item["vod_remarks"] = dur.group(1)
        out = []
        for vid in order:
            item = found[vid]
            if not item["vod_name"]:
                item["vod_name"] = vid.upper()
            if not item["vod_pic"]:
                item["vod_pic"] = covers.get(vid.lower(), "")
            out.append(item)
        return out

    @staticmethod
    def _pagecount(html):
        pages = [int(x) for x in re.findall(r"page=(\d+)", html)]
        return max(pages) if pages else 1

    def homeContent(self, filter=None, *args, **kwargs):
        cats = [{"type_id": s, "type_name": n, "land": 1, "ratio": 1.78}
                for s, n in self.CLASSES]
        return {"class": cats, "list": self.homeVideoContent()["list"]}

    def homeVideoContent(self):
        return {"list": self._items(self._get("/zh/latest?sort=uploadDate&page=1"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None, *args, **kwargs):
        if tid == "latest":
            path = "/zh/latest?sort=uploadDate&page=%s" % pg
        else:
            path = "/zh/%s?page=%s" % (tid, pg)
        html = self._get(path)
        items = self._items(html)
        pc = self._pagecount(html)
        return {"list": items, "page": int(pg), "pagecount": pc,
                "limit": 40, "total": 40 * pc}

    def _sources(self, html):
        """RSC deliveries: type -> url（同 type 取首个）"""
        out = {}
        for typ, url in re.findall(r'\\"type\\":\\"([^"]+)\\",\\"url\\":\\"(https:[^"]+)\\"', html):
            if typ not in out and "preview" not in url:
                out[typ] = url.replace("\\/", "/")
        if not out:  # 非转义形态兜底
            for typ, url in re.findall(r'"type":"([^"]+)","url":"(https:[^"]+)"', html):
                if typ not in out and "preview" not in url:
                    out[typ] = url
        return out

    def detailContent(self, ids, *args, **kwargs):
        href = ids[0] if isinstance(ids, (list, tuple)) else str(ids)
        html = self._get(href)
        title_m = re.search(r"<title>([^<]+)</title>", html)
        name = self._txt(title_m.group(1)).split("|")[0].strip() if title_m else href
        pic_m = re.search(r'<img[^>]+src="(https://static\.worldstatic\.com/[^"]+)"', html)
        srcs = self._sources(html)
        groups = {}
        for typ in srcs:
            prefix, _, quality = typ.rpartition("_")
            groups.setdefault(prefix or typ, []).append((quality, typ))
        line_names = {"raw": "原片", "uc-u": "AI去码", "uc": "AI去码", "cn": "中字"}
        order = {"4k": 0, "1080p": 1, "720p": 2, "480p": 3, "240p": 4}
        froms, urls = [], []
        for prefix in sorted(groups, key=lambda p: 0 if p == "raw" else 1):
            eps = sorted(groups[prefix], key=lambda x: order.get(x[0], 9))
            froms.append(line_names.get(prefix, prefix))
            urls.append("#".join("%s$%s|%s" % (q, href, typ) for q, typ in eps))
        if not froms:
            froms, urls = ["播放"], ["正片$%s|" % href]
        vod = {"vod_id": href, "vod_name": name,
               "vod_pic": pic_m.group(1).replace("&amp;", "&") if pic_m else "",
               "vod_remarks": "", "vod_content": "",
               "vod_play_from": "$$$".join(froms), "vod_play_url": "$$$".join(urls)}
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        html = self._get("/zh/search?q=%s&page=%s" % (quote(key), pg))
        items = self._items(html)
        pc = self._pagecount(html)
        return {"list": items, "page": int(pg), "pagecount": pc,
                "limit": 40, "total": 40 * pc}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        href, _, typ = id.partition("|")
        html = self._get(href)  # 现取，源地址带签名时效
        srcs = self._sources(html)
        url = srcs.get(typ) or (next(iter(srcs.values())) if srcs else "")
        if url:
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": self.header["User-Agent"],
                               "Referer": self.host + "/"}}
        return {"parse": 1, "playUrl": "", "url": self.host + href,
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]