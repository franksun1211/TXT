# -*- coding: utf-8 -*-
# TG交流群 https://t.me/hshsjk9

import re
import json
import base64
import urllib.parse
import urllib.request


class Spider: 
    HOSTS = ["https://www.tianmei.one", "https://www.94hs.me", "https://www.94mt.me"]
    CATS = [("1", "麻豆视频"), ("2", "91制片厂"), ("3", "天美影院"), ("4", "蜜桃传媒"), ("5", "皇家华人"), ("6", "星空传媒"), ("7", "精东影业"), ("8", "性视界传媒"), ("9", "草莓原创"), ("10", "萝莉社"), ("11", "兔子先生"), ("12", "杏吧原创"), ("13", "HongKongDoll"), ("14", "糖心Vlog"), ("15", "猛料原创"), ("16", "其它传媒"), ("17", "SA国际传媒")]

    def __init__(self):
        self.host = self.HOSTS[0]
        self.header = {"User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"}
        self._ready = False
        try:
            import requests
            self.s = requests.Session()
            self.s.headers.update(self.header)
        except Exception:
            self.s = None
        self.session = self.s
        self.sess = self.s

    def getName(self):
        return "天美影院"

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        return bool(url) and (".m3u8" in url or ".mp4" in url)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def action(self, action):
        return ""

    def getProxyUrl(self):
        return "http://127.0.0.1:9978/proxy?do=py"

    def localProxy(self, param):
        try:
            url = (param or {}).get("url", "")
            if not url:
                return [404, "text/plain", b""]
            req = urllib.request.Request(url, headers=dict(self.header))
            with urllib.request.urlopen(req, timeout=20) as r:
                return [200, r.headers.get_content_type() or "application/octet-stream", r.read()]
        except Exception:
            return [404, "text/plain", b""]

    def init(self, extend=""):
        for h in self.HOSTS:
            html = self._get(h + "/")
            if html and "天美" in html and "box-item" in html:
                self.host = h
                self._ready = True
                return
        self._ready = True

    def _u(self, url):
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return self.host + url
        return url

    def _get(self, url, timeout=25):
        if self.s is not None:
            try:
                r = self.s.get(url, headers=self.header, timeout=timeout)
                if r.encoding is None or r.encoding.lower() in ("iso-8859-1", "ascii"):
                    r.encoding = "utf-8"
                return r.text or ""
            except Exception:
                pass
        try:
            req = urllib.request.Request(url, headers=dict(self.header))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _items(self, html):
        out = []
        seen = set()
        for block in re.split(r'<div class="box-item">', html or "")[1:]:
            try:
                m = re.search(r'class="item-link" href="/index\.php/vod/(?:play|detail)/id/(\d+)(?:/sid/\d+/nid/\d+)?\.html"[^>]*title="([^"]*)"', block)
                if not m:
                    continue
                vid = m.group(1)
                if vid in seen:
                    continue
                seen.add(vid)
                pic = ""
                pm = re.search(r'<img[^>]+src="([^"]+)"', block)
                if pm:
                    pic = self._u(pm.group(1))
                dm = re.search(r'添加时间：<strong><span>([^<]+)</span>', block)
                out.append({"vod_id": vid, "vod_name": m.group(2).strip(), "vod_pic": pic, "vod_remarks": dm.group(1).strip() if dm else ""})
            except Exception:
                continue
        return out

    def _pagecount(self, html, pat, pg, got):
        nums = [int(x) for x in re.findall(pat, html or "")]
        if nums:
            return max(nums)
        return pg + 1 if got >= 30 else pg

    def homeContent(self, filter=False):
        classes = [{"type_id": tid, "type_name": name} for tid, name in self.CATS]
        html = self._get(self.host + "/")
        return {"class": classes, "filters": {}, "list": self._items(html)[:30]}

    def homeVideoContent(self):
        html = self._get(self.host + "/")
        return {"list": self._items(html)[:30]}

    def categoryContent(self, tid, pg, filter=False, extend={}):
        pg = int(pg)
        if pg <= 1:
            url = self.host + "/index.php/vod/type/id/%s.html" % tid
        else:
            url = self.host + "/index.php/vod/type/id/%s/page/%d.html" % (tid, pg)
        html = self._get(url)
        items = self._items(html)
        pc = self._pagecount(html, r"/index\.php/vod/type/id/%s/page/(\d+)\.html" % re.escape(str(tid)), pg, len(items))
        return {"list": items, "page": pg, "pagecount": pc, "limit": 30, "total": pc * 30}

    def searchContent(self, key, quick=False, pg="1"):
        pg = int(pg)
        q = urllib.parse.quote(str(key))
        if pg <= 1:
            url = self.host + "/index.php/vod/search/wd/%s.html" % q
        else:
            url = self.host + "/index.php/vod/search/page/%d/wd/%s.html" % (pg, q)
        html = self._get(url)
        items = self._items(html)
        pc = self._pagecount(html, r"/index\.php/vod/search/page/(\d+)/wd/", pg, len(items))
        return {"list": items, "page": pg, "pagecount": pc, "limit": 30, "total": pc * 30}

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        html = self._get(self.host + "/index.php/vod/detail/id/%s.html" % vid)
        name = ""
        pic = ""
        groups = {}
        if html:
            tm = re.search(r"<title>([^<]+)</title>", html)
            if tm:
                name = re.sub(r"(详情介绍|在线观看|高清在线).*$", "", tm.group(1)).replace(" - 天美影院", "").strip()
            for pm in re.finditer(r'<img[^>]+src="([^"]+)"', html):
                u = pm.group(1)
                if "histats" in u or u.endswith(".gif"):
                    continue
                pic = self._u(u)
                break
            for m in re.finditer(r'href="(/index\.php/vod/play/id/%s/sid/(\d+)/nid/(\d+)\.html)"[^>]*>([^<]*)</a>' % re.escape(vid), html):
                label = m.group(4).strip()
                if not label or label == "立即播放":
                    continue
                groups.setdefault(m.group(2), []).append((int(m.group(3)), label, self._u(m.group(1))))
        froms = []
        urls = []
        for sid in sorted(groups.keys(), key=lambda x: int(x)):
            eps = sorted(groups[sid], key=lambda x: x[0])
            froms.append("天美" + sid)
            urls.append("#".join("%s$%s" % (label, u) for _, label, u in eps))
        if not urls:
            froms = ["天美1"]
            urls = ["第1集$" + self.host + "/index.php/vod/play/id/%s/sid/1/nid/1.html" % vid]
        return {"list": [{"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_actor": "", "vod_director": "", "vod_content": name, "vod_play_from": "$$$".join(froms), "vod_play_url": "$$$".join(urls)}]}

    def playerContent(self, flag, ids, vipFlags=None):
        url = str(ids or "")
        out = {"parse": 0, "playUrl": "", "url": "", "header": dict(self.header)}
        if not url:
            return out
        if self.isVideoFormat(url):
            out["url"] = url
            return out
        html = self._get(url)
        if html and "player_aaaa" in html:
            try:
                seg = html[html.index("player_aaaa"):]
                seg = seg[seg.index("=") + 1:].strip()
                j, _ = json.JSONDecoder().raw_decode(seg)
                u = str(j.get("url") or "")
                enc = j.get("encrypt")
                if enc == 1:
                    u = urllib.parse.unquote(u)
                elif enc == 2:
                    try:
                        u = urllib.parse.unquote(base64.b64decode(u).decode("utf-8", "ignore"))
                    except Exception:
                        pass
                if u:
                    out["url"] = self._u(u)
                    out["header"]["Referer"] = self.host + "/"
            except Exception:
                pass
        return out
