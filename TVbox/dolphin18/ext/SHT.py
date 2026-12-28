import re, json, time, base64
try:
    import requests as _requests
except Exception:
    _requests = None
try:
    from Crypto.Cipher import AES as _CryptoAES
except Exception:
    _CryptoAES = None

_SBOX = []
_INV_SBOX = [0] * 256
_MUL9 = [0] * 256
_MUL11 = [0] * 256
_MUL13 = [0] * 256
_MUL14 = [0] * 256


def _gf_mul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _init_tables():
    if _SBOX:
        return
    p = 1
    q = 1
    sbox = [0] * 256
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        if q & 0x80:
            q ^= 0x09
        q &= 0xFF
        x = q
        x ^= ((q << 1) | (q >> 7)) & 0xFF
        x ^= ((q << 2) | (q >> 6)) & 0xFF
        x ^= ((q << 3) | (q >> 5)) & 0xFF
        x ^= ((q << 4) | (q >> 4)) & 0xFF
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    _SBOX.extend(sbox)
    for i, v in enumerate(sbox):
        _INV_SBOX[v] = i
    for i in range(256):
        _MUL9[i] = _gf_mul(i, 9)
        _MUL11[i] = _gf_mul(i, 11)
        _MUL13[i] = _gf_mul(i, 13)
        _MUL14[i] = _gf_mul(i, 14)


