#!/usr/bin/env python3
"""
build_site.py — static site generator for whntpdcst.com.

Builds: landing (EN + RU), podcast page (episodes from feed.xml),
blog (markdown posts with frontmatter from DATA_DIR/blog/).

Run inside podcast-admin or hermes container:
    python /opt/data/skills/podcast/site/build_site.py

Output: DATA_DIR/site/ (served by nginx at /).
Blog posts are managed from the admin panel; format:
    ---
    title: Заголовок
    date: 2026-07-05
    lang: ru          # ru | en
    pair: my-post-en  # slug перевода (опционально) — язык-toggle ведёт на него
    ---
    markdown body
"""

import html as H
import json
from xml.etree import ElementTree as ET
import os
import re
import sys
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import markdown
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rss_manager as rm

DATA_DIR = Path(os.environ.get("PODCAST_DATA_DIR", "/opt/data/podcast"))
BLOG_DIR = DATA_DIR / "blog"
OUT = Path(os.environ.get("SITE_OUT", str(DATA_DIR / "site")))
BASE_URL = "https://whntpdcst.com"

LINKS = {
    "linkedin": "https://www.linkedin.com/in/sergei-sokolov-pm/",
    "epam": "https://www.epam.com/",
    "github": "https://github.com/sokolmask",
    "email": "podcast@whntpdcst.com",
    "rss": f"{BASE_URL}/feed.xml",
    "apple": "https://podcasts.apple.com/podcast/id6787594775",
}

CSS = """
:root {
  --bg: #fcfcfa; --fg: #22242e; --muted: #7a7d8a; --line: #e7e7e1;
  --accent: #0b7a5e; --accent2: #2d5fa8; --card: #ffffff;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  line-height: 1.65; font-size: 1.02rem;
}
.wrap { max-width: 46rem; margin: 0 auto; padding: 1.2rem 1.2rem 4rem; }
.mono, nav, .prompt, code, pre, h1, h2, h3 {
  font-family: ui-monospace, SFMono-Regular, Menlo, "Cascadia Mono", monospace;
}
nav { display: flex; gap: 1.1rem; padding: 1rem 0 2.2rem; font-size: .92rem; flex-wrap: wrap; }
nav a { color: var(--muted); text-decoration: none; }
nav a:hover, nav a.active { color: var(--accent); }
nav .lang { margin-left: auto; }
h1 { font-size: 1.45rem; margin: 0 0 .4rem; font-weight: 600; }
h2 { font-size: 1.05rem; margin-top: 2.4rem; font-weight: 600; }
h3 { font-size: 1rem; }
a { color: var(--accent2); }
.prompt { color: var(--muted); font-size: .92rem; margin: 2.2rem 0 .6rem; }
.prompt::before { content: "$ "; color: var(--accent); font-weight: 700; }
.tagline { color: var(--muted); margin: 0 0 1rem; }
.card {
  background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  padding: 1rem 1.2rem; margin: .8rem 0;
}
.card h3 { margin: 0 0 .3rem; }
.card p { margin: .2rem 0; }
.meta { color: var(--muted); font-size: .88rem; }
ul.plain { list-style: none; padding: 0; }
ul.plain li { margin: .5rem 0; }
audio { width: 100%; margin-top: .6rem; }
pre {
  background: #f4f4ef; border: 1px solid var(--line); border-radius: 8px;
  padding: .8rem 1rem; overflow-x: auto; font-size: .88rem;
}
code { background: #f4f4ef; padding: .1rem .35rem; border-radius: 4px; font-size: .9em; }
pre code { background: none; padding: 0; }
blockquote { border-left: 3px solid var(--accent); margin: 1rem 0; padding: .1rem 1rem; color: #4a4d59; }
img { max-width: 100%; border-radius: 8px; }
hr { border: none; border-top: 1px solid var(--line); margin: 2rem 0; }
footer { margin-top: 4rem; padding-top: 1rem; border-top: 1px solid var(--line);
  color: var(--muted); font-size: .85rem; }
.btn {
  display: inline-block; border: 1px solid var(--line); border-radius: 8px;
  padding: .35rem .8rem; margin: .2rem .3rem .2rem 0; text-decoration: none;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .88rem;
  color: var(--fg); background: var(--card);
}
.btn:hover { border-color: var(--accent); color: var(--accent); }
"""

