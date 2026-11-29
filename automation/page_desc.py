"""商品ページの説明文を読む（メルカリ・ラクマ。Playwright のページから）。11/30 07:43 オーナー「全てやって！」：付属品を送料に入れるため。"""
import re


def item_desc(pg, body, html):
    """商品ページの説明文（付属品を送料に入れるため・11/30 07:43 オーナー「全てやって！」）。読めなければ ""。"""
    for sel in ('[data-testid="description"]', '#item-description', '.item__description', '.item-description', '[class*="description"]'):
        try:
            el = pg.locator(sel).first
            if el.count():
                s = el.inner_text(timeout=2000).strip()
                if len(s) >= 5:
                    return s[:6000]
        except Exception:
            pass
    m = re.search(r"(商品の説明|商品説明)\s*\n([\s\S]{5,4000}?)(\n(商品の情報|商品の状態|カテゴリー|配送料の負担)|$)", body)
    if m:
        return m.group(2).strip()[:6000]
    og = re.findall(r'(?:name|property)="(?:og:)?description"[^>]*content="([^"]{5,3000})"', html)
    return og[0] if og else ""
