#!/usr/bin/env python3
"""営業メール一括配信ツール（Python 標準ライブラリのみ）

コマンド:
  harvest   一覧ページ（業界団体の会員一覧など）から各社サイトURLを抜き出す
  collect   各社サイトを巡回し、公開されている連絡先メールアドレスを収集する
  import    手持ちCSV（name,url,email）を取り込む
  export    収集結果をCSVに書き出す（確認・手修正用）
  preview   送信される文面を確認する
  send      メールを送信する（--live を付けない限り送信しない）
  dashboard 見える化ダッシュボードを開く（desktop でデスクトップにアイコンを作れる）
  enrich    収集済みの宛先サイトから、文面の書き分けに使う特徴（地域・温泉・料理など）を読み取る
  unsub     配信停止アドレスを登録する
  status    進捗を表示する
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import os
import random
import re
import smtplib
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import defaultdict
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "outreach.db")
DEFAULT_CONFIG = os.path.join(HERE, "config.json")
USER_AGENT = "Mozilla/5.0 (compatible; outreach-collector/1.0)"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# 「広告・営業メールお断り」等の受信拒否表示（特定電子メール法上、表示があれば送れない）
REFUSAL_RE = re.compile(
    r"(営業|広告|宣伝|セールス|勧誘|売り込み|DM)[^。\n]{0,40}"
    r"(お断り|ご遠慮|禁止|拒否|控えて|送らないで|受け付けて?(おり)?ません)"
)
PAGE_HINTS = re.compile(
    r"contact|inquiry|toiawase|otoiawase|company|about|corporate|profile|gaiyou|info|access|"
    r"お問い?合わ?せ|会社概要|会社案内|企業情報|会社情報|アクセス|店舗情報",
    re.I,
)
# ホームページ作成サービスのひな形に入っている見本のアドレスなど（宿の本物の連絡先ではない）
BAD_EMAIL_PARTS = ("example.", "@mysite.com", "@domain.com", "@yourdomain", "@email.com", "@sample.", "sentry", "wixpress", "noreply", "no-reply", "@2x", ".png", ".jpg", ".gif", ".webp", ".svg")
PREFERRED_LOCAL = ("info", "contact", "sales", "eigyo", "office", "support", "toiawase", "inquiry")


# ---------------------------------------------------------------- DB
def db_connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS companies (
          id INTEGER PRIMARY KEY,
          name TEXT,
          url TEXT UNIQUE,
          email TEXT,
          status TEXT NOT NULL DEFAULT 'new',
          note TEXT,
          source TEXT,
          collected_at TEXT,
          sent_at TEXT,
          error TEXT
        );
        CREATE TABLE IF NOT EXISTS unsubscribes (
          email TEXT PRIMARY KEY,
          added_at TEXT
        );
        CREATE TABLE IF NOT EXISTS users (
          name TEXT PRIMARY KEY,
          pw_hash TEXT NOT NULL,
          created_at TEXT
        );
        """
    )
    cols = {r[1] for r in con.execute("PRAGMA table_info(companies)")}
    if "replied_at" not in cols:
        con.execute("ALTER TABLE companies ADD COLUMN replied_at TEXT")
    for c in ("region", "features"):
        if c not in cols:
            con.execute(f"ALTER TABLE companies ADD COLUMN {c} TEXT")
    return con


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- HTTP / HTML
class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.text: list[str] = []
        self.title = ""
        self.site_name = ""
        self.forms = 0
        self._a_href: str | None = None
        self._a_text: list[str] = []
        self._in_title = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "a" and a.get("href"):
            self._a_href, self._a_text = a["href"], []
        elif tag == "title":
            self._in_title = True
        elif tag == "form":
            self.forms += 1
        elif tag == "meta" and a.get("property") == "og:site_name":
            self.site_name = (a.get("content") or "").strip()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        elif tag == "a" and self._a_href is not None:
            self.links.append((self._a_href, "".join(self._a_text).strip()))
            self._a_href = None
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        if self._a_href is not None:
            self._a_text.append(data)
        self.text.append(data)


def fetch(url: str, timeout: int = 15) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "ja,en;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if "html" not in (r.headers.get("Content-Type") or "html"):
                return None
            raw = r.read(2_000_000)
            charset = r.headers.get_content_charset()
    except Exception:
        return None
    if not charset:
        m = re.search(rb'charset=["\']?([A-Za-z0-9_\-]+)', raw[:4000])
        charset = m.group(1).decode() if m else None
    for enc in [c for c in (charset, "utf-8", "cp932", "euc-jp") if c]:
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def parse(body: str) -> PageParser:
    p = PageParser()
    try:
        p.feed(body)
    except Exception:
        pass
    return p


def site_root(url: str) -> str:
    if "://" not in url:
        url = "https://" + url
    u = urllib.parse.urlparse(url.strip())
    return f"{u.scheme}://{u.netloc}/"