PAGE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{description}">
<title>{title}</title>
{metadata}
<link rel="stylesheet" href="/style.css">
<link rel="alternate" type="application/rss+xml" title="Что нового в AI" href="/feed.xml">
</head>
<body>
<div class="wrap">
<nav>
{nav}
</nav>
{body}
<footer>© {year} Sergei Sokolov · <span class="mono">built by a script, like everything here</span></footer>
</div>
</body>
</html>
"""


def nav_html(lang: str, active: str, alt_href: str) -> str:
    """Site nav. alt_href — the same page in the other language (toggle target)."""
    if lang == "ru":
        items = [("/ru/", "~/", "home"), ("/ru/podcast/", "~/подкаст", "podcast"),
                 ("/ru/blog/", "~/блог", "blog")]
        toggle = f'<a class="lang" href="{alt_href}">[EN]</a>'
    else:
        items = [("/", "~/", "home"), ("/podcast/", "~/podcast", "podcast"),
                 ("/blog/", "~/blog", "blog")]
        toggle = f'<a class="lang" href="{alt_href}">[RU]</a>'
    links = []
    for href, label, key in items:
        cls = ' class="active"' if key == active else ""
        links.append(f'<a href="{href}"{cls}>{label}</a>')
    return "\n".join(links) + "\n" + toggle


def render(out_path: Path, *, lang: str, active: str, title: str,
           description: str, body: str, alt_href: str, article: dict | None = None, translated: bool = True) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    path = "/" + out_path.relative_to(OUT).as_posix()
    if path.endswith("index.html"):
        path = path[:-10]
    url = BASE_URL + path
    person = {"@type": "Person", "@id": BASE_URL + "/#person",
              "name": "Sergei Sokolov", "alternateName": ["Sergey Sokolov", "Сергей Соколов"],
              "url": BASE_URL + "/", "sameAs": [LINKS["linkedin"], LINKS["github"]],
              "jobTitle": "AI Architect", "worksFor": {"@type": "Organization", "name": "EPAM Systems", "url": LINKS["epam"]}}
    structured = {"@context": "https://schema.org", "@type": "WebPage", "url": url, "name": title, "inLanguage": lang}
    if article:
        structured.update({"@type": "BlogPosting", "headline": title, "author": person,
                           "mainEntityOfPage": url, "datePublished": article["date"],
                           "dateModified": article["updated"] or article["date"]})
    metadata = f'<link rel="canonical" href="{H.escape(url, quote=True)}">'
    if translated:
        other = "en" if lang == "ru" else "ru"
        metadata += f'<link rel="alternate" hreflang="{lang}" href="{H.escape(url, quote=True)}">'
        metadata += f'<link rel="alternate" hreflang="{other}" href="{H.escape(BASE_URL + alt_href, quote=True)}">'
    metadata += f'<meta property="og:title" content="{H.escape(title, quote=True)}">'
    metadata += f'<meta property="og:description" content="{H.escape(description, quote=True)}">'
    metadata += f'<meta property="og:url" content="{H.escape(url, quote=True)}">'
    metadata += '<script type="application/ld+json">' + json.dumps(structured, ensure_ascii=False).replace("<", "\\u003c") + '</script>'
    out_path.write_text(PAGE.format(
        lang=lang, title=H.escape(title), description=H.escape(description),
        nav=nav_html(lang, active, alt_href), body=body, metadata=metadata, year=datetime.now().year,
    ), encoding="utf-8")
    print(f"[site] {out_path.relative_to(OUT)}")


# ── Landing ───────────────────────────────────────────────────────────────────

LANDING_EN = f"""
<p class="prompt">whoami</p>
<h1>Sergei Sokolov</h1>
<p class="tagline">AI service design, LLM integration and result validation.</p>

<p class="prompt">cat about.txt</p>
<p>I believe the fastest way to understand AI is to hand it real jobs.
Everything on this domain is an experiment in exactly that: an AI-generated
podcast, automated news digests, agents running on a small home server.
For the last nine years I have been at EPAM Systems; the full track record is on <a href="{LINKS['linkedin']}">LinkedIn</a>.</p>

<p class="prompt">ls projects/</p>
<ul class="plain">
<li class="card"><h3><a href="/podcast/">whntpdcst — «Что нового в AI»</a></h3>
<p>Weekly Russian-language podcast about AI, fully generated by AI:
sources → digest → two-host script → multi-voice TTS. A new episode is generated and published every Saturday on its own, without me; the checks live inside the pipeline. <a href="/blog/how-this-podcast-works-en.html">How the pipeline works</a>.</p>
<p class="meta">python · LLM pipeline · Gemini TTS · RSS</p></li>
<li class="card"><h3>morning digest</h3>
<p>Personal automated news brief compiled from Telegram channels every morning
— read as a user, summarized by an LLM, delivered before coffee.</p>
<p class="meta">telethon · LLM · cron</p></li>
<li class="card"><h3><a href="/blog/secretary-en.html">secretary</a></h3>
<p>A personal Telegram assistant that remembers. Type or dictate a thought, a
task or a decision on the go — then ask about it later in your own words,
instead of digging through chats and notes. My other agents share the same
memory, so nothing starts from a blank slate.</p>
<p class="meta">Telegram · LLM · MCP</p></li>
</ul>

