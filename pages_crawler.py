#!/usr/bin/env python3
"""B2B BlogIntel - competitor PAGES crawler (non-blog pages: product, solutions, alternatives, tests, templates...).
Reads only public sitemaps listed in each site's robots.txt (no page fetches). Writes data/pages.json."""
import urllib.request, urllib.error, gzip, re, os, json, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlparse
from post_dates import settle, BULK, UNDATED

TODAY = datetime.now(timezone.utc).strftime('%Y-%m-%d')
OUT = 'data/pages.json'
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
      'Accept': 'application/xml,text/xml,text/plain,*/*'}
SITES = {  # key: (base, allowed hosts)
    'testgorilla': ('https://www.testgorilla.com', ('www.testgorilla.com', 'testgorilla.com')),
    'greenhouse':  ('https://www.greenhouse.com',  ('www.greenhouse.com', 'greenhouse.com')),
    'lever':       ('https://www.lever.co',        ('www.lever.co', 'lever.co')),
    'workable':    ('https://www.workable.com',    ('www.workable.com', 'workable.com')),
    'hackerrank':  ('https://www.hackerrank.com',  ('www.hackerrank.com', 'hackerrank.com')),
    'hackerearth': ('https://www.hackerearth.com', ('www.hackerearth.com', 'hackerearth.com')),
    'imocha':      ('https://www.imocha.io',       ('www.imocha.io', 'imocha.io')),
    'mettl':       ('https://mettl.com',           ('mettl.com', 'www.mettl.com')),
    'hirepro':     ('https://www.hirepro.in',      ('www.hirepro.in', 'hirepro.in')),
    'superset':    ('https://joinsuperset.com',    ('joinsuperset.com', 'www.joinsuperset.com')),
    'talview':     ('https://www.talview.com',     ('www.talview.com', 'talview.com')),
    'zoho':        ('https://www.zoho.com',        ('www.zoho.com',), '/recruit'),  # Zoho Recruit only
}
BLOG = re.compile(r'/(blog|blogs|tag|category|author|feed|wp-content|wp-json|page/\d+)(/|$)|/blog$', re.I)
JUNK = re.compile(r'/(practice|challenges?|problems?|profile|users?|u|contests?|interview-preparation-kit|domains|submissions|leaderboard|forum|discuss)(/|$)', re.I)
LOCALE = re.compile(r'^/(fr|de|es|pt|pt-br|ja|zh|zh-cn|ru|it|nl|ko|id|tr|ar|pl|sv|cn)(/|$)', re.I)
TYPES = [
    ('Alternatives / Comparison', r'alternativ|/vs[-/]|-vs-|/compare|/comparison|competitor'),
    ('Customers / Case Studies', r'customer|case-stud|success-stor|testimonial|/stories'),
    ('Pricing / Plans', r'/pricing|/plans'),
    ('Integrations', r'integration|/marketplace|/connect'),
    ('Test / Assessment Library', r'/tests?(/|$)|test-library|/assessments?(/|$)|skills?-test|question-bank|/library|/skills?(/|$)|-test(/|$)'),
    ('Templates / Glossary', r'template|glossary|checklist|job-description|/definition|/what-is|/dictionary'),
    ('Resources / Guides / Reports', r'/resources?|/guide|ebook|whitepaper|/report|webinar|/library|/learn|/academy|/webinars|/podcast'),
    ('Hackathons / Events', r'hackathon|/events?(/|$)|/challenge|/contest|/ideathon|/innovation'),
    ('Solutions / Use Cases', r'/solutions?|/use-cases?|/industr|/for-|/hire-|/campus|/enterprise|/startups?|/university'),
    ('Product / Features', r'/products?|/platform|/features?|/ai-|-ai(/|$)|/ats|/proctor|/interview|/assess|/recruit|/hiring|/sourcing|/screening|/onboarding'),
    ('Company / Press', r'/about|/careers|/contact|/press|/news|/partners?|/legal|/privacy|/terms|/security|/trust'),
]
TYPES = [(n, re.compile(p, re.I)) for n, p in TYPES]

def classify(path):
    for n, rx in TYPES:
        if rx.search(path): return n
    return 'Other Pages'