def host_of(url: str) -> str:
    h = urllib.parse.urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def robots_for(root: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    body = fetch(urllib.parse.urljoin(root, "/robots.txt"))
    if body is None:
        return None  # robots.txt なし → 制限なしとして扱う
    rp.parse(body.splitlines())
    return rp


def extract_emails(p: PageParser) -> set[str]:
    found = set()
    for href, _ in p.links:
        if href.lower().startswith("mailto:"):
            found.add(urllib.parse.unquote(href[7:].split("?")[0]))
    text = " ".join(p.text).replace("＠", "@").replace("［at］", "@").replace("[at]", "@").replace("(at)", "@")
    found.update(EMAIL_RE.findall(text))
    return {e.strip().strip(".").lower() for e in found if not any(b in e.lower() for b in BAD_EMAIL_PARTS)}


def pick_email(emails: set[str], site_host: str) -> str | None:
    if not emails:
        return None

    def score(e: str) -> tuple:
        local, _, dom = e.partition("@")
        same = dom == site_host or site_host.endswith("." + dom) or dom.endswith("." + site_host)
        return (not same, not local.startswith(PREFERRED_LOCAL), len(e))

    return sorted(emails, key=score)[0]


def clean_name(p: PageParser) -> str:
    name = p.site_name or html.unescape(p.title).strip()
    return re.split(r"\s*[|｜\-–—:：/／]\s*", name)[0].strip()[:80] if name else ""


def crawl_site(url: str, max_pages: int, delay: float) -> dict:
    root = site_root(url)
    rp = robots_for(root)
    allowed = lambda u: rp is None or rp.can_fetch(USER_AGENT, u)  # noqa: E731
    if not allowed(root):
        return {"url": root, "status": "skipped", "note": "robots.txtで収集禁止"}

    body = fetch(root)
    if body is None:
        return {"url": root, "status": "failed", "note": "サイトに接続できません"}
    top = parse(body)
    name = clean_name(top)
    pages = [top]
    seen = {root}
    candidates = []
    for href, text in top.links:
        full = urllib.parse.urljoin(root, href).split("#")[0]
        if host_of(full) != host_of(root) or full in seen:
            continue
        if PAGE_HINTS.search(href) or PAGE_HINTS.search(text):
            seen.add(full)
            candidates.append(full)
    feature_links = feature_pages(root, top, seen, 2)
    for link in candidates[: max_pages - 1] + feature_links:
        if not allowed(link):
            continue
        time.sleep(delay)
        b = fetch(link)
        if b:
            pages.append(parse(b))

    all_text = page_text(pages)
    extra = {"region": detect_region(all_text), "features": ",".join(detect_features(all_text))}
    if REFUSAL_RE.search(all_text):
        m = REFUSAL_RE.search(all_text)
        return {"url": root, "name": name, "status": "skipped", "note": f"受信拒否の表示あり: {m.group(0)[:60]}"}

    emails = set().union(*(extract_emails(p) for p in pages))
    email = pick_email(emails, host_of(root))
    if not email:
        has_form = any(p.forms for p in pages[1:])
        return {"url": root, "name": name, "status": "no_email", "note": "問い合わせフォームのみ" if has_form else "メール記載なし"}
    others = sorted(emails - {email})
    return {"url": root, "name": name, "email": email, "status": "ready",
            "note": ("他候補: " + ", ".join(others[:3])) if others else "", **extra}


def feature_pages(root: str, top, seen: set, n: int) -> list[str]:
    out = []
    for href, text in top.links:
        full = urllib.parse.urljoin(root, href).split("#")[0]
        if host_of(full) != host_of(root) or full in seen:
            continue
        if FEATURE_HINTS.search(href) or FEATURE_HINTS.search(text):
            seen.add(full)
            out.append(full)
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------- personalization
# 文面の書き分けに使う、サイト本文から読み取る特徴。左がサイト上の表現、右が文面での言い方
PREFS = {
    "北陸": ["福井県", "石川県", "富山県", "新潟県"],
    "関西": ["京都府", "兵庫県", "大阪府", "滋賀県", "奈良県", "和歌山県"],
}
PREF_NAMES = [p for v in PREFS.values() for p in v]
FEATURES = [
    (r"客室露天|露天風呂付き?(?:客室|の客室|和室|特別室)", "露天風呂付きの客室"),
    (r"貸切(?:風呂|露天|湯)|貸し切り(?:風呂|露天)|家族風呂", "貸切風呂"),
    (r"源泉(?:かけ|掛け?)流し|かけ流し|掛け流し", "源泉かけ流しの温泉"),
    (r"露天風呂", "露天風呂"),
    (r"越前がに|越前ガニ|松葉がに|松葉ガニ|香箱|せいこがに|ズワイ|蟹|カニ料理|かに料理", "カニ料理"),
    (r"但馬牛|能登牛|若狭牛|神戸牛|近江牛|黒毛和牛", "{m}の料理"),
    (r"のどぐろ|甘エビ|甘えび|白えび|白エビ|寒ぶり|寒ブリ|天然ぶり|海の幸|海鮮|地魚", "地元の海の幸"),
    (r"懐石|会席", "会席料理"),
    (r"地酒", "地酒"),
    (r"庭園|日本庭園", "庭園"),
    (r"日本海を望|海を望|オーシャンビュー|海一望|絶景|眺望", "客室からの眺め"),
    (r"創業(?:\s*(?:明治|大正|昭和|江戸|寛|天|文|元|慶)|\s*\d{4}|\s*[一二三四五六七八九十百]+(?:年|余年))|老舗旅館|老舗の宿|歴史ある宿|国の登録有形文化財", "歴史ある佇まい"),
    (r"ペットと|ペット同伴|愛犬", "ペットと泊まれるお部屋"),
]
# 特徴を探すために、トップページ以外に開くページ
FEATURE_HINTS = re.compile(r"room|guest|spa|onsen|bath|cuisine|dining|food|meal|about|concept|客室|部屋|温泉|お風呂|浴場|料理|お食事|ご夕食|宿について|館内", re.I)

# {region_message} に入る文。config.json の "region_messages" で書き換えられる
REGION_MESSAGES = {
    "北陸": "育ててもらった北陸に、マーケティングの力で恩返しをしたい。\nその思いから、地域の宿や店舗の魅力を広く伝える活動をしております。",
    "関西": "現在は大阪を拠点に、生まれ育った北陸とともに、\n関西の地域にもマーケティングの力で貢献したいと考えております。",
    "": "生まれ育った北陸と、現在拠点としている関西の地域に、\nマーケティングの力で貢献したいと考えております。",
}
# {highlight} に入る文。{a} {b} に特徴が入る
HIGHLIGHT_2 = "中でも{a}や{b}は、写真や動画で伝えることで、より多くの方に魅力が届くと感じております。"
HIGHLIGHT_1 = "中でも{a}は、写真や動画で伝えることで、より多くの方に魅力が届くと感じております。"


GENERIC_NAMES = {"my site", "home", "top", "ホーム", "トップ", "トップページ", "index", "untitled"}


def display_name(name: str | None) -> str:
    """件名・宛名用に、サイトのタイトルから宿の名前だけを取り出す"""
    n = (name or "").strip()
    n = re.sub(r"【[^】]*】|\[[^\]]*公式[^\]]*\]", "", n)
    n = re.split(r"\s*[┃│|｜]\s*", n)[0]
    n = re.sub(r"(?:公式(?:サイト|ホームページ|HP)?|オフィシャルサイト)$", "", n).strip(" 　・-")
    m = re.search(r"「([^」]{2,20})」", n)
    if m and len(n) > 15:
        n = m.group(1)
    elif len(n) > 20 and re.search(r"[\s　]", n):
        n = re.split(r"[\s　]+", n)[-1]
    return "" if n.lower() in GENERIC_NAMES else n


def detect_region(text: str) -> str:
    counts = {p: text.count(p) for p in PREF_NAMES}
    best = max(counts, key=counts.get)
    if not counts[best]:
        return ""
    return best


def region_group(pref: str) -> str:
    return next((g for g, ps in PREFS.items() if pref in ps), "")


def detect_features(text: str, top: int = 3) -> list[str]:
    """2回以上出てくる特徴を、多い順に返す（1回だけのものは、関係ない記載の可能性があるので使わない）"""
    found = []
    for pat, label in FEATURES:
        hits = re.findall(pat, text)
        if "{m}" in label and hits:
            label = label.format(m=max(set(hits), key=hits.count))  # 例: 但馬牛の料理
        if len(hits) >= 2 and label not in [l for _, l in found]:
            found.append((len(hits), label))
    labels = [l for _, l in sorted(found, key=lambda x: -x[0])]
    # 「露天風呂付きの客室」があれば、ただの「露天風呂」は重ねて言わない
    if "露天風呂付きの客室" in labels and "露天風呂" in labels:
        labels.remove("露天風呂")
    return labels[:top]


def page_text(pages) -> str:
    return "\n".join("".join(p.text) for p in pages)


# ---------------------------------------------------------------- commands
def read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8-sig") as f:
        # 「#」以降はコメントとして無視（行頭でも行の途中でも）
        return [l.split(" #")[0].split("\t#")[0].strip() for l in f if l.strip() and not l.lstrip().startswith("#")]


# 一覧ページから集めるときに除外する（SNS・予約サイト・口コミサイト・地図・行政など、営業先の自社サイトではないもの）
_EXCLUDE_LABELS = (
    "facebook twitter x instagram youtube tiktok line google yahoo apple microsoft "
    "jalan rakuten ikyu jtb knt nta rurubu booking expedia agoda trip tripadvisor hotels airbnb yukoyuko relux rlx "
    "tabelog hotpepper gnavi retty navitime mapple jorudan wikipedia amazon note ameblo hatena wordpress "
    # 宿泊・飲食の予約システム（宿の自社サイトではない）
    "489ban 489pro hotel-story reservation tl-lincoln rsv yoyaku reserve booking-engine directin "
    "jhpds ikyu-resv rwiths 3top489 ebica tablecheck toreta airreserve coubic"
).split()

_SLD = {"co", "or", "ne", "gr", "ac", "ed", "go", "lg", "ad"}


def base_domain(host: str) -> str:
    """example.co.jp / example.com のような登録ドメイン部分（en.example.co.jp → example.co.jp）"""
    parts = host.lower().split(".")
    n = 3 if len(parts) >= 3 and parts[-1] == "jp" and parts[-2] in _SLD else 2
    return ".".join(parts[-n:])


class _Excluder:
    def search(self, host: str) -> bool:
        parts = host.lower().split(".")
        if host.endswith((".go.jp", ".lg.jp")) or host in ("lin.ee", "goo.gl", "bit.ly"):
            return True
        if any(p in ("pref", "city", "town", "vill") for p in parts[:-2]):  # www.pref.kyoto.jp 等
            return True
        return any(p in _EXCLUDE_LABELS for p in parts[:-1])


EXCLUDE_HOSTS = _Excluder()


def _external_sites(page_url: str, body: str) -> dict[str, str]:
    """ページ内の外部サイト（登録ドメインが違い、除外対象でないもの）: host -> サイトのトップURL"""
    found: dict[str, str] = {}
    lh = host_of(page_url)
    for href, _ in parse(body).links:
        full = urllib.parse.urljoin(page_url, href)
        if not full.startswith("http"):
            continue
        h = host_of(full)
        if h and base_domain(h) != base_domain(lh) and not EXCLUDE_HOSTS.search(h):
            found.setdefault(h, site_root(full))
    return found


def cmd_harvest(a):
    out_hosts: dict[str, str] = {}
    follow = re.compile(a.follow) if a.follow else None
    for listing in read_lines(a.listing_file) if os.path.exists(a.listing_file) else [a.listing_file]:
        body = fetch(listing)
        if not body:
            print(f"取得失敗: {listing}", file=sys.stderr)
            continue
        if not follow:
            for h, root in _external_sites(listing, body).items():
                out_hosts.setdefault(h, root)
            time.sleep(a.delay)
            continue

        # --follow: 一覧ページ内の各社詳細ページ（同じサイト内でパターンに合うURL）を1段だけ開く
        details = []
        for href, _ in parse(body).links:
            full = urllib.parse.urljoin(listing, href).split("#")[0]
            if host_of(full) == host_of(listing) and follow.search(urllib.parse.urlparse(full).path) and full not in details:
                details.append(full)
        print(f"{listing}: 詳細ページ {len(details)} 件を確認します")
        page_sites = []
        for i, d in enumerate(details, 1):
            time.sleep(a.delay)
            b = fetch(d)
            if b:
                page_sites.append(_external_sites(d, b))
            print(f"  [{i}/{len(details)}] {d}")
        # 全ページ共通のヘッダー・フッターのリンク（半数以上のページに出るもの）は各社サイトではないので除く
        from collections import Counter

        freq = Counter(h for ps in page_sites for h in ps)
        common = {h for h, c in freq.items() if len(page_sites) >= 4 and c > len(page_sites) / 2}
        for ps in page_sites:
            for h, root in ps.items():
                if h not in common:
                    out_hosts.setdefault(h, root)
    with open(a.out, "a", encoding="utf-8") as f:
        for root in out_hosts.values():
            f.write(root + "\n")
    print(f"{len(out_hosts)} 件のサイトURLを {a.out} に追記しました")


def cmd_collect(a):
    con = db_connect(a.db)
    urls = [site_root(u) for u in read_lines(a.urls_file)]
    done = {r["url"] for r in con.execute("SELECT url FROM companies WHERE status != 'failed'")}
    todo = [u for u in dict.fromkeys(urls) if a.refresh or u not in done]
    print(f"{len(todo)} サイトを巡回します（既存 {len(urls) - len(todo)} 件はスキップ）")
    for i, u in enumerate(todo, 1):
        r = crawl_site(u, a.max_pages, a.delay)
        con.execute(
            """INSERT INTO companies(name,url,email,status,note,source,collected_at,region,features)
               VALUES(?,?,?,?,?,'crawl',?,?,?)
               ON CONFLICT(url) DO UPDATE SET name=excluded.name,email=excluded.email,status=excluded.status,
               note=excluded.note,collected_at=excluded.collected_at,region=excluded.region,features=excluded.features
               WHERE companies.status NOT IN ('sent','unsubscribed')""",
            (r.get("name"), r["url"], r.get("email"), r["status"], r.get("note"), now(), r.get("region"), r.get("features")),
        )
        con.commit()
        print(f"[{i}/{len(todo)}] {r['status']:9} {r.get('email') or '-':35} {r.get('name') or ''}  {r['url']}")
        time.sleep(a.delay)
    # 別々のサイトで同じアドレスが見つかった場合は、宿ではなくサイト制作会社などの連絡先の可能性が高いので除外する
    shared = [r[0] for r in con.execute(
        "SELECT email FROM companies WHERE email IS NOT NULL GROUP BY email HAVING COUNT(DISTINCT url) > 1")]
    for em in shared:
        n = con.execute("UPDATE companies SET status='excluded', note='複数のサイトで同じアドレス（制作会社などの可能性）' "
                        "WHERE email=? AND status='ready'", (em,)).rowcount
        if n:
            print(f"除外: {em} は {n} サイトで共通のアドレスのため送信対象から外しました")
    con.commit()


def cmd_enrich(a):
    """収集済みの宛先（送信前）のサイトを開き直して、地域と特徴だけを読み取る"""
    con = db_connect(a.db)
    for r in con.execute("SELECT id,email FROM companies WHERE status='ready'").fetchall():
        if any(b in (r["email"] or "").lower() for b in BAD_EMAIL_PARTS):
            con.execute("UPDATE companies SET status='excluded', note='見本のアドレス（ホームページのひな形）' WHERE id=?", (r["id"],))
            print(f"除外: {r['email']} は宿の本物の連絡先ではないため送信対象から外しました")
    con.commit()
    q = "SELECT id,url,name FROM companies WHERE status='ready'" + ("" if a.refresh else " AND features IS NULL")
    rows = con.execute(q).fetchall()
    print(f"{len(rows)} 件のサイトから特徴を読み取ります")
    for i, r in enumerate(rows, 1):
        root = site_root(r["url"])
        body = fetch(root)
        if body is None:
            print(f"[{i}/{len(rows)}] 接続できません  {root}")
            continue
        top = parse(body)
        pages = [top]
        for link in feature_pages(root, top, {root}, a.max_pages - 1):
            time.sleep(a.delay)
            b = fetch(link)
            if b:
                pages.append(parse(b))
        text = page_text(pages)
        region, feats = detect_region(text), detect_features(text)
        con.execute("UPDATE companies SET region=?, features=? WHERE id=?", (region, ",".join(feats), r["id"]))
        con.commit()
        print(f"[{i}/{len(rows)}] {region or '地域不明':5} {'・'.join(feats) or '特徴なし':30} {r['name'] or ''}")
        time.sleep(a.delay)


def cmd_import(a):
    con = db_connect(a.db)
    n = 0
    with open(a.csv_file, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            email = (row.get("email") or "").strip().lower() or None
            url = site_root(row["url"]) if row.get("url") else f"manual:{email}"
            con.execute(
                """INSERT INTO companies(name,url,email,status,note,source,collected_at) VALUES(?,?,?,?,?,'csv',?)
                   ON CONFLICT(url) DO UPDATE SET name=excluded.name,email=excluded.email,status=excluded.status
                   WHERE companies.status NOT IN ('sent','unsubscribed')""",
                (row.get("name"), url, email, "ready" if email else "new", row.get("note"), now()),
            )
            n += 1
    con.commit()
    print(f"{n} 件を取り込みました")


def cmd_export(a):
    con = db_connect(a.db)
    rows = con.execute("SELECT name,url,email,status,note,sent_at,error FROM companies ORDER BY id").fetchall()
    with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "url", "email", "status", "note", "sent_at", "error"])
        w.writerows([tuple(r) for r in rows])
    print(f"{len(rows)} 件を {a.out} に書き出しました（Excelで開けます）")