<p class="prompt">cat contact</p>
<p><a href="{LINKS['github']}">github.com/sokolmask</a> ·
<a href="{LINKS['linkedin']}">LinkedIn</a> ·
<a href="mailto:{LINKS['email']}">{LINKS['email']}</a></p>
"""

LANDING_RU = f"""
<p class="prompt">whoami</p>
<h1>Сергей Соколов</h1>
<p class="tagline">Проектирование AI-сервисов, интеграция LLM и валидация результатов.</p>

<p class="prompt">cat about.txt</p>
<p>Быстрее всего понять AI можно, поручив ему настоящую работу. Всё на этом
домене — эксперимент ровно об этом: подкаст, который генерирует AI,
автоматические новостные дайджесты, агенты на маленьком домашнем сервере.
Последние девять лет я работаю в EPAM Systems — подробный послужной список в <a href="{LINKS['linkedin']}">LinkedIn</a>.</p>

<p class="prompt">ls projects/</p>
<ul class="plain">
<li class="card"><h3><a href="/ru/podcast/">whntpdcst — «Что нового в AI»</a></h3>
<p>Еженедельный подкаст об AI, полностью сгенерированный AI: источники →
дайджест → сценарий двух ведущих → многоголосый TTS. Каждую субботу выпуск собирается и публикуется сам, без меня; проверки встроены в пайплайн. <a href="/blog/how-this-podcast-works.html">Как устроен пайплайн</a>.</p>
<p class="meta">python · LLM pipeline · Gemini TTS · RSS</p></li>
<li class="card"><h3>утренний дайджест</h3>
<p>Личная автоматическая новостная сводка из Telegram-каналов каждое утро —
читается от имени пользователя, суммаризируется LLM, приходит до кофе.</p>
<p class="meta">telethon · LLM · cron</p></li>
<li class="card"><h3><a href="/blog/secretary.html">секретарь</a></h3>
<p>Личный ассистент в Telegram, который помнит. Можно на ходу написать или
надиктовать мысль, задачу или договорённость — а позже спросить своими
словами, не перекапывая чаты и заметки. Той же памятью пользуются и
остальные мои агенты, так что разговор больше не начинается с чистого листа.</p>
<p class="meta">Telegram · LLM · MCP</p></li>
</ul>

<p class="prompt">cat contact</p>
<p><a href="{LINKS['github']}">github.com/sokolmask</a> ·
<a href="{LINKS['linkedin']}">LinkedIn</a> ·
<a href="mailto:{LINKS['email']}">{LINKS['email']}</a></p>
"""


# ── Podcast page ──────────────────────────────────────────────────────────────

def episodes_from_feed() -> list[dict]:
    _, channel = rm._parse_feed()
    it_ns = "{" + rm.ITUNES_NS + "}"
    eps = []
    for item in channel.findall("item"):
        enc = item.find("enclosure")
        url = enc.get("url") if enc is not None else ""
        desc = item.findtext("description") or ""
        m = re.search(r"https://\S+/digests/(\S+\.html)", desc)
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "").strftime("%Y-%m-%d")
        except Exception:
            date = ""
        dur = int(float(item.findtext(it_ns + "duration") or 0))
        eps.append({
            "title": item.findtext("title") or "",
            "number": item.findtext(it_ns + "episode") or "",
            "url": url,
            "date": date,
            "duration": str(dur // 60) if dur else "",
            "digest": f"/digests/{m.group(1)}" if m else "",
        })
    return eps


PODCAST_STR = {
    "ru": {
        "tagline": "Еженедельный AI-дайджест голосом и текстом — без бесконечных лент и видео.",
        "about": ("Каждый выпуск полностью генерируется AI: сбор источников (YouTube, "
                  "Hacker News, статьи, Telegram-каналы), текстовый дайджест, сценарий "
                  "диалога двух ведущих и озвучка. Подкаст на русском языке."),
        "add_by_url": "В любом подкаст-приложении: «добавить по URL» →",
        "digest": "текстовый дайджест",
        "min": "мин",
        "empty": "Пока нет выпусков.",
        "title": "Подкаст «Что нового в AI»",
    },
    "en": {
        "tagline": "A weekly AI digest as audio and text — no endless feeds, no videos.",
        "about": ("Every episode is fully AI-generated: source collection (YouTube, "
                  "Hacker News, papers, Telegram channels), a written digest, a two-host "
                  "dialogue script and speech synthesis. The show is in Russian."),
        "add_by_url": "In any podcast app: “add by URL” →",
        "digest": "text digest",
        "min": "min",
        "empty": "No episodes yet.",
        "title": "Podcast “What’s new in AI”",
    },
}


def podcast_body(lang: str) -> str:
    s = PODCAST_STR[lang]
    apple = (f'<a class="btn" href="{LINKS["apple"]}">Apple Podcasts</a>' if LINKS["apple"] else "")
    cards = []
    for e in episodes_from_feed():
        digest = f' · <a href="{e["digest"]}">{s["digest"]}</a>' if e["digest"] else ""
        dur = f" · {e['duration']} {s['min']}" if e["duration"] else ""
        cards.append(f"""<li class="card">
