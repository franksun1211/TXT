#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mjv015 TVBox/影视仓 Spider 框架（含二级分类 filters）。

说明：
- 独立 class Spider，不依赖 base.spider；header 为 dict；方法参数带默认值。
- 二级分类通过 homeContent 的 filters 下发，categoryContent 从 extend["sub"]
  读取用户选中的二级分类，再拼分类页 URL。
- CATEGORIES / SUBCATEGORIES / URL 模板为配置区，站点结构确认后只改这里，
  不用动下面的解析逻辑。
"""
import html as _html
import json
import re
from urllib.parse import quote, urljoin

try:
    import requests as _requests
except Exception:
    _requests = None


class Spider:
    # ================= 配置区（按站点真实结构填写） =================
    HOST = "https://mjv015.com"
    HOME_PATH = "/zh/"
    NAME = "18AV"

    # 一级分类：type_id 用站点 type 码，列表页为 /zh/{type}_list/all/{pg}.html
    # （导航默认是 {type}_random 随机页，分页不稳定，故改用 _list 定页；
    #   censored 的 _list 定页已实测，其余 type 按同一规律推断。）
    CATEGORIES = [
        {"type_id": "chinese", "type_name": "中文字幕AV"},
        {"type_id": "censored", "type_name": "有碼AV"},
        {"type_id": "uncensored", "type_name": "無碼AV"},
        {"type_id": "amateurjav", "type_name": "素人AV"},
        {"type_id": "reducing-mosaic", "type_name": "無碼破解"},
        {"type_id": "animation", "type_name": "H動畫,H動漫"},
        {"type_id": "dt", "type_name": "國產自拍"},
    ]

    # 二级分类：key 是一级 type_id，value 是 [(显示名, 站内路径), ...]，
    # 路径末段页码会在 _cat_url 里替换为当前页。来源为导航下拉菜单实测；
    # 标 * 的为按同类规律推断、未逐项验证。无下拉的一级（chinese/censored/
    # amateurjav/reducing-mosaic/dt）站点本身没有二级枚举入口
    # （chinese 的類別清單页实测 404），只给排序筛选，见 _filters。
    SUBCATEGORIES = {
        # 以下路径与名称均取自详情页源码的导航下拉（实测）
        "uncensored": [
            ("一本道(1pondo)", "/zh/uncensored_makersr/32/一本道(1pondo)/1.html"),
            ("カリビアンコム(Caribbeancom)", "/zh/uncensored_makersr/30/カリビアンコム(Caribbeancom)/1.html"),
            ("カリビアンコム PPV(Caribbeancompr)", "/zh/uncensored_makersr/40/カリビアンコムPPV(Caribbeancompr)/1.html"),
            ("天然むすめ(10musume)", "/zh/uncensored_makersr/31/天然むすめ(10musume)/1.html"),
            ("HEYZO", "/zh/uncensored_makersr/17/HEYZO/1.html"),
            ("東京熱(Tokyo Hot)", "/zh/uncensored_makersr/29/東京熱(Tokyo Hot)/1.html"),
            ("ガチん娘！(Gachinco)", "/zh/uncensored_makersr/35/ガチん娘！(Gachinco)/1.html"),
            ("パコパコママ(pacopacomama)", "/zh/uncensored_makersr/36/パコパコママ(pacopacomama)/1.html"),
            ("エッチな4610", "/zh/uncensored_makersr/34/エッチな4610/1.html"),
            ("人妻斬り0930", "/zh/uncensored_makersr/38/人妻斬り0930/1.html"),
            ("エッチな0930", "/zh/uncensored_makersr/39/エッチな0930/1.html"),
            ("トリプルエックス (XXX-AV)", "/zh/uncensored_makersr/126/トリプルエックス (XXX-AV)/1.html"),
        ],
        "animation": [
            ("H有碼動畫", "/zh/CensoredAnimation_list/all/1.html"),
            ("H無碼動畫", "/zh/UncensoredAnimation_list/all/1.html"),
            ("H_3D動畫", "/zh/tdAnimation_list/all/1.html"),
        ],
    }

    # URL 模板占位符：{host} {tid} {sub} {pg} {key}
    CATEGORY_URL = "{host}/zh/{tid}_list/all/{pg}.html"
    SUBCATEGORY_URL = "{host}{sub}"
    # 搜索为路径型（由站内 *_search 链接推断，chinese_search 未实测提交验证）
    SEARCH_URL = "{host}/zh/chinese_search/all/{key}/{pg}.html"
    # =============================================================

    def __init__(self):
        self.site = self.HOST.rstrip("/")
        self.name = self.NAME
        self.header = {
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Mobile Safari/537.36"
            ),
            "Referer": self.site + self.HOME_PATH,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            # 年龄确认是固定 Cookie，带上直达，不用走确认跳转
            "Cookie": "YES_Eighteen=IamOverEighteenYearsOld",
        }
        self.s = self.session = self.sess = _requests.Session() if _requests else None
        self._extend = {}
        self._home_html = None
        self._opener = None  # urllib 降级时带 CookieJar 的 opener
        self._confirmed = False  # 是否已走过年龄确认（拿 cookie）

    # ---------- 壳契约 ----------
    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u

    def destroy(self):
        pass

    def action(self, action):
        return {}

    def init(self, extend=""):
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                data = json.loads(extend)
                if isinstance(data, dict):
                    self._extend = data
            except Exception:
                pass

    # ---------- 基础工具 ----------
    def _get_raw(self, url, referer=None):
        # 路径里可能含中文二级名，先百分号编码（保留已有 %XX）
        url = quote(str(url), safe=":/?&=#%@!$'()*+,;[]~._-")
        headers = dict(self.header)
        if referer:
            headers["Referer"] = referer
        if self.s is not None:
            try:
                resp = self.s.get(url, headers=headers, timeout=12, allow_redirects=True)
                if resp.status_code < 400:
                    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                        resp.encoding = resp.apparent_encoding or "utf-8"
                    return resp.text
            except Exception:
                pass
        try:
            import http.cookiejar
            import urllib.request

            if self._opener is None:
                self._opener = urllib.request.build_opener(
                    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
                )
            req = urllib.request.Request(url, headers=headers)
            with self._opener.open(req, timeout=12) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, "ignore")
        except Exception:
            return ""

    @staticmethod
    def _is_declaration(html_text):
        return bool(html_text) and (
            "Eighteen_declaration" in html_text
            or "IamOverEighteenYearsOld" in html_text
        ) and "_content/" not in html_text

    def _confirm_age(self, declaration_html, base_url):
        """跟随声明页里的确认链接拿 cookie（等同手动点“同意”）。"""
        href = None
        m = re.search(r'href="([^"]*IamOverEighteenYearsOld[^"]*)"', declaration_html or "")
        if m:
            href = self._u(m.group(1), base_url)
        if not href:
            href = self.site + "/zh/chinese_IamOverEighteenYearsOld/19/index.html"
        self._get_raw(href, referer=base_url)
        self._confirmed = True

    def _get(self, url, referer=None):
        html_text = self._get_raw(url, referer=referer)
        if self._is_declaration(html_text) and not self._confirmed:
            # 壳内无确认 cookie 时站点只给年龄声明页，列表自然为空；
            # 走一遍确认再重抓原页。
            self._confirm_age(html_text, url)
            retry = self._get_raw(url, referer=referer)
            if retry and not self._is_declaration(retry):
                return retry
            return retry or html_text
        return html_text

    def _u(self, url, base=None):
        if not url:
            return ""
        return urljoin(base or (self.site + "/"), _html.unescape(str(url).strip()))

    @staticmethod
    def _clean(text):
        return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", text or ""))).strip()

    def _home(self):
        if self._home_html is None:
            self._home_html = self._get(self.site + self.HOME_PATH)
        return self._home_html

    # ---------- 分类与二级分类 ----------
    def _classes(self):
        if self.CATEGORIES:
            return [dict(c) for c in self.CATEGORIES]
        # 配置为空时兜底：从首页导航链接里猜一级分类，确认结构后应改为硬编码。
        out, seen = [], set()
        for href, name in re.findall(
            r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', self._home(), re.S
        ):
            name = self._clean(name)
            if not name or len(name) > 12 or name in seen:
                continue
            if not re.search(r"(categor|type|class|list|tag|genre)", href, re.I):
                continue
            seen.add(name)
            out.append({"type_id": href, "type_name": name})
        return out[:30]

    def _filters(self):
        """二级分类 + 排序 -> TVBox filters 结构。"""
        order = {
            "key": "order",
            "name": "排序",
            "value": [
                {"n": "定页", "v": ""},
                {"n": "隨機近作", "v": "random"},
                {"n": "隨機all", "v": "randomall"},
            ],
        }
        filters = {}
        for cat in self.CATEGORIES:
            tid = cat["type_id"]
            entry = []
            subs = self.SUBCATEGORIES.get(tid)
            if subs:
                values = [{"n": "全部", "v": ""}] + [
                    {"n": name, "v": value} for name, value in subs
                ]
                entry.append({"key": "sub", "name": "二级分类", "value": values})
            entry.append(order)
            filters[tid] = entry
        return filters

    def _cat_url(self, tid, pg, extend=None):
        extend = extend if isinstance(extend, dict) else {}
        sub = str(extend.get("sub") or "").strip()
        if sub:
            # 二级路径末段是页码：.../{name}/1.html -> .../{name}/{pg}.html
            url = self._u(sub)
            if "{pg}" in url:
                return url.replace("{pg}", str(pg))
            if re.search(r"/\d+\.html$", url):
                return re.sub(r"/\d+\.html$", "/%s.html" % pg, url)
            return url + ("&" if "?" in url else "?") + "page=%s" % pg
        order = str(extend.get("order") or "").strip()
        tid = str(tid)
        if order in ("random", "randomall") and not tid.startswith("http"):
            # 随机页无分页，pg 忽略
            return "%s/zh/%s_%s/all/index.html" % (self.site, tid, order)
        if tid.startswith("http") or tid.startswith("/"):
            url = self._u(tid)
            if "{pg}" in url:
                return url.replace("{pg}", str(pg))
            if re.search(r"/\d+\.html$", url):
                return re.sub(r"/\d+\.html$", "/%s.html" % pg, url)
            if re.search(r"[?&]page=\d+", url):
                return re.sub(r"page=\d+", "page=%s" % pg, url)
            return url + ("&" if "?" in url else "?") + "page=%s" % pg
        return self.CATEGORY_URL.format(
            host=self.site, tid=tid, sub="", pg=pg, key=""
        )

    # ---------- 列表解析 ----------
    @staticmethod
    def _img_url(fragment):
        """从卡片片段里取封面：懒加载属性优先，其次 src/srcset/背景图。"""
        if not fragment:
            return ""
        for attr in ("data-original", "data-src", "data-lazy-src", "data-echo", "src"):
            m = re.search(
                r"""<img[^>]+%s=["']([^"']+)["']""" % attr, fragment, re.I
            )
            if m and not m.group(1).startswith("data:"):
                return m.group(1)
        m = re.search(r"""srcset=["']([^"'\s,]+)""", fragment, re.I)
        if m:
            return m.group(1)
        m = re.search(r"background(?:-image)?\s*:\s*url\(['\"]?([^'\")]+)", fragment, re.I)
        return m.group(1) if m else ""

    def _items(self, html_text, base=None):
        out, seen = [], set()
        # 本站卡片：缩略图链接 + h3 标题链接（同一详情 href）+ 日期文本
        pics = {}
        for href, inner in re.findall(
            r"""<a[^>]+href=["']([^"']*_content/[^"']+)["'][^>]*>([\s\S]{0,1200}?)</a>""",
            html_text,
        ):
            img = self._img_url(inner)
            if img:
                pics.setdefault(self._u(href, base), self._u(img, base))
        for href, title in re.findall(
            r'<h3[^>]*>\s*<a[^>]+href="([^"]*_content/[^"]+)"[^>]*>(.*?)</a>',
            html_text,
            re.S,
        ):
            vid = self._u(href, base)
            if vid in seen:
                continue
            seen.add(vid)
            tail = html_text[html_text.find(href) : html_text.find(href) + 600]
            date = re.search(r"(\d{4}/\d{1,2}/\d{1,2})", tail)
            out.append(
                {
                    "vod_id": vid,
                    "vod_name": self._clean(title),
                    "vod_pic": pics.get(vid, ""),
                    "vod_remarks": date.group(1) if date else "",
                }
            )
        if out:
            return out
        # 兜底：按卡片块解析，其次按 a+img 解析
        blocks = re.findall(r"<(?:li|article|div)[^>]*>([\s\S]{40,1500}?)</(?:li|article|div)>", html_text)
        for block in blocks:
            href = re.search(r'<a[^>]+href="([^"]+)"', block)
            img = re.search(r'<img[^>]+(?:data-original|data-src|src)="([^"]+)"', block)
            title = re.search(r'(?:title|alt)="([^"]+)"', block)
            if not (href and title):
                continue
            vid = self._u(href.group(1), base)
            if vid in seen:
                continue
            seen.add(vid)
            remark = re.search(
                r'class="[^"]*(?:duration|remarks|pic-text|status)[^"]*"[^>]*>([^<]+)<',
                block,
            )
            out.append(
                {
                    "vod_id": vid,
                    "vod_name": self._clean(title.group(1)),
                    "vod_pic": self._u(img.group(1), base) if img else "",
                    "vod_remarks": self._clean(remark.group(1)) if remark else "",
                }
            )
        if not out:
            for anchor in re.finditer(
                r'<a([^>]+)>\s*<img([^>]+)>', html_text
            ):
                a_attrs, img_attrs = anchor.group(1), anchor.group(2)
                href_m = re.search(r'href="([^"]+)"', a_attrs)
                img_m = re.search(
                    r'(?:data-original|data-src|src)="([^"]+)"', img_attrs
                )
                if not (href_m and img_m):
                    continue
                title_m = re.search(r'title="([^"]*)"', a_attrs) or re.search(
                    r'alt="([^"]*)"', img_attrs
                )
                vid = self._u(href_m.group(1), base)
                if vid in seen:
                    continue
                seen.add(vid)
                out.append(
                    {
                        "vod_id": vid,
                        "vod_name": self._clean(title_m.group(1)) if title_m else "",
                        "vod_pic": self._u(img_m.group(1), base),
                        "vod_remarks": "",
                    }
                )
        return out

    @staticmethod
    def _pagecount(html_text, current, per_page=24):
        # 优先分页条里的末页链接（视频 24 条/页、寫真 40 条/页，每页条数不一）
        pages = [
            int(n)
            for n in re.findall(r"_(?:list|search|makersr|category)/[^\"']*?/(\d+)\.html", html_text)
        ]
        pages += [int(n) for n in re.findall(r"[?&/]page[=/](\d+)", html_text)]
        pages = [p for p in pages if p < 100000]
        if pages and max(pages) > current:
            return max(pages)
        # 兜底：面包屑总数 ÷ 本页实际条数
        total_m = re.search(r"\((\d{3,})\)", html_text)
        if total_m and per_page:
            return max(current, -(-int(total_m.group(1)) // per_page))
        return max([current] + pages)

    # ---------- TVBox 接口 ----------
    def homeContent(self, filter=None):
        html_text = self._home()
        return {
            "class": self._classes(),
            "filters": self._filters(),
            "list": self._items(html_text, self.site + self.HOME_PATH),
        }

    def homeVideoContent(self):
        return {"list": self._items(self._home(), self.site + self.HOME_PATH)}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        url = self._cat_url(tid, pg, extend)
        html_text = self._get(url)
        if not html_text:
            return {"list": [], "page": pg, "pagecount": pg, "limit": 24, "total": 0}
        vod_list = self._items(html_text, url)
        return {
            "list": vod_list,
            "page": pg,
            "pagecount": self._pagecount(html_text, pg, len(vod_list) or 24),
            "limit": max(24, len(vod_list)),
            "total": len(vod_list),
        }

    @staticmethod
    def _player_url(token):
        return "https://lk1.supremejav.com/supjav.php?c=" + token[::-1]

    @classmethod
    def _data_link_servers(cls, html_text):
        servers = []
        for attrs, label in re.findall(
            r"<(?:a|button|div|span)([^>]*\bdata-link=[^>]*)>([\s\S]{0,120}?)</(?:a|button|div|span)>",
            html_text or "",
        ):
            token_m = re.search(r"""data-link=["']([^"']+)["']""", attrs)
            name = cls._clean(label)
            if not token_m or not name:
                continue
            token = token_m.group(1).strip()
            if token.startswith("http"):
                target = token
            else:
                target = cls._player_url(token)
            if (name, target) not in servers:
                servers.append((name, target))
        return servers

    @staticmethod
    def _aes_cbc_decrypt(data, key, iv):
        """纯 Python AES-CBC 解密（128/192/256），带 PKCS7 去填充。"""

        def gf_mul(a, b):
            result = 0
            while b:
                if b & 1:
                    result ^= a
                a = ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1
                b >>= 1
            return result

        def gf_pow(a, power):
            result = 1
            while power:
                if power & 1:
                    result = gf_mul(result, a)
                a = gf_mul(a, a)
                power >>= 1
            return result

        sbox = []
        for i in range(256):
            inv = 0 if i == 0 else gf_pow(i, 254)
            s = inv
            for shift in (1, 2, 3, 4):
                s ^= ((inv << shift) | (inv >> (8 - shift))) & 0xFF
            sbox.append((s ^ 0x63) & 0xFF)
        inv_sbox = [0] * 256
        for i, value in enumerate(sbox):
            inv_sbox[value] = i
        rcon = [1]
        for _ in range(14):
            rcon.append(gf_mul(rcon[-1], 2))
        nk = len(key) // 4
        nr = nk + 6
        words = [list(key[i : i + 4]) for i in range(0, len(key), 4)]
        for i in range(nk, 4 * (nr + 1)):
            temp = list(words[i - 1])
            if i % nk == 0:
                temp = temp[1:] + temp[:1]
                temp = [sbox[b] for b in temp]
                temp[0] ^= rcon[i // nk - 1]
            elif nk > 6 and i % nk == 4:
                temp = [sbox[b] for b in temp]
            words.append([words[i - nk][j] ^ temp[j] for j in range(4)])
        # round_keys[r] 按列优先展开，与 state 的列优先布局一致
        round_keys = []
        for r in range(nr + 1):
            rk = [0] * 16
            for c in range(4):
                for row in range(4):
                    rk[c * 4 + row] = words[4 * r + c][row]
            round_keys.append(rk)

        def decrypt_block(block):
            state = [block[i] ^ round_keys[nr][i] for i in range(16)]
            for rnd in range(nr - 1, 0, -1):
                state = [inv_sbox[b] for b in state]
                # InvShiftRows：state[c*4+row]，第 row 行右移 row 列
                state = [
                    state[((c - row) % 4) * 4 + row]
                    for c in range(4)
                    for row in range(4)
                ]
                state = [state[i] ^ round_keys[rnd][i] for i in range(16)]
                mixed = [0] * 16
                for c in range(4):
                    col = state[c * 4 : c * 4 + 4]
                    mixed[c * 4 + 0] = (
                        gf_mul(col[0], 14)
                        ^ gf_mul(col[1], 11)
                        ^ gf_mul(col[2], 13)
                        ^ gf_mul(col[3], 9)
                    )
                    mixed[c * 4 + 1] = (
                        gf_mul(col[0], 9)
                        ^ gf_mul(col[1], 14)
                        ^ gf_mul(col[2], 11)
                        ^ gf_mul(col[3], 13)
                    )
                    mixed[c * 4 + 2] = (
                        gf_mul(col[0], 13)
                        ^ gf_mul(col[1], 9)
                        ^ gf_mul(col[2], 14)
                        ^ gf_mul(col[3], 11)
                    )
                    mixed[c * 4 + 3] = (
                        gf_mul(col[0], 11)
                        ^ gf_mul(col[1], 13)
                        ^ gf_mul(col[2], 9)
                        ^ gf_mul(col[3], 14)
                    )
                state = mixed
            state = [inv_sbox[b] for b in state]
            state = [
                state[((c - row) % 4) * 4 + row]
                for c in range(4)
                for row in range(4)
            ]
            return bytes(state[i] ^ round_keys[0][i] for i in range(16))

        plain = b""
        previous = iv
        for offset in range(0, len(data) - 15, 16):
            block = data[offset : offset + 16]
            decrypted = decrypt_block(block)
            plain += bytes(decrypted[i] ^ previous[i] for i in range(16))
            previous = block
        if plain:
            pad = plain[-1]
            if 1 <= pad <= 16 and plain[-pad:] == bytes([pad]) * pad:
                plain = plain[:-pad]
        return plain

    @classmethod
    def _decode_mvarr_id(cls, encoded, html_text):
        """复刻 content_mv_protect.js 的 decrypto + AES 解密。

        页面全局变量：hcdeedg252=进制(2)，hadeedg252=异或值(13)，
        argdeqweqweqwe=AES key，hdddedg252=AES iv。
        """
        import base64

        text = html_text or ""

        def global_int(name, default):
            m = re.search(r"\b%s\s*=\s*0*(\d+)\s*;" % name, text)
            return int(m.group(1)) if m else default

        def global_str(name, default):
            m = re.search(r"\b%s\s*=\s*'([^']+)'" % name, text)
            return m.group(1) if m else default

        radix = global_int("hcdeedg252", 2)
        xor_value = global_int("hadeedg252", 13)
        key = global_str("argdeqweqweqwe", "ace1d36a9034bdfa").encode()
        iv = global_str("hdddedg252", "c990f3915245acfc").encode()
        separator = chr(radix + 97)
        cipher_b64 = "".join(
            chr(int(group, radix) ^ xor_value)
            for group in encoded.split(separator)
            if group
        )
        cipher = base64.b64decode(cipher_b64)
        return cls._aes_cbc_decrypt(cipher, key, iv).decode("utf-8", "ignore")

    def _mvarr_servers(self, html_text, base_url=""):
        """解析 mvarr 线路表并解码 id，返回 [(线路名, play.php地址)]。"""
        text = html_text or ""
        key_to_name = {}
        for name, key in re.findall(
            r"jfun_show_(vfcz_\w+)\(\)\{[^}]*jfun_show_mvinnerHTML\('([^']+)'\)",
            text,
        ):
            key_to_name[key] = name
        servers = []
        for key, _iframe_id, encoded, prefix in re.findall(
            r"mvarr\['([^']+)'\]=\[\['([^']*)','([0-9a-z]+)','[^']*','([^']*)'",
            text,
        ):
            name = key_to_name.get(key, key)
            try:
                decoded_id = self._decode_mvarr_id(encoded, text)
            except Exception:
                decoded_id = encoded
            target = self._u(prefix + decoded_id, base_url)
            if (name, target) not in servers:
                servers.append((name, target))
        return servers

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        url = self._u(str(vid or "").strip())
        if not url:
            return {"list": []}
        html_text = self._get(url)
        if not html_text:
            return {"list": []}
        title_m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, re.S) or re.search(
            r'property="og:title" content="([^"]+)"', html_text
        )
        pic_m = re.search(r'property="og:image" content="([^"]+)"', html_text)
        pic = pic_m.group(1) if pic_m else self._img_url(html_text)
        desc_m = re.search(r'property="og:description" content="([^"]+)"', html_text)
        # 本站播放：SERVER 线路 vfcz_1080p/vfcz_720p（JS 切换 iframe src，
        # 浏览器实测 iframe 内为完整正片）。线路地址可能在 onclick 或 JS
        # 映射里，逐条找；找不到的线路先指向默认 iframe，playerContent
        # 再现抓 iframe 页提取正片流（排除预览候选）。
        iframe_m = re.search(r"""<iframe[^>]+src=["']([^"']+)["']""", html_text)
        play_target = self._u(iframe_m.group(1), url) if iframe_m else url
        # 真实结构（爸爸提供的详情源码）：mvarr['10_1']=[['iframe_id',
        # '二进制c分隔的编码串','<iframe ...>','//mjv015.com/js/player/
        # play.php?numresolution=1080&id=','','></iframe>...']]
        # 线路名在 jfun_show_vfcz_1080p() -> jfun_show_mvinnerHTML('10_1')
        mvarr_servers = self._mvarr_servers(html_text, url)
        if mvarr_servers:
            return {
                "list": [
                    {
                        "vod_id": url,
                        "vod_name": self._clean(title_m.group(1)) if title_m else "",
                        "vod_pic": self._u(pic, url) if pic else "",
                        "vod_content": self._clean(desc_m.group(1)) if desc_m else "",
                        "vod_play_from": "$$$".join(n for n, _ in mvarr_servers),
                        "vod_play_url": "$$$".join(
                            "播放$%s" % t for _, t in mvarr_servers
                        ),
                    }
                ]
            }
        # supjav 系播放器：线路按钮带 data-link token，反转后拼播放器地址，
        # 播放器页里有 data-hash / urlPlay 的正片 m3u8
        data_servers = self._data_link_servers(html_text)
        if data_servers:
            return {
                "list": [
                    {
                        "vod_id": url,
                        "vod_name": self._clean(title_m.group(1)) if title_m else "",
                        "vod_pic": self._u(pic, url) if pic else "",
                        "vod_content": self._clean(desc_m.group(1)) if desc_m else "",
                        "vod_play_from": "$$$".join(n for n, _ in data_servers),
                        "vod_play_url": "$$$".join(
                            "播放$%s" % t for _, t in data_servers
                        ),
                    }
                ]
            }
        servers = []
        for name in re.findall(r"(vfcz_\w+)", html_text):
            if name not in servers:
                servers.append(name)
        if not servers:
            for name in re.findall(
                r"""<a[^>]+href=["']javascript:[^"']*["'][^>]*>\s*([^<]{1,30}?)\s*</a>""",
                html_text,
            ):
                label = self._clean(name)
                if label and label not in servers:
                    servers.append(label)
        targets = []
        for name in servers:
            target = ""
            m = re.search(
                r"""%s["']?\s*[:=]\s*["']([^"']+)["']""" % re.escape(name),
                html_text,
            )
            if m and ("http" in m.group(1) or m.group(1).startswith("/")):
                target = self._u(m.group(1).replace("\\/", "/"), url)
            if not target:
                for attrs, label in re.findall(
                    r"<a([^>]+)>\s*([^<]{1,30}?)\s*</a>", html_text
                ):
                    if self._clean(label) != name:
                        continue
                    um = re.search(r"""(https?://[^\s"'<>]+|/[^\s"'<>]+)""", attrs)
                    if um and "javascript" not in um.group(1):
                        target = self._u(um.group(1), url)
                    break
            targets.append(target or play_target)
        if servers:
            play_from = "$$$".join(servers)
            play_url = "$$$".join("播放$%s" % t for t in targets)
        else:
            play_from = self.name
            play_url = "播放$%s" % play_target
        return {
            "list": [
                {
                    "vod_id": url,
                    "vod_name": self._clean(title_m.group(1)) if title_m else "",
                    "vod_pic": self._u(pic, url) if pic else "",
                    "vod_content": self._clean(desc_m.group(1)) if desc_m else "",
                    "vod_play_from": play_from,
                    "vod_play_url": play_url,
                }
            ]
        }

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        url = self.SEARCH_URL.format(
            host=self.site, tid="", sub="", pg=pg, key=quote(str(key), safe="")
        )
        html_text = self._get(url)
        vod_list = self._items(html_text, url) if html_text else []
        return {
            "list": vod_list,
            "page": pg,
            "pagecount": self._pagecount(html_text, pg, len(vod_list) or 24) if html_text else pg,
            "limit": max(24, len(vod_list)),
            "total": len(vod_list),
        }

    def playerContent(self, flag, ids, vipFlags=None):
        url = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        url = self._u(str(url or "").strip())
        if not url:
            return {"parse": 0, "url": "", "header": dict(self.header)}
        if self.isVideoFormat(url):
            return {"parse": 0, "url": url, "header": dict(self.header)}
        html_text = self._get(url, referer=self.site + self.HOME_PATH)
        candidates = {}
        for score, value in self._stream_candidates(html_text):
            candidates[self._u(value, url)] = max(
                score, candidates.get(self._u(value, url), -999)
            )
        # 正片在 iframe 播放器里，详情页直链多为预览；iframe 必抓一层
        iframe = re.search(r"""<iframe[^>]+src=["']([^"']+)["']""", html_text or "")
        iframe_url = self._u(iframe.group(1), url) if iframe else ""
        if iframe_url:
            inner = self._get(iframe_url, referer=url)
            for score, value in self._stream_candidates(inner):
                absolute = self._u(value, iframe_url)
                candidates[absolute] = max(score + 5, candidates.get(absolute, -999))
        # data-link 线路：拼 supjav 播放器地址现抓，优先当前线路
        data_servers = self._data_link_servers(html_text)
        data_servers.sort(key=lambda item: 0 if item[0] == flag else 1)
        for _name, player_url in data_servers[:3]:
            if player_url == url:
                continue
            inner = self._get(player_url, referer=url)
            for score, value in self._stream_candidates(inner):
                absolute = self._u(value, player_url)
                candidates[absolute] = max(score + 20, candidates.get(absolute, -999))
            if not iframe_url:
                iframe_url = player_url
        header = dict(self.header)
        # 分片无站点 Referer 会 404，播放头固定带站点根 Referer
        header["Referer"] = self.site + "/"
        ranked = sorted(candidates.items(), key=lambda kv: kv[1], reverse=True)
        # 逐个轻量校验：m3u8 看总时长/分辨率，mp4 看文件大小，
        # 排除 10 秒预览，优先时长分钟级的正片
        best, best_score = "", -999
        for value, score in ranked[:6]:
            if score < -50:
                continue
            verified = self._probe_stream(value, header["Referer"])
            total = score + verified
            if total > best_score:
                best, best_score = value, total
            if verified >= 100:
                break
        if best and best_score >= 0:
            best = self._prefer_highest_variant(best, flag, header["Referer"])
            return {"parse": 0, "url": best, "header": header}
        # 没找到可信正片时交壳嗅探 iframe 页（不要嗅探详情页，会先抓到预览）
        return {"parse": 1, "url": iframe_url or url, "header": header}

    def _prefer_highest_variant(self, url, flag, referer):
        """m3u8 是 master 列表时挑最高分辨率 variant；
        1080 线路拿到 720 地址时试探把 720 换成 1080 并校验。"""
        if ".m3u8" not in url.lower():
            return url
        text = self._get_raw(url, referer=referer)
        if text and "#EXT-X-STREAM-INF" in text:
            variants = []
            lines = [line.strip() for line in text.splitlines()]
            for index, line in enumerate(lines):
                if not line.startswith("#EXT-X-STREAM-INF"):
                    continue
                height_m = re.search(r"RESOLUTION=\d+x(\d+)", line)
                height = int(height_m.group(1)) if height_m else 0
                for next_line in lines[index + 1 :]:
                    if next_line and not next_line.startswith("#"):
                        variants.append((height, self._u(next_line, url)))
                        break
            if variants:
                variants.sort(reverse=True)
                return variants[0][1]
        if "1080" in str(flag) and "720" in url:
            upgraded = url.replace("720", "1080")
            if self._probe_stream(upgraded, referer) >= 100:
                return upgraded
        return url

    def _probe_stream(self, url, referer):
        """校验候选流：返回加分（正片大加分，预览大扣分，无法判断 0）。"""
        headers = dict(self.header)
        headers["Referer"] = referer
        try:
            if ".m3u8" in url.lower():
                text = self._get_raw(url, referer=referer)
                if not text or "#EXT" not in text:
                    return 0
                durations = [float(d) for d in re.findall(r"#EXTINF:([\d.]+)", text)]
                total = sum(durations)
                heights = [
                    int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", text)
                ]
                if total and total <= 30:
                    return -200
                score = 100 if total >= 300 else 0
                if heights and max(heights) <= 240:
                    score -= 200
                elif heights and max(heights) >= 720:
                    score += 30
                return score
            if ".mp4" in url.lower() and self.s is not None:
                resp = self.s.head(
                    url, headers=headers, timeout=8, allow_redirects=True
                )
                size = int(resp.headers.get("Content-Length") or 0)
                if size and size < 8 * 1024 * 1024:
                    return -200
                if size >= 50 * 1024 * 1024:
                    return 100
        except Exception:
            pass
        return 0

    @staticmethod
    def _stream_score(url, context=""):
        u = (url + " " + context).lower()
        score = 0
        if ".m3u8" in url.lower():
            score += 50
        if ".mp4" in url.lower():
            score -= 10  # 本站正片在 iframe 播放器里，裸 mp4 多为预览
        if "1080" in u:
            score += 20
        elif "720" in u:
            score += 15
        elif "480" in u:
            score += 5
        if re.search(r"(preview|trailer|sample|teaser|thumb|poster|320|180|_10s|/10s|gifb|/hc/)", u):
            score -= 100
        if re.search(r"(full|main|source|file|hls|stream|urlplay|data-hash)", context.lower()):
            score += 30
        return score

    @classmethod
    def _stream_candidates(cls, html_text):
        if not html_text:
            return []
        text = html_text.replace("\\/", "/")
        patterns = [
            r'data-hash=["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'var\s+urlPlay\s*=\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'var\s+(?:now|playurl|video_url|url)\s*=\s*["\']([^"\']+)',
            r'"(?:url|file|src|m3u8)"\s*:\s*"([^"]+\.(?:m3u8|mp4)[^"]*)"',
            r'<source[^>]+src=["\']([^"\']+)',
            r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)',
            r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)',
            r'["\']((?:/|\./)[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*)["\']',
        ]
        scored = {}
        for pattern in patterns:
            for m in re.finditer(pattern, text):
                value = _html.unescape(m.group(1)).strip()
                if not value or (".m3u8" not in value and ".mp4" not in value):
                    continue
                # 带上候选所在字段的上下文：变量名/字段名常标明 preview
                context = re.split(r"[,;{]", text[max(0, m.start() - 80) : m.start()])[-1]
                score = cls._stream_score(value, context)
                if value not in scored or score > scored[value]:
                    scored[value] = score
        # base64 编码的流地址
        import base64

        for blob in re.findall(r"[A-Za-z0-9+/=_-]{40,}", text):
            try:
                decoded = base64.b64decode(
                    blob + "=" * (-len(blob) % 4), validate=False
                ).decode("utf-8", "ignore")
            except Exception:
                continue
            for value in re.findall(r"https?://[^\s\"'<>]+\.(?:m3u8|mp4)[^\s\"'<>]*", decoded):
                scored[value] = max(scored.get(value, -999), cls._stream_score(value))
        return sorted(
            ((score, value) for value, score in scored.items()),
            reverse=True,
        )

    @classmethod
    def _extract_stream(cls, html_text):
        candidates = cls._stream_candidates(html_text)
        if not candidates or candidates[0][0] < 0:
            return ""
        return candidates[0][1]

    def localProxy(self, param):
        url = param.get("url", "") if isinstance(param, dict) else ""
        if not url:
            return [403, "text/plain", b"", None]
        if self.s is not None:
            try:
                resp = self.s.get(url, headers=self.header, timeout=15)
                return [
                    resp.status_code,
                    resp.headers.get("Content-Type", "application/octet-stream"),
                    resp.content,
                    None,
                ]
            except Exception:
                pass
        try:
            import urllib.request

            req = urllib.request.Request(url, headers=self.header)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return [
                    200,
                    resp.headers.get("Content-Type", "application/octet-stream"),
                    resp.read(),
                    None,
                ]
        except Exception:
            return [403, "text/plain", b"", None]