def cmd_unsub(a):
    con = db_connect(a.db)
    for e in a.emails:
        con.execute("INSERT OR IGNORE INTO unsubscribes VALUES(?,?)", (e.lower(), now()))
        con.execute("UPDATE companies SET status='unsubscribed' WHERE email=?", (e.lower(),))
    con.commit()
    print(f"{len(a.emails)} 件を配信停止にしました")


def cmd_status(a):
    con = db_connect(a.db)
    for r in con.execute("SELECT status, COUNT(*) c FROM companies GROUP BY status ORDER BY c DESC"):
        print(f"{r['status']:13} {r['c']}")
    today = dt.date.today().isoformat()
    print(f"本日の送信数   {con.execute('SELECT COUNT(*) FROM companies WHERE sent_at LIKE ?', (today + '%',)).fetchone()[0]}")
    print(f"配信停止登録   {con.execute('SELECT COUNT(*) FROM unsubscribes').fetchone()[0]}")


# ---------------------------------------------------------------- mail
def load_config(path: str) -> dict:
    if not os.path.exists(path):
        sys.exit(f"{path} がありません。config.example.json をコピーして作成してください。")
    with open(path, encoding="utf-8-sig") as f:
        try:
            cfg = json.load(f)
        except json.JSONDecodeError as e:
            sys.exit(f"{path} の {e.lineno} 行目の書き方に誤りがあります（\" や , の抜け・全角記号など）: {e.msg}")
    s = cfg["sender"]
    missing = [k for k in ("name", "email", "address", "phone") if not s.get(k)]
    if missing:
        sys.exit(f"config.json の sender に必須項目がありません: {missing}（特定電子メール法の表示義務のため）")
    return cfg


