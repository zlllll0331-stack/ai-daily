#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# v7: 摘要更详细(150字含关键数字) + 新增国内源(爱范儿/智东西等) + 分批推送
import os, re, json, html, time, sqlite3, hashlib, datetime as dt, urllib.request
import feedparser

TOPIC = "ai9f-3kxq-p7d2w-2026"          # ntfy 频道, 手机 ntfy App 订阅这个名字
DIGEST_SIZE = 15                         # 每天精选条数
MIN_SCORE = 5.0                          # 入选最低分
MAX_PER_SOURCE = 3                       # 每个来源最多入选条数
KEEP_DAYS = 30                           # 数据库保留天数
CHUNK = 4                                # 每条推送消息装几条(防超长)
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))   # 北京时间

# 标题命中这些词的直接丢弃(榜单/广告/活动/招聘)
BLACKLIST = ["top 10","top 5","top 8","top 20","year in review","call for speakers",
 "webinar","podcast","sponsored","whitepaper","white paper","e-book","ebook",
 "how to watch","livestream","discount","coupon","black friday","cyber monday",
 "sign up","register now","early bird","free download","free trial","infographic",
 "giveaway","sweepstakes","promo code","job fair","we are hiring","careers"]

KEYWORDS = {
 # 国内具身智能公司 (重点)
 "宇树":10,"Unitree":10,"智元":10,"AgiBot":10,"傅利叶":9,"银河通用":9,"Galbot":9,
 "逐际动力":9,"星动纪元":9,"自变量":9,"云深处":9,"众擎":9,"开普勒":9,"帕西尼":9,
 "优必选":9,"UBTECH":9,"达闼":8,"乐聚":8,"加速进化":8,"智平方":8,"Astribot":8,
 "星尘":8,"穹彻":8,"戴盟":8,"跨维":8,"它石智航":8,"智澄":8,"智澄AI":8,"松应科技":8,
 # 国外头部公司
 "Figure":9,"Optimus":9,"Tesla Bot":9,"Boston Dynamics":9,"Atlas":8,"Agility":8,
 "Digit":7,"1X":7,"Apptronik":8,"Sanctuary":8,"Physical Intelligence":9,"Skild":8,
 "GR00T":7,"Isaac":7,"Wayve":7,"Covariant":7,"Dexterity":7,"Nvidia":6,"英伟达":6,
 # 行业关键词
 "具身智能":8,"embodied":8,"人形机器人":8,"humanoid":8,"VLA":7,"vision-language-action":7,
 "灵巧手":7,"双足":6,"bipedal":6,"四足":6,"quadruped":6,"机器人":5,"robot":5,
 "robotics":5,"locomotion":5,"manipulation":5,"智能体":5,"Agent":4,"大模型":4,
 "多模态":4,"端到端":4,"世界模型":5,"world model":5,"自动驾驶":4,"强化学习":4,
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
 ("爱范儿","https://www.ifanr.com/feed"),
 ("智东西","https://zhidx.com/feed"),
 ("TheRobotReport","https://www.therobotreport.com/feed/"),
 ("IEEE-Spectrum","https://spectrum.ieee.org/feeds/robotics.xml"),
 ("TechCrunch-AI","https://techcrunch.com/category/artificial-intelligence/feed/"),
]

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, 'data', 'news.db'); os.makedirs(os.path.dirname(DB), exist_ok=True)

def clean(s):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    return html.unescape(re.sub(r'\s+', ' ', s)).strip()[:500]

def llm_digest(items):
    """调用 DeepSeek 把每条提炼成中文标题+详细要点+分类。失败返回None。"""
    key = os.environ.get('LLM_API_KEY')
    if not key: return None
    base = os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com/v1')
    model = os.environ.get('LLM_MODEL', 'deepseek-chat')
    brief = [{'i': i, 'title': it['title'], 'summary': it['summary'][:300],
              'source': it['source'], 'keywords': it['keywords'][:5]} for i, it in enumerate(items)]
    prompt = (
        "你是资深科技新闻编辑。把下面JSON数组的每条新闻提炼成中文，输出JSON数组，每条格式："
        '{"i":原编号,"t":"标题(中文,不超过30字)","s":"要点(中文,120-180字,必须包含:发生了什么、'
        '涉及的公司/产品、关键数字(金额/性能参数/时间等),信息密度高、不灌水)","c":"产品|融资|技术|行业四选一"}'
        "。只输出JSON数组本身,不要输出任何其他文字。新闻数组:\n" + json.dumps(brief, ensure_ascii=False)
    )
    req = urllib.request.Request(base + '/chat/completions',
        data=json.dumps({'model': model, 'messages': [{'role': 'user', 'content': prompt}],
                         'temperature': 0.3, 'max_tokens': 4000}).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=120).read().decode('utf-8'))
        content = r['choices'][0]['message']['content'].strip()
        content = re.sub(r'^```(json)?|```$', '', content, flags=re.M).strip()
        arr = json.loads(content[content.index('['): content.rindex(']') + 1])
        out = {}
        for a in arr:
            try:
                i = int(a.get('i'))
                t, s, c = str(a.get('t', '')).strip(), str(a.get('s', '')).strip(), str(a.get('c', '行业')).strip()
                if t and s:
                    if c not in ('产品', '融资', '技术', '行业'): c = '行业'
                    out[i] = {'cn_title': t[:40], 'cn_summary': s[:220], 'cn_cat': c}
            except Exception: continue
        print('[llm] ok,', len(out), 'items')
        return out
    except Exception as e:
        print('[llm-fail]', repr(e)[:200])
        return None