<h3>{H.escape(e['title'])}</h3>
<p class="meta">{e['date']}{dur}{digest}</p>
<audio controls preload="none" src="{H.escape(e['url'])}"></audio>
</li>""")
    eps_html = "\n".join(cards) if cards else f"<p class='meta'>{s['empty']}</p>"
    return f"""
<p class="prompt">cat podcast/README.md</p>
<h1>«Что нового в AI»</h1>
<p class="tagline">{s['tagline']}</p>
<p>{s['about']}</p>
<p>{apple}
<a class="btn" href="{LINKS['rss']}">RSS</a>
<a class="btn" href="https://antennapod.org/">Android: AntennaPod</a></p>
<p class="meta">{s['add_by_url']} <code>{LINKS['rss']}</code></p>

<p class="prompt">ls episodes/ --sort=date</p>
<ul class="plain">
{eps_html}
</ul>
"""


# ── Blog ──────────────────────────────────────────────────────────────────────

def load_posts() -> list[dict]:
    posts = []
    if not BLOG_DIR.exists():
        return posts
    for p in sorted(BLOG_DIR.glob("*.md")):
        raw = p.read_text(encoding="utf-8")
        meta, body = {}, raw
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.S)
        if m:
            try:
                meta = yaml.safe_load(m.group(1)) or {}
            except Exception as e:
                print(f"[blog] {p.name}: frontmatter не распарсился ({e}) — пропускаю")
                continue
            body = m.group(2)
        posts.append({
            "slug": p.stem,
            "title": str(meta.get("title", p.stem)),
            "date": str(meta.get("date", "")),
            "updated": str(meta.get("updated", "")),
            "description": str(meta.get("description", "")),
            "lang": str(meta.get("lang", "ru")),
            "draft": bool(meta.get("draft", False)),
            "pair": str(meta.get("pair", "")),   # slug of the translation, if any
            "body_md": body,
        })
    posts.sort(key=lambda x: x["date"], reverse=True)
    return [p for p in posts if not p["draft"]]


def blog_pages() -> None:
    """Posts are single pages in their own language; translations are linked
    via `pair: <slug>` frontmatter — the language toggle then goes to the pair."""
    posts = load_posts()
    by_slug = {p["slug"]: p for p in posts}

    # Drop orphan pages of deleted/renamed posts
    blog_out = OUT / "blog"
    if blog_out.exists():
        for f in blog_out.glob("*.html"):
            if f.stem not in by_slug and f.name != "index.html":
                f.unlink()
                print(f"[site] удалён осиротевший blog/{f.name}")

    def listing_for(lang: str) -> str:
        # Own-language posts + other-language posts without a translation
        items = []
        for post in posts:
            if post["lang"] != lang and post["pair"] in by_slug:
                continue
            tag = f' <span class="meta">[{post["lang"]}]</span>' if post["lang"] != lang else ""
            items.append(
                f'<li><span class="meta mono">{post["date"]}</span> — '
                f'<a href="/blog/{post["slug"]}.html">{H.escape(post["title"])}</a>{tag}</li>'
            )
        return chr(10).join(items)

    for post in posts:
        body_html = markdown.markdown(post["body_md"], extensions=["extra", "fenced_code"])
        back = "/ru/blog/" if post["lang"] == "ru" else "/blog/"
        pair = by_slug.get(post["pair"])
        alt_href = (f"/blog/{pair['slug']}.html" if pair
                    else ("/blog/" if post["lang"] == "ru" else "/ru/blog/"))
        body = f"""
