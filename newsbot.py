#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 修复版: 通知标题改为英文(HTTP头不允许中文), 中文内容放正文
import os, re, json, html, sqlite3, hashlib, datetime as dt, urllib.request
import feedparser

TOPIC = "ai9f-3kxq-p7d2w-2026"
DIGEST_SIZE = 12
MIN_SCORE = 3.0
KEEP_DAYS = 30

KEYWORDS = {
 "具身智能":6,"人形机器人":6,"机器人":4,"智能体":3,"宇树":5,"Unitree":5,"智元":5,"AgiBot":5,
 "傅利叶":4,"银河通用":5,"Galbot":5,"Figure":4,"Tesla Bot":4,"Optimus":4,"Boston Dynamics":4,
 "embodied":6,"humanoid":6,"robot":4,"robotics":4,"locomotion":4,"manipulation":4,"VLA":5,
 "vision-language-action":5,"RT-2":4,"Physical Intelligence":6,"Skild AI":5,"GR00T":4,
 "world model":3,"reinforcement learning":3,"LLM":2,"AGI":2,
}

FEEDS = [
 ("arXiv-机器人","http://export.arxiv.org/rss/cs.RO"),
 ("arXiv-AI","http://export.arxiv.org/rss/cs.AI"),
 ("arXiv-学习","http://export.arxiv.org/rss/cs.LG"),
 ("HackerNews","https://news.ycombinator.com/rss"),
 ("机器之心","https://www.jiqizhixin.com/rss"),
 ("量子位","https://www.qbitai.com/feed"),
 ("TheRobotReport","https://www.therobotreport.com/feed/"),
 ("IEEE-Spectrum","https://spectrum.ieee.org/feeds/robotics.xml"),
 ("TechCrunch-AI","https://techcrunch.com/category/artificial-intelligence/feed/"),
]

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, 'data', 'news.db'); os.makedirs(os.path.dirname(DB), exist_ok=True)

def clean(s):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    return html.unescape(re.sub(r'\s+', ' ', s)).strip()[:500]

def run():
    conn = sqlite3.connect(DB)
    conn.execute("CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,title TEXT,link TEXT,source TEXT,summary TEXT,published TEXT,score REAL,keywords TEXT,fetched TEXT)")
    new = []
    for name, url in FEEDS:
        try: entries = feedparser.parse(url, request_headers={'User-Agent':'ai-news-bot/1.0'}).entries[:30]
        except Exception as e: print('[warn]', name, e); continue
        for e in entries:
            link = e.get('link','')
            if not link: continue
            _id = hashlib.md5(link.encode()).hexdigest()
            if conn.execute('SELECT 1 FROM items WHERE id=?',(_id,)).fetchone(): continue
            title, summ = clean(e.get('title','')), clean(e.get('summary','') or e.get('description',''))
            pub = e.get('published_parsed') or e.get('updated_parsed')
            pub = dt.datetime(*pub[:6]).isoformat() if pub else dt.datetime.now().isoformat()
            score = sum(w for k,w in KEYWORDS.items() if k.lower() in (title+' '+summ+' '+name).lower())
            if score < MIN_SCORE: continue
            hits = [k for k in KEYWORDS if k.lower() in (title+' '+summ).lower()]
            conn.execute('INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?)',
                (_id,title,link,name,summ,pub,score,','.join(hits),dt.datetime.now().isoformat()))
            new.append({'title':title,'link':link,'source':name,'summary':summ,'published':pub,'score':score,'keywords':hits})
    conn.commit()
    conn.execute('DELETE FROM items WHERE fetched<?',((dt.datetime.now()-dt.timedelta(days=KEEP_DAYS)).isoformat(),))
    conn.commit(); conn.close()
    new.sort(key=lambda x:-x['score'])
    digest = {'date':dt.datetime.now().strftime('%Y-%m-%d'),'count':len(new),'items':new[:DIGEST_SIZE]}
    out = os.path.join(ROOT,'web','data'); os.makedirs(out, exist_ok=True)
    json.dump(digest, open(os.path.join(out,'digest.json'),'w',encoding='utf-8'), ensure_ascii=False, indent=2)
    print(digest['date'],'new=',len(new))
    if digest['items']:
        lines = ['具身智能日报 %s 收录%d条' % (digest['date'], digest['count']), '']
        lines += ['%d. %s [%s]' % (i+1, it['title'], it['source']) for i, it in enumerate(digest['items'][:10])]
        body = '\n'.join(lines)
        req = urllib.request.Request('https://ntfy.sh/' + TOPIC, data=body.encode('utf-8'),
            headers={'Title': 'AI Daily %s' % digest['date'], 'Priority': 'high', 'Tags': 'robot,ai'})
        try:
            urllib.request.urlopen(req, timeout=15)
            print('[push] ntfy ok')
        except Exception as e:
            print('[push-fail]', repr(e))

if __name__ == '__main__':
    run()