def push(title, body):
    """发一条 ntfy 推送。注意: title 必须纯ASCII(中文会报错), body可以是中文。"""
    req = urllib.request.Request('https://ntfy.sh/' + TOPIC, data=body.encode('utf-8'),
        headers={'Title': title, 'Priority': 'high', 'Tags': 'robot,ai'})
    urllib.request.urlopen(req, timeout=15)

def run():
    conn = sqlite3.connect(DB)
    conn.execute("CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,title TEXT,link TEXT,source TEXT,summary TEXT,published TEXT,score REAL,keywords TEXT,fetched TEXT)")
    new = []
    for name, url in FEEDS:
        try: entries = feedparser.parse(url, request_headers={'User-Agent': 'ai-news-bot/1.0'}).entries[:30]
        except Exception as e: print('[warn]', name, e); continue
        for e in entries:
            link = e.get('link', '')
            if not link: continue
            _id = hashlib.md5(link.encode()).hexdigest()
            if conn.execute('SELECT 1 FROM items WHERE id=?', (_id,)).fetchone(): continue
            title, summ = clean(e.get('title', '')), clean(e.get('summary', '') or e.get('description', ''))
            if any(b in title.lower() for b in BLACKLIST): continue
            pub = e.get('published_parsed') or e.get('updated_parsed')
            pub = dt.datetime(*pub[:6]).isoformat() if pub else NOW.isoformat()
            text = (title + ' ' + summ).lower()
            score = sum(w for k, w in KEYWORDS.items() if k.lower() in text)
            if score < MIN_SCORE: continue
            hits = [k for k in KEYWORDS if k.lower() in text]
            conn.execute('INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?)',
                (_id, title, link, name, summ, pub, score, ','.join(hits), NOW.isoformat()))
            new.append({'title': title, 'link': link, 'source': name, 'summary': summ,
                        'published': pub, 'score': score, 'keywords': hits})
    conn.commit()
    conn.execute('DELETE FROM items WHERE fetched<?', ((NOW - dt.timedelta(days=KEEP_DAYS)).isoformat(),))
    conn.commit(); conn.close()
    print(NOW.strftime('%Y-%m-%d'), 'new=', len(new))

    # 按分数排序, 贪心选取, 限制每个来源最多 MAX_PER_SOURCE 条
    picked, used = [], {}
    for it in sorted(new, key=lambda x: -x['score']):
        if len(picked) >= DIGEST_SIZE: break
        if used.get(it['source'], 0) >= MAX_PER_SOURCE: continue
        used[it['source']] = used.get(it['source'], 0) + 1
        picked.append(it)

    # AI 中文提炼
    cn = llm_digest(picked) if picked else None
    if cn:
        for i, it in enumerate(picked): it.update(cn.get(i, {}))

    digest = {'date': NOW.strftime('%Y-%m-%d'), 'count': len(picked),
              'items': [{k: it.get(k) for k in ('title','cn_title','summary','cn_summary','cn_cat','link','source','published','score','keywords')} for it in picked]}
    out = os.path.join(ROOT, 'docs', 'data'); os.makedirs(out, exist_ok=True)
    json.dump(digest, open(os.path.join(out, 'digest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    if not picked:
        print('no new items today'); return

    # 分批推送: 一条通知装不下150字x15条, 按 CHUNK 条拆成多条发
    chunks = [picked[i:i + CHUNK] for i in range(0, len(picked), CHUNK)]
    push('AI Daily %s (%d items, %d msgs)' % (digest['date'], len(picked), len(chunks) + 1),
         '📋 具身智能日报 %s\n精选 %d 条国内外资讯, 共 %d 条推送, 要点均含关键数字 👇'
         % (digest['date'], len(picked), len(chunks)))
    for ci, ch in enumerate(chunks):
        lines = []
        for k, it in enumerate(ch):
            t = it.get('cn_title') or it['title']
            s = it.get('cn_summary') or it['summary'][:150]
            cat = it.get('cn_cat', '行业')
            lines.append('%d.【%s】%s\n%s\n🔗 %s' % (ci * CHUNK + k + 1, cat, t, s, it['link']))
        try:
            push('AI Daily %s (%d/%d)' % (digest['date'], ci + 1, len(chunks)), '\n\n'.join(lines))
            print('[push] chunk %d/%d ok' % (ci + 1, len(chunks)))
        except Exception as e:
            print('[push-fail]', repr(e)[:200])
        time.sleep(1)

if __name__ == '__main__':
    run()