def sender_label(s: dict) -> str:
    """差出人の表記。会社名（屋号）があれば「会社名 氏名」、なければ氏名だけ"""
    return f"{s['company']} {s['name']}" if s.get("company") else s["name"]


def render(cfg: dict, template_path: str, row: sqlite3.Row) -> tuple[str, str]:
    with open(template_path, encoding="utf-8") as f:
        raw = f.read()
    first, _, body = raw.partition("\n")
    if not first.lower().startswith("subject:"):
        sys.exit("テンプレートの1行目は 'Subject: 件名' にしてください")
    s = cfg["sender"]
    vars_ = defaultdict(str, {**{f"sender_{k}": v for k, v in s.items()}, "company": display_name(row["name"]) or "貴館", "url": row["url"]})
    # {sender_intro}: 「会社名の氏名」、会社名（屋号）がなければ「氏名」
    vars_["sender_intro"] = f"{s['company']}の{s['name']}" if s.get("company") else s["name"]
    # 宛先ごとの書き分け（enrich / collect で読み取った地域と特徴を使う）
    keys = row.keys()
    pref = (row["region"] if "region" in keys else "") or ""
    feats = [f for f in ((row["features"] if "features" in keys else "") or "").split(",") if f]
    msgs = {**REGION_MESSAGES, **cfg.get("region_messages", {})}
    vars_["region"] = pref
    vars_["region_message"] = msgs.get(region_group(pref), msgs[""])
    vars_["highlight"] = (HIGHLIGHT_2.format(a=feats[0], b=feats[1]) if len(feats) >= 2
                          else HIGHLIGHT_1.format(a=feats[0]) if feats else "")
    subject = first[8:].strip().format_map(vars_)
    unsub = cfg.get("unsubscribe_email") or s["email"]
    footer = (
        "\n\n――――――――――――――――――――\n"
        f"{s['company'] + '　' if s.get('company') else ''}{s['name']}\n{s['address']}\nTEL: {s['phone']}\nMail: {s['email']}\n"
        f"{s.get('website', '')}\n"
        "――――――――――――――――――――\n"
        "今後このようなご案内が不要な場合は、お手数ですが本メールに「配信停止」とご返信いただくか、\n"
        f"{unsub} までご連絡ください。以後お送りいたしません。\n"
    )
    text = body.lstrip("\n").format_map(vars_)
    text = re.sub(r"\n{3,}", "\n\n", text)  # 空になった差し込み行を詰める
    return subject, text.rstrip() + footer


SECRETS_FILE = os.path.join(HERE, "secrets.json")


def secret(name: str) -> str | None:
    """環境変数 → secrets.json の順に探す（タスク スケジューラからの実行でも読めるように）"""
    if os.environ.get(name):
        return os.environ[name]
    if os.path.exists(SECRETS_FILE):
        with open(SECRETS_FILE, encoding="utf-8") as f:
            return (json.load(f).get(name) or "").strip() or None
    return None


def need_secret(name: str, label: str = "") -> str:
    return secret(name) or sys.exit(f"{name}{label} が未設定です。secrets.json に書くか環境変数で設定してください（README参照）")


def send_resend(cfg, to, subject, text):
    key = need_secret("RESEND_API_KEY")
    s = cfg["sender"]
    unsub = cfg.get("unsubscribe_email") or s["email"]
    payload = {
        "from": formataddr((sender_label(s), cfg.get("from_email") or s["email"])),
        "to": [to],
        "reply_to": s["email"],
        "subject": subject,
        "text": text,
        "headers": {"List-Unsubscribe": f"<mailto:{unsub}?subject=unsubscribe>"},
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


def send_gmail(cfg, to, subject, text):
    user = need_secret("GMAIL_ADDRESS")
    pw = need_secret("GMAIL_APP_PASSWORD", "（アプリパスワード）")
    s = cfg["sender"]
    unsub = cfg.get("unsubscribe_email") or s["email"]
    m = EmailMessage()
    m["From"] = formataddr((sender_label(s), user))
    m["To"] = to
    m["Reply-To"] = s["email"]
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain=user.split("@")[1])
    m["List-Unsubscribe"] = f"<mailto:{unsub}?subject=unsubscribe>"
    m.set_content(text)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.ehlo()
        # AUTH PLAIN だと誤ったパスワードで接続が切れるだけのことがあるため、LOGIN でエラー内容を受け取る
        smtp.esmtp_features["auth"] = "LOGIN"
        try:
            smtp.login(user, pw)
        except smtplib.SMTPAuthenticationError:
            sys.exit("Gmail にログインできません。GMAIL_ADDRESS と、そのアカウントで発行したアプリパスワード（英小文字16文字）を確認してください。")
        smtp.send_message(m)


def sendable(con, limit: int) -> list[sqlite3.Row]:
    return con.execute(
        """SELECT * FROM companies c WHERE status='ready' AND email IS NOT NULL
           AND email NOT IN (SELECT email FROM unsubscribes)
           AND email NOT IN (SELECT email FROM companies WHERE sent_at IS NOT NULL AND email IS NOT NULL)
           GROUP BY email ORDER BY id LIMIT ?""",
        (limit,),
    ).fetchall()


def cmd_preview(a):
    cfg = load_config(a.config)
    con = db_connect(a.db)
    rows = sendable(con, a.n)
    if not rows:
        print("送信可能な宛先がありません（status=ready のものが対象です）")
    for r in rows:
        subject, text = render(cfg, a.template, r)
        info = f"（地域: {r['region'] or '不明'} / 特徴: {(r['features'] or 'なし').replace(',', '・')}）"
        print(f"To: {r['email']}  {info}\nSubject: {subject}\n\n{text}\n{'=' * 60}")


class _Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, x):
        for st in self.streams:
            try:
                st.write(x)
                st.flush()
            except Exception:
                pass

    def flush(self):
        pass


