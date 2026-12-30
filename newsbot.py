#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# v6: 内容更丰富(80字要点+分类标签) 每天15条
import os, re, json, html, sqlite3, hashlib, datetime as dt, urllib.request
import feedparser

TOPIC = "ai9f-3kxq-p7d2w-2026"
DIGEST_SIZE = 15
MIN_SCORE = 5.0
KEEP_DAYS = 30
MAX_PER_SOURCE = 3

BLACKLIST = ["top 10","most popular","year in review","in review","call for speakers","how to win",
 "webinar","podcast","episode","sponsored","best of","worst of","ebook","whitepaper","download now",
 "sign up","register now","early bird","discount code","jobs","hiring","career","vote now","survey"]

KEYWORDS = {
 "宇树":10,"Unitree":10,"智元":10,"AgiBot":10,"傅利叶":9,"Fourier":9,
 "银河通用":10,"Galbot":10,"逐际动力":9,"LimX":9,"星动纪元":9,"RobotEra":9,
 "自变量":9,"云深处":8,"DEEP Robotics":8,"众擎":8,"EngineAI":8,"开普勒":8,
 "优必选":9,"UBTECH":9,"达闼":8,"乐聚":8,"加速进化":8,"智平方":9,"Astribot":9,"星尘":8,
 "帕西尼":8,"穹彻":8,"戴盟":8,"跨维":8,"它石智航":8,"智澄":8,
 "Figure":9,"Optimus":9,"Tesla Bot":9,"Boston Dynamics":9,"Atlas":7,
 "Agility":8,"Digit":6,"1X":8,"Apptronik":8,"Apollo":6,"Sanctuary":7,
 "Physical Intelligence":10,"Skild":9,"GR00T":8,"Isaac":6,"Wayve":8,"Covariant":7,"Dexterity":7,
 "具身智能":8,"人形机器人":8,"机器人":4,"embodied":8,"humanoid":8,"robot":4,"robotics":4,
 "VLA":7,"locomotion":5,"manipulation":5,"sim2real":5,"灵巧手":7,"世界模型":5,"world model":5,
 "reinforcement learning":3,"LLM":2,"AGI":2,"智能体":3,
}

FEEDS = [
 ("arXiv-机器人","http://export.arxiv.org/rss/cs.RO"),
 ("arXiv-AI","http://export.arxiv.org/rss/cs.AI"),
 ("arXiv-学习","http://export.arxiv.org/rss/cs.LG"),
 ("HackerNews","https://news.ycombinator.com/rss"),
 ("机器之心","https://www.jiqizhixin.com/rss"),
 ("量子位","https://www.qbitai.com/feed"),
 ("36氪","https://36kr.com/feed"),
 ("雷峰网","https://www.leiphone.com/feed"),
 ("TheRobotReport","https://www.therobotreport.com/feed/"),
 ("IEEE-Spectrum","https://spectrum.ieee.org/feeds/robotics.xml"),
 ("TechCrunch-AI","https://techcrunch.com/category/artificial-intelligence/feed/"),
]

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, 'data', 'news.db'); os.makedirs(os.path.dirname(DB), exist_ok=True)
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))

def clean(s):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    return html.unescape(re.sub(r'\s+', ' ', s)).strip()[:500]