def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        if raw[:2] == b'\x1f\x8b':
            try: raw = gzip.decompress(raw)
            except Exception: pass
        return raw.decode('utf-8', errors='replace')
    except Exception as e:
        print('   ! %s %s' % (type(e).__name__, url)); return ''

def parse_sitemap(xml):
    """-> (child_sitemaps, [(loc, lastmod)])"""
    kids, urls = [], []
    if not xml: return kids, urls
    try:
        root = ET.fromstring(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', xml))
    except Exception:
        return kids, urls
    for e in root:
        tag = e.tag.split('}')[-1]
        loc = lm = ''
        for c in e:
            t = c.tag.split('}')[-1]
            if t == 'loc': loc = (c.text or '').strip()
            elif t == 'lastmod': lm = (c.text or '').strip()
        if not loc: continue
        (kids if tag == 'sitemap' else urls).append((loc, lm) if tag != 'sitemap' else loc)
    return kids, urls

def keep(loc, hosts, prefix=''):
    u = urlparse(loc)
    if u.netloc.lower() not in hosts: return None
    p = u.path or '/'
    if prefix and not p.startswith(prefix): return None
    if p == '/' or p.lower().endswith(('.xml', '.xml.gz', '.pdf', '.jpg', '.png')): return None
    if BLOG.search(p) or JUNK.search(p) or LOCALE.match(p) or u.query: return None
    return p

def title_of(path):
    seg = [s for s in path.rstrip('/').split('/') if s][-1]
    return re.sub(r'\s+', ' ', re.sub(r'[-_]+', ' ', seg)).strip().title()

def date_of(lm):
    m = re.match(r'(\d{4}-\d{2}-\d{2})', lm or '')
    return m.group(1) if m else ''

def crawl(key, base, hosts, prev, first_run, prefix='', cap=15000, max_files=80):
    print('>> %s' % key)
    robots = fetch(base + '/robots.txt')
    queue = [l.split(':', 1)[1].strip() for l in robots.splitlines() if l.lower().startswith('sitemap:')] or [base + '/sitemap.xml']
    if prefix: queue.sort(key=lambda u: prefix.strip('/') not in u.lower())
    seen, pages, files = set(), {}, 0
    while queue and files < max_files and len(pages) < cap:
        sm = queue.pop(0)
        if sm in seen: continue
        seen.add(sm); files += 1
        kids, urls = parse_sitemap(fetch(sm))
        queue += [k for k in kids if k not in seen]
        if prefix: queue.sort(key=lambda u: prefix.strip('/') not in u.lower())
        for loc, lm in urls:
            p = keep(loc, hosts, prefix)
            if p is None: continue
            u = loc.rstrip('/')
            if u in pages: continue
            pages[u] = {'u': u, 't': title_of(p), 'd': date_of(lm), 'c': classify(p)}
        time.sleep(1)
    seen_before = not first_run and sum(1 for u in pages if u not in prev) <= BULK
    for u, p in pages.items():
        p.update(settle(prev.get(u), None, p['d'], seen_before, TODAY))
    print('   %d pages from %d sitemap files' % (len(pages), files))
    return sorted(pages.values(), key=lambda x: x['d'] or '0000', reverse=True)

def main():
    prev = {}
    if os.path.exists(OUT):
        try: prev = json.load(open(OUT, encoding='utf-8')).get('sites', {})
        except Exception: prev = {}
    out = {}
    for k, cfg in SITES.items():
        base, hosts = cfg[0], cfg[1]; prefix = cfg[2] if len(cfg) > 2 else ''
        old = prev.get(k, [])
        pu = {p['u']: p for p in old}
        res = crawl(k, base, hosts, pu, first_run=not old, prefix=prefix)
        out[k] = res if res else old  # never wipe good data on a failed fetch
    os.makedirs('data', exist_ok=True)
    json.dump({'generated': datetime.now(timezone.utc).isoformat(), 'sites': out}, open(OUT, 'w', encoding='utf-8'), separators=(',', ':'))
    print('saved', {k: len(v) for k, v in out.items()})

if __name__ == '__main__':
    main()