LOG_FILE = os.path.join(HERE, "send.log")


def cmd_send(a):
    if a.log:
        logf = open(LOG_FILE, "a", encoding="utf-8")
        sys.stdout = sys.stderr = _Tee(sys.__stdout__, logf)
        print(f"\n===== {now()} 自動送信を開始 =====")
    try:
        _send(a)
    except SystemExit as e:
        if e.code not in (None, 0):
            print(f"エラーで終了: {e.code}")
        raise
    except Exception as e:  # noqa: BLE001
        print(f"予期しないエラー: {e!r}")
        raise
    finally:
        if a.log:
            print(f"===== {now()} 終了 =====")


def _send(a):
    cfg = load_config(a.config)
    con = db_connect(a.db)
    daily = int(cfg.get("daily_limit", 50))
    today = dt.date.today().isoformat()
    sent_today = con.execute("SELECT COUNT(*) FROM companies WHERE sent_at LIKE ?", (today + "%",)).fetchone()[0]
    quota = max(0, min(daily - sent_today, a.limit or daily))
    rows = sendable(con, quota)
    provider = cfg.get("provider", "resend")
    sender = {"resend": send_resend, "gmail": send_gmail}[provider]
    lo, hi = cfg.get("interval_seconds", [30, 90])
    if a.test_to:
        rows = rows[:3]
        mode = f"テスト送信（宛先はすべて {a.test_to}。送信済みにはしません）"
    else:
        mode = "本番送信" if a.live else "ドライラン（送信しません。本番は --live）"
    print(f"{mode} / provider={provider} / 本日送信済 {sent_today}/{daily} / 今回 {len(rows)} 件")
    for i, r in enumerate(rows, 1):
        subject, text = render(cfg, a.template, r)
        if a.test_to:
            sender(cfg, a.test_to, "[テスト] " + subject, f"（本来の宛先: {r['email']}）\n\n" + text)
            print(f"[{i}] テスト送信 {a.test_to} ← 本来 {r['email']}")
            continue
        if not a.live:
            print(f"[{i}] (dry) {r['email']}  {subject}")
            continue
        try:
            sender(cfg, r["email"], subject, text)
            con.execute("UPDATE companies SET status='sent', sent_at=?, error=NULL WHERE id=?", (now(), r["id"]))
            print(f"[{i}/{len(rows)}] 送信 {r['email']}")
        except (urllib.error.HTTPError) as e:
            err = f"{e.code} {e.read().decode(errors='replace')[:200]}"
            con.execute("UPDATE companies SET status='failed', error=? WHERE id=?", (err, r["id"]))
            print(f"[{i}/{len(rows)}] 失敗 {r['email']}: {err}")
            if e.code in (401, 403, 429):
                con.commit()
                sys.exit("認証エラーまたはレート制限のため中断しました")
        except Exception as e:  # noqa: BLE001
            con.execute("UPDATE companies SET status='failed', error=? WHERE id=?", (str(e)[:200], r["id"]))
            print(f"[{i}/{len(rows)}] 失敗 {r['email']}: {e}")
        con.commit()
        if i < len(rows):
            time.sleep(random.uniform(lo, hi))


# ---------------------------------------------------------------- schedule (毎日の自動送信)
TASK_NAME = "SalesOutreachDailySend"
DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}


def task_xml(python: str, script: str, at: str, days: list[str]) -> str:
    from xml.sax.saxutils import escape

    start = f"{dt.date.today().isoformat()}T{at}:00"
    day_xml = "".join(f"<{DAY_NAMES[d]} />" for d in days)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>営業メールの毎日自動送信（outreach.py send --live）</Description></RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByWeek><DaysOfWeek>{day_xml}</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek>
    </CalendarTrigger>
  </Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT8H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python)}</Command>
      <Arguments>"{escape(script)}" send --live --log</Arguments>
      <WorkingDirectory>{escape(HERE)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def preflight(a) -> list[str]:
    """自動送信を登録する前に、送信に必要なものが揃っているか確認する"""
    problems = []
    if not os.path.exists(DEFAULT_CONFIG):
        problems.append("config.json がありません")
        return problems
    with open(DEFAULT_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    s = cfg.get("sender", {})
    miss = [k for k in ("name", "email", "address", "phone") if not s.get(k)]
    if miss:
        problems.append(f"config.json の sender に未記入があります: {miss}")
    if "your-domain" in json.dumps(cfg) or any(w in json.dumps(cfg, ensure_ascii=False) for w in ("サンプル", "山田 太郎", "000-0000")):
        problems.append("config.json にサンプルの値が残っています（your-domain・株式会社サンプル・山田 太郎 等）")
    if not os.path.exists(os.path.join(HERE, "template.txt")):
        problems.append("template.txt がありません")
    elif "（ここに" in open(os.path.join(HERE, "template.txt"), encoding="utf-8").read():
        problems.append("template.txt にサンプルの文言（「（ここに…」）が残っています")
    keys = ["RESEND_API_KEY"] if cfg.get("provider", "resend") == "resend" else ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"]
    for k in keys:
        if not secret(k):
            problems.append(f"{k} が未設定です（secrets.json に書いてください）")
    return problems


def cmd_schedule(a):
    import subprocess

    script = os.path.abspath(__file__)
    is_win = sys.platform.startswith("win")

    if a.action == "status":
        if is_win:
            r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/V", "/FO", "LIST"], capture_output=True, text=True)
            if r.returncode != 0:
                print("自動送信は登録されていません")
            else:
                keep = ("次回の実行時刻", "前回の実行時刻", "前回の結果", "状態", "Next Run Time", "Last Run Time", "Last Result", "Status")
                print("\n".join(l for l in r.stdout.splitlines() if l.strip().startswith(keep)))
        else:
            print("Windows 以外では crontab -l で確認してください")
        if os.path.exists(LOG_FILE):
            with open(LOG_FILE, encoding="utf-8") as f:
                tail = f.readlines()[-15:]
            print("\n--- send.log（最新15行）---\n" + "".join(tail))
        return

    if a.action == "off":
        if is_win:
            r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], capture_output=True, text=True)
            print("自動送信を停止しました" if r.returncode == 0 else "自動送信は登録されていません")
        else:
            print("crontab -e で outreach.py の行を削除してください")
        return

    # on
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", a.time):
        sys.exit("--time は 09:30 のように HH:MM で指定してください")
    days = [d.strip().lower() for d in a.days.split(",")]
    if any(d not in DAY_NAMES for d in days):
        sys.exit("--days は mon,tue,wed,thu,fri のように指定してください")
    problems = preflight(a)
    if problems:
        print("自動送信を登録する前に、次を直してください:")
        print("\n".join(f"  - {p}" for p in problems))
        sys.exit(1)

    day_jp = "・".join("月火水木金土日"[list(DAY_NAMES).index(d)] for d in days)
    if is_win:
        import tempfile

        # python.exe ではなく pythonw.exe を使い、実行時に黒い画面を出さない
        py = sys.executable
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        py = pyw if os.path.exists(pyw) else py
        fd, path = tempfile.mkstemp(suffix=".xml")
        os.close(fd)
        with open(path, "w", encoding="utf-16") as f:
            f.write(task_xml(py, script, a.time, days))
        r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", path, "/F"], capture_output=True, text=True)
        os.remove(path)
        if r.returncode != 0:
            sys.exit("登録に失敗しました: " + (r.stderr or r.stdout).strip())
        print(f"自動送信を登録しました: 毎週 {day_jp} の {a.time} に送信します（1日の上限は config.json の daily_limit）")
        print("PCの電源が切れていた場合は、次に起動したときに送信します。結果は send.log に記録されます。")
        print("状態の確認: py outreach.py schedule status ／ 停止: py outreach.py schedule off")
    else:
        hh, mm = a.time.split(":")
        dow = ",".join(str((list(DAY_NAMES).index(d) + 1) % 7) for d in days)
        print("Windows 以外では、crontab -e で次の1行を追加してください:")
        print(f'{mm} {hh} * * {dow} cd "{HERE}" && "{sys.executable}" "{script}" send --live --log')