<p class="prompt">cat blog/{H.escape(post['slug'])}.md</p>
<h1>{H.escape(post['title'])}</h1>
<p class="meta">{post['date']} · {post['lang']} · <a href="{("/ru/" if post["lang"] == "ru" else "/")}">{("Сергей Соколов" if post["lang"] == "ru" else "Sergei Sokolov")}</a>{(" · " + ("Обновлено " if post["lang"] == "ru" else "Updated ") + post["updated"]) if post["updated"] else ""}</p>
{body_html}
<p><a href="{back}">← blog</a></p>
"""
        render(OUT / "blog" / f"{post['slug']}.html",
               lang=post["lang"], active="blog", title=post["title"],
               description=post["description"] or post["title"], body=body, alt_href=alt_href, article=post, translated=pair is not None)
    ru_listing = listing_for("ru")
    en_listing = listing_for("en")
    index_ru = f"""
<p class="prompt">ls blog/ --sort=date</p>
<h1>Блог</h1>
<p class="tagline">Нерегулярные заметки: AI, автоматизация, инженерное.</p>
<ul class="plain">
{ru_listing or "<p class='meta'>Пока пусто. Скоро будет.</p>"}
</ul>
"""
    index_en = f"""
<p class="prompt">ls blog/ --sort=date</p>
<h1>Blog</h1>
<p class="tagline">Irregular notes on AI, automation and engineering.</p>
<ul class="plain">
{en_listing or "<p class='meta'>Nothing here yet. Soon.</p>"}
</ul>
"""
    render(OUT / "blog" / "index.html", lang="en", active="blog",
           title="Blog — Sergei Sokolov", description="Notes on AI and automation",
           body=index_en, alt_href="/ru/blog/")
    render(OUT / "ru" / "blog" / "index.html", lang="ru", active="blog",
           title="Блог — Сергей Соколов", description="Заметки про AI и автоматизацию",
           body=index_ru, alt_href="/blog/")




def discovery_files():
    ns = "http://www.sitemaps.org/schemas/sitemap/0.9"
    ET.register_namespace("", ns)
    tree = ET.Element("{" + ns + "}urlset")
    urls = set()
    for page in OUT.rglob("*.html"):
        path = "/" + page.relative_to(OUT).as_posix()
        urls.add(BASE_URL + (path[:-10] if path.endswith("index.html") else path))
    # Only published digests linked from the podcast feed; exclude draft artifacts.
    for episode in episodes_from_feed():
        if episode["digest"]:
            urls.add(BASE_URL + episode["digest"])
    for url in sorted(urls):
        item = ET.SubElement(tree, "{" + ns + "}url")
        ET.SubElement(item, "{" + ns + "}loc").text = url
    ET.ElementTree(tree).write(OUT / "sitemap.xml", encoding="utf-8", xml_declaration=True, default_namespace=ns)
    (OUT / "robots.txt").write_text("User-agent: *\nAllow: /\nSitemap: " + BASE_URL + "/sitemap.xml\n", encoding="utf-8")


# ── Main ──────────────────────────────────────────────────────────────────────

def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "style.css").write_text(CSS, encoding="utf-8")
    render(OUT / "index.html", lang="en", active="home",
           title="Sergei Sokolov | AI Architect | LLM projects",
           description="Sergei (Sergey) Sokolov: AI service design and result validation, nine years at EPAM, open-source LLM pipelines and an AI-generated podcast.",
           body=LANDING_EN, alt_href="/ru/")
    render(OUT / "ru" / "index.html", lang="ru", active="home",
           title="Сергей Соколов | AI Architect | LLM-проекты",
           description="Сергей Соколов: проектирование AI-сервисов и валидация результатов, девять лет в EPAM, открытый LLM-пайплайн и AI-подкаст.",
           body=LANDING_RU, alt_href="/")
    render(OUT / "podcast" / "index.html", lang="en", active="podcast",
           title=PODCAST_STR["en"]["title"],
           description="A weekly AI digest as audio and text",
           body=podcast_body("en"), alt_href="/ru/podcast/")
    render(OUT / "ru" / "podcast" / "index.html", lang="ru", active="podcast",
           title=PODCAST_STR["ru"]["title"],
           description="Еженедельный AI-дайджест голосом и текстом",
           body=podcast_body("ru"), alt_href="/podcast/")
    blog_pages()
    discovery_files()
    print(f"[site] Готово → {OUT}")


if __name__ == "__main__":
    build()
