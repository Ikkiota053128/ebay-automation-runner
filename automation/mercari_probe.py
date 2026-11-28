"""メルカリの検索ページの形を調べる（読むだけ・1回だけ）"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, save_json
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    pg = p.chromium.launch().new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    pg.goto("https://jp.mercari.com/search?keyword=Pentax%20Super%20Takumar%2055mm&status=on_sale", wait_until="domcontentloaded", timeout=45000)
    pg.wait_for_timeout(10000)
    a = pg.eval_on_selector_all('a[href*="/item/m"]', "els => els.slice(0,3).map(e => e.outerHTML.slice(0,3000))")
    t = pg.eval_on_selector_all('a[href*="/item/m"]', "els => els.slice(0,3).map(e => e.innerText)")
    save_json(os.path.join(ROOT, "data", "メルカリ", "形の調べ.json"), {"a": a, "text": t})
    print(len(a))