# ---------------------------------------------------------------- users / auth
def hash_password(pw: str) -> str:
    import hashlib
    import secrets

    salt = secrets.token_bytes(16)
    if hasattr(hashlib, "scrypt"):
        dk = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return f"scrypt${salt.hex()}${dk.hex()}"
    # 古いPython（macOS標準のPython等）は scrypt が無いので PBKDF2 を使う
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000)
    return f"pbkdf2$600000${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    import hashlib
    import hmac

    try:
        parts = stored.split("$")
        if parts[0] == "scrypt":
            got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(parts[1]), n=2**14, r=8, p=1, dklen=32)
            return hmac.compare_digest(got.hex(), parts[2])
        if parts[0] == "pbkdf2":
            got = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(parts[2]), int(parts[1]))
            return hmac.compare_digest(got.hex(), parts[3])
    except Exception:
        pass
    return False


def cmd_user(a):
    import getpass

    con = db_connect(a.db)
    if a.action == "list":
        rows = con.execute("SELECT name, created_at FROM users ORDER BY name").fetchall()
        print("\n".join(f"{r['name']}  （作成 {r['created_at']}）" for r in rows) or "ユーザーはまだいません")
        return
    if not a.name:
        sys.exit("ユーザー名を指定してください（例: user add yamada）")
    if a.action == "remove":
        n = con.execute("DELETE FROM users WHERE name=?", (a.name,)).rowcount
        con.commit()
        print(f"{a.name} を削除しました" if n else f"{a.name} は存在しません")
        return
    # add / passwd
    exists = con.execute("SELECT 1 FROM users WHERE name=?", (a.name,)).fetchone()
    if a.action == "add" and exists:
        sys.exit(f"{a.name} は既に存在します（パスワード変更は user passwd {a.name}）")
    if a.action == "passwd" and not exists:
        sys.exit(f"{a.name} は存在しません")
    ask = input if a.show else getpass.getpass
    if a.show:
        print("※入力した文字は画面に表示されます")
    pw = ask("パスワード（8文字以上）: ").strip() if a.show else ask("パスワード（8文字以上・入力しても画面には表示されません）: ")
    if len(pw) < 8:
        sys.exit("パスワードは8文字以上にしてください")
    if (ask("もう一度: ").strip() if a.show else ask("もう一度: ")) != pw:
        sys.exit("パスワードが一致しません")
    con.execute("INSERT OR REPLACE INTO users VALUES(?,?,?)", (a.name, hash_password(pw), now()))
    con.commit()
    print(f"{a.name} を{'登録' if a.action == 'add' else '更新'}しました")


# ---------------------------------------------------------------- dashboard
# ダッシュボードから手動で付けられるステータス（返信・商談の記録など）
MANUAL_STATUSES = {"ready", "replied", "meeting", "unsubscribed", "excluded"}


def last_auto_run() -> dict | None:
    """send.log から最後の自動送信の開始時刻・送信数・途中で止まったかを読む"""
    path = os.path.join(HERE, "send.log")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()[-400:]
    starts = [i for i, l in enumerate(lines) if "自動送信を開始" in l]
    if not starts:
        return None
    block = lines[starts[-1]:]
    errs = [l.strip() for l in block if ("失敗" in l or "エラー" in l or "中断" in l)]
    m = re.search(r"今回 (\d+) 件", "".join(block[:3]))
    return {
        "started": block[0].strip("= \n").replace(" 自動送信を開始", ""),
        "finished": any(l.startswith("=====") and "終了" in l for l in block[1:]),
        "planned": int(m.group(1)) if m else None,
        "sent": sum(1 for l in block if re.match(r"\[\d+/\d+\] 送信 ", l)),
        "errors": len(errs), "last_error": errs[-1] if errs else "",
    }


# 失敗の理由が、相手ではなくこちらのネット接続にあると考えられるもの（送り直してよい）
NET_ERROR_SQL = ("error LIKE '%getaddrinfo%' OR error LIKE '%timed out%' OR error LIKE '%Errno 10060%' "
                 "OR error LIKE '%Errno 10065%' OR error LIKE '%Errno 11001%' OR error LIKE '%Network is unreachable%' "
                 "OR error LIKE '%Connection unexpectedly closed%' OR error LIKE '%Connection reset%'")
TASK_RESULTS = {"0": "正常に終了", "267009": "実行中", "267011": "まだ一度も実行されていない",
                "-2147023829": "途中で打ち切られた（PCのスリープ・シャットダウンなど）",
                "-2147020576": "ログオンしていないため実行できなかった", "1": "エラーで終了"}


def task_info() -> dict | None:
    """Windows のタスクスケジューラに登録した自動送信の状態（Windows 以外は None）"""
    if not sys.platform.startswith("win"):
        return None
    import subprocess

    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/V", "/FO", "LIST"],
                           capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return {"registered": None}
    if r.returncode != 0:
        return {"registered": False}
    keys = {"次回の実行時刻": "next", "Next Run Time": "next", "前回の実行時刻": "last", "Last Run Time": "last",
            "前回の結果": "result", "Last Result": "result", "状態": "state", "Status": "state"}
    out = {"registered": True}
    for line in r.stdout.splitlines():
        k, _, v = line.partition(":")
        if k.strip() in keys and keys[k.strip()] not in out:
            out[keys[k.strip()]] = v.strip()
    out["result_text"] = TASK_RESULTS.get(out.get("result", ""), out.get("result", ""))
    return out


def dashboard_data(con) -> dict:
    by_status = {r["status"]: r["c"] for r in con.execute("SELECT status, COUNT(*) c FROM companies GROUP BY status")}
    one = lambda q, *a: con.execute(q, a).fetchone()[0]  # noqa: E731
    daily = [dict(r) for r in con.execute(
        """SELECT substr(sent_at,1,10) d, COUNT(*) c FROM companies WHERE sent_at IS NOT NULL
           AND sent_at >= date('now','localtime','-29 days') GROUP BY d ORDER BY d""")]
    rows = [dict(r) for r in con.execute(
        "SELECT id,name,url,email,status,note,collected_at,sent_at,replied_at,error,region,features FROM companies ORDER BY id DESC")]
    bad = " OR ".join("email LIKE ?" for _ in BAD_EMAIL_PARTS)
    return {
        "generated_at": now(),
        "today": dt.date.today().isoformat(),
        "totals": {
            "collected": one("SELECT COUNT(*) FROM companies"),
            "with_email": one("SELECT COUNT(*) FROM companies WHERE email IS NOT NULL"),
            "sent": one("SELECT COUNT(*) FROM companies WHERE sent_at IS NOT NULL"),
            "replied": one("SELECT COUNT(*) FROM companies WHERE status IN ('replied','meeting')"),
            "meeting": one("SELECT COUNT(*) FROM companies WHERE status='meeting'"),
            "unsubscribed": one("SELECT COUNT(*) FROM unsubscribes"),
            "ready": by_status.get("ready", 0),
            "sent_today": one("SELECT COUNT(*) FROM companies WHERE sent_at LIKE ?", dt.date.today().isoformat() + "%"),
        },
        "by_status": by_status,
        "auto": last_auto_run(),
        "health": {
            "task": task_info(),
            "net_failed": one(f"SELECT COUNT(*) FROM companies WHERE status='failed' AND ({NET_ERROR_SQL})"),
            "bad_ready": one(f"SELECT COUNT(*) FROM companies WHERE status='ready' AND ({bad})", *[f"%{b}%" for b in BAD_EMAIL_PARTS]),
            "weekday": dt.date.today().weekday(),
            "now": dt.datetime.now().strftime("%H:%M"),
        },
        "daily": daily,
        "rows": rows,
    }