_init_tables()
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _expand_key(key):
    w = list(key)
    for i in range(4, 44):
        t = w[4 * (i - 1):4 * i]
        if i % 4 == 0:
            t = [_SBOX[t[1]] ^ _RCON[i // 4 - 1], _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
        w.extend(w[4 * (i - 4) + j] ^ t[j] for j in range(4))
    return w


def _dec_block(w, block):
    s = [block[i] ^ w[160 + i] for i in range(16)]
    for rnd in range(9, 0, -1):
        base = 16 * rnd
        t = [0] * 16
        for c in range(4):
            for r in range(4):
                t[4 * c + r] = _INV_SBOX[s[4 * ((c - r) % 4) + r]] ^ w[base + 4 * c + r]
        s = [0] * 16
        for c in range(4):
            a0, a1, a2, a3 = t[4 * c], t[4 * c + 1], t[4 * c + 2], t[4 * c + 3]
            s[4 * c] = _MUL14[a0] ^ _MUL11[a1] ^ _MUL13[a2] ^ _MUL9[a3]
            s[4 * c + 1] = _MUL9[a0] ^ _MUL14[a1] ^ _MUL11[a2] ^ _MUL13[a3]
            s[4 * c + 2] = _MUL13[a0] ^ _MUL9[a1] ^ _MUL14[a2] ^ _MUL11[a3]
            s[4 * c + 3] = _MUL11[a0] ^ _MUL13[a1] ^ _MUL9[a2] ^ _MUL14[a3]
    t = [0] * 16
    for c in range(4):
        for r in range(4):
            t[4 * c + r] = _INV_SBOX[s[4 * ((c - r) % 4) + r]] ^ w[4 * c + r]
    return bytes(t)


def _aes_cbc_dec(key, iv, data):
    w = _expand_key(key)
    out = bytearray()
    prev = iv
    n = len(data) - (len(data) % 16)
    for off in range(0, n, 16):
        blk = data[off:off + 16]
        dec = _dec_block(w, blk)
        out.extend(dec[i] ^ prev[i] for i in range(16))
        prev = blk
    return bytes(out)


class Spider:
    CATS = [
        ("new", "最新更新"), ("hot", "热门排行榜"),
        ("tag:Ai短剧", "Ai短剧"), ("tag:萝莉", "萝莉少女"), ("tag:探花", "约炮探花"),
        ("tag:内射", "内射中出"), ("tag:巨乳", "童颜巨乳"), ("tag:人妻", "熟女人妻"),
        ("tag:动漫", "成人动漫"), ("tag:按摩", "会所按摩"), ("tag:调教", "SM调教"),
        ("tag:乱伦", "家庭乱伦"), ("theme:2", "角色扮演"), ("theme:5", "中文字幕"),
        ("theme:6", "制服诱惑"), ("theme:7", "主奴调教"), ("theme:12", "无码高清"),
        ("theme:8", "凌辱强暴"),
        ("hl:jinrichigua", "今日吃瓜"), ("xueshengxiaoyuan", "学生校园"), ("hl:mingxingheiliao", "明星黑料"),
        ("hl:wanghongheiliao", "网红黑料"), ("hl:chiguaxinwen", "吃瓜新闻"), ("hl:伦理道德", "伦理道德"),
        ("hl:meiridasai", "每日大赛"),
    ]
    CAT_IDS = {c[0] for c in CATS}
    LIMITS = {"new": 23, "hot": 23}
    IMG_KEY = b"f5d965df75336270"
    IMG_IV = b"97b60394abc2fbe1"

    def __init__(self):
        self.site = "https://admire.vexnulaa.cc"
        self.name = "色花堂"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
            "Referer": self.site + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        self.s = self.session = self.sess = _requests.Session() if _requests else None
        self._extend = {}

    def getName(self):
        return self.name

    def init(self, extend=""):
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                e = json.loads(extend)
                if isinstance(e, dict):
                    self._extend = e
            except Exception:
                pass

    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u

    def _get(self, url, referer=None):
        h = dict(self.header)
        if referer:
            h["Referer"] = referer
        for _ in range(3):
            if self.s is not None:
                try:
                    r = self.s.get(url, headers=h, timeout=15, allow_redirects=True)
                    if r.status_code < 400:
                        return r.text
                except Exception:
                    pass
            try:
                import urllib.request
                req = urllib.request.Request(url, headers=h)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return resp.read().decode("utf-8", "ignore")
            except Exception:
                pass
            time.sleep(1)
        return ""

    def _bytes(self, url):
        if self.s is not None:
            try:
                r = self.s.get(url, headers=dict(self.header), timeout=20)
                if r.status_code < 400:
                    return r.content
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(url, headers=dict(self.header))
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read()
        except Exception:
            return b""

    def _bytes_fresh(self, url):
        if _requests is not None:
            try:
                r = _requests.get(url, headers=dict(self.header), timeout=10)
                if r.status_code < 400:
                    return r.content
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(url, headers=dict(self.header))
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.read()
        except Exception:
            return b""

    def _u(self, u):
        if not u:
            return u
        u = u.strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        if u.startswith("/"):
            m = re.match(r"(https?://[^/]+)", self.site)
            return (m.group(1) if m else self.site) + u
        return self.site.rstrip("/") + "/" + u.lstrip("/")

    def _text(self, s):
        return re.sub(r"<[^>]+>", "", s or "").replace("&nbsp;", " ").strip()

    def _imgtype(self, data):
        if data[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if data[:4] == b"\x89PNG":
            return "image/png"
        if data[:4] == b"GIF8":
            return "image/gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return ""

    def _imgdec(self, data):
        if not data or self._imgtype(data):
            return data
        dec = None
        if _CryptoAES is not None:
            try:
                n = len(data) // 16 * 16
                dec = _CryptoAES.new(self.IMG_KEY, _CryptoAES.MODE_CBC, self.IMG_IV).decrypt(data[:n])
            except Exception:
                dec = None
        if dec is None:
            try:
                dec = _aes_cbc_dec(self.IMG_KEY, self.IMG_IV, data)
            except Exception:
                return data
        t = self._imgtype(dec)
        if not t:
            return data
        if t == "image/webp":
            size = int.from_bytes(dec[4:8], "little") + 8
            if 0 < size <= len(dec):
                return dec[:size]
            return dec
        if t == "image/jpeg":
            i = dec.rfind(b"\xff\xd9")
            if i > 0:
                return dec[:i + 2]
            return dec
        if t == "image/png":
            i = dec.find(b"IEND")
            if i > 0:
                return dec[:i + 8]
            return dec
        return dec

    def _pic(self, u):
        s = (u or "").strip()
        if not s:
            return ""
        s = self._u(s)
        if "qnlycc.cn" in s:
            try:
                proxy = self.getProxyUrl()
            except Exception:
                proxy = ""
            if proxy:
                return proxy + "&url=" + s + "&type=img"
        return s

    def _cats(self):
        return [{"type_id": tid, "type_name": name} for tid, name in self.CATS]

    def _limit(self, tid):
        if tid in self.LIMITS:
            return self.LIMITS[tid]
        if tid.startswith("hl:"):
            return 14
        return 24

    def _video_items(self, html):
        out = []
        seen = set()
        for blk in (html or "").split('<div class="video-item"')[1:]:
            pm = re.search(r'href="(/video/(?:av/)?\d+/)"', blk)
            if not pm:
                continue
            path = pm.group(1)
            if path in seen:
                continue
            seen.add(path)
            pic = ""
            title = ""
            im = re.search(r"<img[^>]+>", blk)
            if im:
                tag = im.group(0)
                dm = re.search(r'data-src="([^"]+)"', tag)
                if dm:
                    pic = dm.group(1)
                if not pic or "poster_loading" in pic:
                    fm = re.search(r'data-fallback-src="([^"]+)"', tag)
                    if fm:
                        pic = fm.group(1)
                am = re.search(r'alt="([^"]*)"', tag)
                if am:
                    title = am.group(1).strip()
            if not title:
                tm = re.search(r"line-clamp-2[^>]*>([^<]+)</(?:div|a)>", blk)
                if tm:
                    title = tm.group(1).strip()
            dur = ""
            dm2 = re.search(r">(\d{1,3}:\d{2}(?::\d{2})?)</div>", blk)
            if dm2:
                dur = dm2.group(1)
            durl = self.site + path
            out.append({
                "vod_id": durl + "@@" + pic if pic else durl,
                "vod_name": title or ("视频" + path),
                "vod_pic": self._pic(pic),
                "vod_remarks": dur,
            })
        return out

    def _hl_items(self, html):
        out = []
        seen = set()
        for am in re.finditer(r'<a href="(/heiliao-chigua/\d+/)"[^>]*>([\s\S]*?)</a>', html or ""):
            path, blk = am.group(1), am.group(2)
            if "post-item" not in blk or path in seen:
                continue
            seen.add(path)
            tm = re.search(r"post-item-title[^>]*>([\s\S]*?)</h2>", blk)
            title = self._text(tm.group(1)) if tm else ""
            pic = ""
            pm = re.search(r'data-src="([^"]+)"', blk)
            if pm:
                pic = pm.group(1)
            if not pic or "poster_loading" in pic:
                fm = re.search(r'data-fallback-src="([^"]+)"', blk)
                if fm:
                    pic = fm.group(1)
            dm = re.search(r"(\d{4}-\d{2}-\d{2})", blk)
            durl = self.site + path
            out.append({
                "vod_id": durl + "@@" + pic if pic else durl,
                "vod_name": title or ("帖子" + path),
                "vod_pic": self._pic(pic),
                "vod_remarks": dm.group(1) if dm else "",
            })
        return out

    def _pagecount(self, pg, count, limit):
        if count >= limit:
            return 9999
        return pg

    def homeContent(self, filter=None):
        html = self._get(self.site + "/")
        return {"class": self._cats(), "filters": {}, "list": self._video_items(html)[:24]}

    def homeVideoContent(self):
        html = self._get(self.site + "/")
        return {"list": self._video_items(html)[:24]}

    def _cat_url(self, tid, pg):
        from urllib.parse import quote
        if tid == "new":
            base = "/video/new-update/"
        elif tid == "hot":
            base = "/video/now-hot/"
        elif tid.startswith("tag:"):
            base = "/tag/" + quote(tid[4:]) + "/"
        elif tid.startswith("theme:"):
            base = "/av/theme/" + tid[6:] + "/"
        elif tid.startswith("hl:"):
            base = "/heiliao-chigua/" + quote(tid[3:]) + "/"
        else:
            base = "/video/new-update/"
        if pg > 1:
            if tid.startswith("tag:"):
                return self.site + base + "page/" + str(pg) + "/"
            return self.site + base + str(pg) + "/"
        return self.site + base

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        tid = str(tid)
        if tid not in self.CAT_IDS:
            tid = "new"
        if pg < 1:
            pg = 1
        html = self._get(self._cat_url(tid, pg))
        if not html:
            return {"list": [], "page": pg, "pagecount": pg, "limit": self._limit(tid), "total": 0}
        if tid.startswith("hl:"):
            vod_list = self._hl_items(html)
        else:
            vod_list = self._video_items(html)
        limit = self._limit(tid)
        pagecount = self._pagecount(pg, len(vod_list), limit)
        return {"list": vod_list, "page": pg, "pagecount": pagecount, "limit": limit, "total": pagecount * limit}

    def _detail_videos(self, html, is_hl):
        urls = []
        seen = set()
        if is_hl:
            pats = [r'class="ql-video-mse" data-url="([^"]+)"', r'data-url="(https?://[^"]+\.m3u8[^"]*)"']
        else:
            pats = [r'id="mse"[^>]*data-url="([^"]+)"', r'data-url="(https?://[^"]+\.m3u8[^"]*)"']
        for pat in pats:
            for m in re.finditer(pat, html or ""):
                u = m.group(1).replace("&amp;", "&").strip()
                if u and u not in seen:
                    seen.add(u)
                    urls.append(u)
            if urls:
                break
        return urls

    def detailContent(self, ids):
        vid = ids
        if isinstance(ids, (list, tuple)):
            vid = ids[0] if ids else ""
        vid = str(vid or "").strip()
        pic_carry = ""
        if "@@" in vid:
            vid, pic_carry = vid.split("@@", 1)
        url = self._u(vid)
        html = self._get(url)
        if not html:
            return {"list": []}
        is_hl = bool(re.search(r"/heiliao-chigua/\d+/", url))
        title = ""
        hm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html)
        if hm:
            title = self._text(hm.group(1))
        if not title:
            tm = re.search(r"<title>([^<]*)</title>", html)
            if tm:
                title = tm.group(1).split("-")[0].strip()
        title = re.sub(r"\s*A片$", "", title)
        pic = pic_carry
        if not pic:
            om = re.search(r'property="og:image" content="([^"]+)"', html)
            if om:
                pic = om.group(1)
        content = ""
        dm = re.search(r'<meta name="description" content="([^"]*)"', html)
        if dm:
            content = dm.group(1).strip()
        urls = self._detail_videos(html, is_hl)
        if len(urls) == 1:
            play_url = "正片$" + urls[0]
        elif urls:
            play_url = "#".join("视频" + str(i + 1) + "$" + u for i, u in enumerate(urls))
        else:
            play_url = ""
        return {"list": [{
            "vod_id": url,
            "vod_name": title,
            "vod_pic": self._pic(pic),
            "vod_remarks": "",
            "vod_content": content,
            "vod_play_from": self.name,
            "vod_play_url": play_url,
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        from urllib.parse import quote
        url = self.site + "/video/search/" + quote(str(key)) + "/"
        html = self._get(url)
        if not html:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 24, "total": 0}
        vod_list = self._video_items(html)
        return {"list": vod_list, "page": 1, "pagecount": 1, "limit": 24, "total": len(vod_list)}

    def playerContent(self, flag, ids, vipFlags=None):
        url = ids
        if isinstance(ids, (list, tuple)):
            url = ids[0] if ids else ""
        url = str(url or "").strip()
        if not url:
            return {"parse": 0, "url": "", "header": dict(self.header)}
        if not url.startswith("http"):
            url = self._u(url)
        if self.isVideoFormat(url):
            return {"parse": 0, "url": url, "header": dict(self.header)}
        d = self.detailContent(url)
        if d.get("list"):
            first = d["list"][0].get("vod_play_url", "").split("#")[0]
            if "$" in first:
                url = first.split("$", 1)[1]
        return {"parse": 0, "url": url, "header": dict(self.header)}

    def getProxyUrl(self):
        return "http://127.0.0.1:9978/proxy?do=py"

    def localProxy(self, param):
        p = param if isinstance(param, dict) else {}
        t = p.get("type", "")
        u = p.get("url", "")
        if t == "img":
            raw = u
            if raw and not raw.startswith("http"):
                try:
                    dec_url = base64.b64decode(raw.encode("utf-8")).decode("utf-8")
                    if dec_url.startswith("http"):
                        raw = dec_url
                except Exception:
                    pass
            cache = getattr(self, "_imgcache", None)
            if cache is None:
                cache = self._imgcache = {}
            if raw in cache:
                return cache[raw]
            data = self._bytes_fresh(raw)
            if data:
                dec = self._imgdec(data)
                ctype = self._imgtype(dec) or "image/jpeg"
                out = [200, ctype, dec]
                if len(cache) > 96:
                    cache.clear()
                cache[raw] = out
                return out
            return [404, "text/plain", b""]
        if not u:
            return [403, "text/plain", b""]
        if self.s is not None:
            try:
                r = self.s.get(u, headers=dict(self.header), timeout=15)
                return [200, r.headers.get("Content-Type", "application/octet-stream"), r.content]
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(u, headers=dict(self.header))
            with urllib.request.urlopen(req, timeout=15) as resp:
                return [200, resp.headers.get("Content-Type", "application/octet-stream"), resp.read()]
        except Exception:
            return [403, "text/plain", b""]