def llm_digest(items):
    key = os.environ.get('LLM_API_KEY', '')
    if not key:
        print('[llm] no api key, skip')
        return None
    base = os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com/v1').rstrip('/')
    model = os.environ.get('LLM_MODEL', 'deepseek-chat')
    payload = [{'标题': it['title'], '内容': it['summary'][:600]} for it in items]
    prompt = ('你是具身智能行业资深编辑。把下面%d条资讯逐条加工, 要求:\n'
              '1. t: 中文标题, 不超过25字, 保留公司/产品名\n'
              '2. s: 核心要点, 不超过80字, 一句话说清谁做了什么、关键数字(融资额/速度/参数/时间)、行业意义\n'
              '3. c: 分类, 只能从【产品】【融资】【技术】【行业】选一个\n'
              '已是中文的精简即可。严格只输出JSON数组, 每项{"t":..,"s":..,"c":..}, 顺序与输入一致:\n%s'
              % (len(items), json.dumps(payload, ensure_ascii=False)))
    body = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': prompt}],
                       'temperature': 0.3}).encode('utf-8')
    req = urllib.request.Request(base + '/chat/completions', data=body,
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    try:
        resp = json.loads(urllib.request.urlopen(req, timeout=90).read().decode('utf-8'))
        text = resp['choices'][0]['message']['content'].strip()
        text = re.sub(r'^```(json)?|```$', '', text, flags=re.M).strip()
        arr = json.loads(text)
        print('[llm] ok, %d items' % len(arr))
        return arr
    except Exception as e:
        print('[llm-fail]', repr(e))
        return None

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
            pub = dt.datetime(*pub[:6]).isoformat() if pub else NOW.isoformat()
            text = title + ' ' + summ
            tl = title.lower()
            if any(b in tl for b in BLACKLIST): continue
            score = sum(w for k,w in KEYWORDS.items() if k.lower() in text.lower())
            if score < MIN_SCORE: continue
            hits = [k for k in KEYWORDS if k.lower() in text.lower()]
            conn.execute('INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?)',
                (_id,title,link,name,summ,pub,score,','.join(hits),NOW.isoformat()))
            new.append({'title':title,'link':link,'source':name,'summary':summ,'published':pub,'score':score,'keywords':hits})
    conn.commit()
    conn.execute('DELETE FROM items WHERE fetched<?',((NOW-dt.timedelta(days=KEEP_DAYS)).isoformat(),))
    conn.commit(); conn.close()

    new.sort(key=lambda x: -x['score'])
    picked, per_src = [], {}
    for it in new:
        if per_src.get(it['source'], 0) >= MAX_PER_SOURCE: continue
        per_src[it['source']] = per_src.get(it['source'], 0) + 1
        picked.append(it)
        if len(picked) >= DIGEST_SIZE: break

    cn = llm_digest(picked)
    if cn:
        for it, c in zip(picked, cn):
            it['cn_title'] = str(c.get('t', it['title']))[:60]
            it['cn_summary'] = str(c.get('s', ''))[:200]
            cat = str(c.get('c', '')).strip('【】[] ')
            it['cn_cat'] = cat if cat in ('产品','融资','技术','行业') else '行业'

    digest = {'date': NOW.strftime('%Y-%m-%d'), 'count': len(new), 'items': picked}
    out = os.path.join(ROOT,'docs','data'); os.makedirs(out, exist_ok=True)
    json.dump(digest, open(os.path.join(out,'digest.json'),'w',encoding='utf-8'), ensure_ascii=False, indent=2)
    print(digest['date'], 'new=', len(new), 'picked=', len(picked), dict(per_src))

    if digest['items']:
        lines = ['📋 具身智能日报 %s · 精选%d条' % (digest['date'], len(picked)), '']
        for i, it in enumerate(picked):
            t = it.get('cn_title') or it['title']
            s = it.get('cn_summary') or it['summary'][:80]
            cat = it.get('cn_cat', '行业')
            lines.append('%d.【%s】%s\n%s [%s]' % (i+1, cat, t, s, it['source']))
        body = '\n'.join(lines)
        req = urllib.request.Request('https://ntfy.sh/' + TOPIC, data=body.encode('utf-8'),
                        headers={'Title': 'AI Daily %s (%d items)' % (digest['date'], len(picked)),
                     'Priority': 'high', 'Tags': 'robot,ai'})
        try:
            urllib.request.urlopen(req, timeout=15)
            print('[push] ntfy ok')
        except Exception as e:
            print('[push-fail]', repr(e))

if __name__ == '__main__':
    run()