def cmd_dashboard(a):
    import secrets
    import threading
    from http.cookies import SimpleCookie
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    con = db_connect(a.db)
    if not con.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        sys.exit("ログインユーザーがいません。先に作成してください:  python3 outreach.py user add あなたの名前")
    con.close()

    cfg = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as f:
            cfg = json.load(f)
    goal = int(cfg.get("goal", 1000))
    daily_limit = int(cfg.get("daily_limit", 50))
    # 画面に出す屋号・サービス名（config.json の "brand"。未設定なら仮の名前）
    brand = html.escape(str(cfg.get("brand") or "屋号（仮）"))
    with open(os.path.join(HERE, "dashboard.html"), encoding="utf-8") as f:
        page = f.read().replace("{{BRAND}}", brand).encode()
    with open(os.path.join(HERE, "login.html"), encoding="utf-8") as f:
        login_page = f.read().replace("{{BRAND}}", brand).encode()

    SESSION_TTL = 12 * 3600
    sessions: dict[str, tuple[str, float]] = {}  # token -> (user, expires)
    failures: dict[str, list[float]] = {}  # ip -> 失敗時刻
    lock = threading.Lock()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, to, headers=None):
            self._send(303, b"", "text/plain", {"Location": to, **(headers or {})})

        def _user(self) -> str | None:
            c = SimpleCookie(self.headers.get("Cookie", ""))
            tok = c["sid"].value if "sid" in c else None
            with lock:
                s_ = sessions.get(tok) if tok else None
                if not s_ or s_[1] < time.time():
                    sessions.pop(tok, None)
                    return None
                sessions[tok] = (s_[0], time.time() + SESSION_TTL)
                return s_[0]

        def _body(self) -> bytes:
            return self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000))

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/login":
                return self._send(200, login_page, "text/html; charset=utf-8")
            user = self._user()
            if path == "/":
                return self._send(200, page, "text/html; charset=utf-8") if user else self._redirect("/login")
            if path == "/api/data":
                if not user:
                    return self._send(401, b'{"error":"login required"}')
                con = db_connect(a.db)
                d = dashboard_data(con)
                con.close()
                d.update(goal=goal, daily_limit=daily_limit, user=user)
                return self._send(200, json.dumps(d, ensure_ascii=False).encode())
            self._send(404, b"{}")

        def do_POST(self):
            path = self.path.split("?")[0]
            ip = self.client_address[0]
            if path == "/login":
                with lock:
                    recent = [t for t in failures.get(ip, []) if t > time.time() - 300]
                    failures[ip] = recent
                if len(recent) >= 5:
                    return self._redirect("/login?e=locked")
                form = urllib.parse.parse_qs(self._body().decode(errors="replace"))
                name = (form.get("user") or [""])[0].strip()
                pw = (form.get("password") or [""])[0]
                con = db_connect(a.db)
                row = con.execute("SELECT pw_hash FROM users WHERE name=?", (name,)).fetchone()
                con.close()
                ok = verify_password(pw, row["pw_hash"] if row else hash_password("dummy-to-equalize-timing"))
                if not (row and ok):
                    with lock:
                        failures.setdefault(ip, []).append(time.time())
                    return self._redirect("/login?e=1")
                tok = secrets.token_urlsafe(32)
                with lock:
                    failures.pop(ip, None)
                    sessions[tok] = (name, time.time() + SESSION_TTL)
                return self._redirect("/", {"Set-Cookie": f"sid={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_TTL}"})
            if path == "/logout":
                c = SimpleCookie(self.headers.get("Cookie", ""))
                if "sid" in c:
                    with lock:
                        sessions.pop(c["sid"].value, None)
                return self._redirect("/login?e=out", {"Set-Cookie": "sid=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})

            # 独自ヘッダー必須 = 他サイトからのブラウザ経由の書き換えを防ぐ
            if path not in ("/api/status", "/api/retry_failed") or self.headers.get("X-Outreach") != "1":
                return self._send(403, b'{"error":"forbidden"}')
            if not self._user():
                return self._send(401, b'{"error":"login required"}')
            if path == "/api/retry_failed":
                try:
                    action = json.loads(self._body() or b"{}").get("action")
                except Exception:
                    action = None
                con = db_connect(a.db)
                if action == "retry":  # ネット切れで失敗したものを送信待ちに戻す
                    n = con.execute(f"UPDATE companies SET status='ready', error=NULL WHERE status='failed' AND ({NET_ERROR_SQL})").rowcount
                elif action == "exclude_bad":  # 見本のアドレスを送信対象から外す
                    bad = " OR ".join("email LIKE ?" for _ in BAD_EMAIL_PARTS)
                    n = con.execute(f"UPDATE companies SET status='excluded', note='見本のアドレス（ホームページのひな形）' "
                                    f"WHERE status='ready' AND ({bad})", [f"%{b}%" for b in BAD_EMAIL_PARTS]).rowcount
                else:
                    con.close()
                    return self._send(400, b'{"error":"bad action"}')
                con.commit()
                con.close()
                return self._send(200, json.dumps({"ok": True, "count": n}).encode())
            try:
                body = json.loads(self._body() or b"{}")
                cid, status = int(body["id"]), body["status"]
            except Exception:
                return self._send(400, b'{"error":"bad request"}')
            if status not in MANUAL_STATUSES:
                return self._send(400, b'{"error":"bad status"}')
            con = db_connect(a.db)
            row = con.execute("SELECT email FROM companies WHERE id=?", (cid,)).fetchone()
            if not row:
                con.close()
                return self._send(404, b'{"error":"not found"}')
            replied = now() if status in ("replied", "meeting") else None
            con.execute("UPDATE companies SET status=?, replied_at=COALESCE(?, replied_at) WHERE id=?", (status, replied, cid))
            if status == "unsubscribed" and row["email"]:
                con.execute("INSERT OR IGNORE INTO unsubscribes VALUES(?,?)", (row["email"].lower(), now()))
            con.commit()
            con.close()
            self._send(200, b'{"ok":true}')

    url = f"http://127.0.0.1:{a.port}/"
    try:
        srv = ThreadingHTTPServer((a.host, a.port), H)
    except OSError:
        # すでに起動している（デスクトップのアイコンを2回押したなど）→ 画面だけ開く
        if dashboard_running(a.port):
            if not a.no_browser:
                open_window(url, a.app)
            return
        sys.exit(f"ポート {a.port} は別のソフトが使っています。--port 8766 のように別の番号を指定してください")
    print(f"ダッシュボード: {url}  （終了は Ctrl+C）")
    if a.host not in ("127.0.0.1", "localhost"):
        print(f"注意: {a.host} で待ち受けています。同じネットワークの他の端末からも開けます（通信は暗号化されません）。")
    if not a.no_browser:
        open_window(url, a.app)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


# ---------------------------------------------------------------- デスクトップアプリ化（Windows）
def dashboard_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=2) as r:
            return r.status == 200 and "営業メール ダッシュボード" in r.read(20000).decode("utf-8", "replace")
    except Exception:
        return False


def app_browser() -> str | None:
    """アプリのような専用ウィンドウで開ける Edge / Chrome の場所"""
    import shutil

    cands = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                      os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    cands += [shutil.which(n) or "" for n in ("msedge", "google-chrome", "chromium", "chrome")]
    return next((c for c in cands if c and os.path.exists(c)), None)


def open_window(url: str, app: bool) -> None:
    import subprocess
    import webbrowser

    exe = app_browser() if app else None
    if exe:
        subprocess.Popen([exe, f"--app={url}", "--window-size=1280,900"])
    else:
        webbrowser.open(url)


def _icon_png(size: int = 64) -> bytes:
    """ブランド色（赤）の角丸四角に白い封筒を描いたアイコン（PNG）"""
    import struct
    import zlib

    red, white = (200, 16, 46, 255), (255, 255, 255, 255)
    r = size // 6
    px = []
    for y in range(size):
        row = []
        for x in range(size):
            dx = max(r - x, 0, x - (size - 1 - r)); dy = max(r - y, 0, y - (size - 1 - r))
            c = red if dx * dx + dy * dy <= r * r else (0, 0, 0, 0)
            # 封筒: 外枠と、上辺から中央へのV字
            L, R, T, B = size * 0.2, size * 0.8, size * 0.3, size * 0.7
            w = max(1.0, size / 26)
            if L <= x <= R and T <= y <= B:
                edge = min(x - L, R - x, y - T, B - y) < w
                mid = (L + R) / 2
                vy = T + (B - T) * 0.55 * (1 - abs(x - mid) / (mid - L))
                if edge or abs(y - vy) < w:
                    c = white
            row.append(c)
        px.append(row)
    raw = b"".join(b"\x00" + bytes(v for p in row for v in p) for row in px)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_icon(path: str) -> None:
    import struct

    imgs = [(s, _icon_png(s)) for s in (16, 32, 48, 64, 128, 256)]
    head = struct.pack("<HHH", 0, 1, len(imgs))
    off = 6 + 16 * len(imgs)
    dirs, data = b"", b""
    for s, png in imgs:
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), off + len(data))
        data += png
    with open(path, "wb") as f:
        f.write(head + dirs + data)


def cmd_desktop(a):
    """デスクトップに、ダッシュボードを開くアイコンを作る（Windows）"""
    import subprocess

    if not sys.platform.startswith("win"):
        sys.exit("この機能は Windows 用です")
    con = db_connect(a.db)
    if not con.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        sys.exit("先にログインユーザーを作成してください:  py outreach.py user add あなたの名前")
    con.close()
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    icon = os.path.join(HERE, "dashboard.ico")
    write_icon(icon)
    script = os.path.abspath(__file__)
    db = os.path.abspath(a.db)
    ps = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d $env:OUT_NAME));"
        "$s.TargetPath=$env:OUT_PYW;"
        "$q=[char]34;$s.Arguments=($q+$env:OUT_SCRIPT+$q+' --db '+$q+$env:OUT_DB+$q+' dashboard --app');"
        "$s.WorkingDirectory=$env:OUT_DIR;$s.IconLocation=$env:OUT_ICON;"
        "$s.Description='営業メール ダッシュボード';$s.Save();Write-Output (Join-Path $d $env:OUT_NAME)"
    )
    env = {**os.environ, "OUT_NAME": f"{a.name}.lnk", "OUT_PYW": pyw, "OUT_SCRIPT": script, "OUT_DB": db,
           "OUT_DIR": HERE, "OUT_ICON": icon}
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, env=env)
    if r.returncode != 0:
        sys.exit("アイコンを作れませんでした: " + (r.stderr or r.stdout).strip()[:300])
    print(f"デスクトップにアイコンを作りました: {r.stdout.strip()}")
    print("ダブルクリックすると、ダッシュボードが専用のウィンドウで開きます。")
    print("タスクバーに置くには、開いたウィンドウのアイコンを右クリック →「タスクバーにピン留めする」。")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="営業メール一括配信ツール")
    ap.add_argument("--db", default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("harvest", help="一覧ページから各社サイトURLを抽出")
    p.add_argument("listing_file", help="一覧ページのURL、またはURLを1行ずつ書いたファイル")
    p.add_argument("--out", default="urls.txt")
    p.add_argument("--delay", type=float, default=2.0)
    p.add_argument("--follow", help="一覧から各社の詳細ページを開く場合の、詳細ページURLのパターン（例: /hotels/.+）")
    p.set_defaults(func=cmd_harvest)

    p = sub.add_parser("collect", help="各社サイトから公開メールアドレスを収集")
    p.add_argument("urls_file")
    p.add_argument("--max-pages", type=int, default=6)
    p.add_argument("--delay", type=float, default=1.5, help="リクエスト間隔（秒）")
    p.add_argument("--refresh", action="store_true", help="収集済みサイトも再巡回")
    p.set_defaults(func=cmd_collect)

    p = sub.add_parser("enrich", help="宛先サイトから文面の書き分け用の特徴を読み取る")
    p.add_argument("--max-pages", type=int, default=3)
    p.add_argument("--delay", type=float, default=1.5)
    p.add_argument("--refresh", action="store_true", help="読み取り済みの宛先も読み直す")
    p.set_defaults(func=cmd_enrich)

    p = sub.add_parser("import", help="CSV(name,url,email)を取り込む")
    p.add_argument("csv_file")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("export", help="CSVに書き出す")
    p.add_argument("--out", default="companies.csv")
    p.set_defaults(func=cmd_export)

    for name, fn, h in (("preview", cmd_preview, "文面を確認"), ("send", cmd_send, "送信")):
        p = sub.add_parser(name, help=h)
        p.add_argument("--config", default=DEFAULT_CONFIG)
        p.add_argument("--template", default=os.path.join(HERE, "template.txt"))
        if name == "preview":
            p.add_argument("-n", type=int, default=2)
        else:
            p.add_argument("--live", action="store_true", help="実際に送信する")
            p.add_argument("--limit", type=int, default=0, help="今回の最大送信数")
            p.add_argument("--test-to", help="営業先ではなくこのアドレスに最大3通送る（送信済みにしない）")
            p.add_argument("--log", action="store_true", help="結果を send.log にも書く（自動送信用）")
        p.set_defaults(func=fn)

    p = sub.add_parser("unsub", help="配信停止を登録")
    p.add_argument("emails", nargs="+")
    p.set_defaults(func=cmd_unsub)

    sub.add_parser("status", help="進捗表示").set_defaults(func=cmd_status)

    p = sub.add_parser("dashboard", help="ブラウザで見える化ダッシュボードを開く")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1", help="社内の他PCから見る場合は 0.0.0.0")
    p.add_argument("--config", default=DEFAULT_CONFIG)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--app", action="store_true", help="ブラウザのタブではなく、アプリのような専用ウィンドウで開く")
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("desktop", help="デスクトップにダッシュボードのアイコンを作る（Windows）")
    p.add_argument("--name", default="営業メール ダッシュボード", help="アイコンの名前")
    p.set_defaults(func=cmd_desktop)

    p = sub.add_parser("schedule", help="毎日の自動送信を登録・確認・停止")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--time", default="09:30", help="送信開始時刻 HH:MM（既定 09:30）")
    p.add_argument("--days", default="mon,tue,wed,thu,fri", help="曜日（既定は平日）")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("user", help="ダッシュボードのログインユーザー管理")
    p.add_argument("action", choices=["add", "passwd", "remove", "list"])
    p.add_argument("name", nargs="?")
    p.add_argument("--show", action="store_true", help="パスワードを表示しながら入力する（貼り付けできない場合に）")
    p.set_defaults(func=cmd_user)

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
