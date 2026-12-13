"""買い手の質問に返事の案を作る（30分おき・送るのは人）。12/13 15:58 オーナー「全て取り入れて」（zaiko の指示書）。
- GetMemberMessages（質問・返事していないもの・直近7日）を読み、本文の言葉で種類（送料・届く日数・状態・値下げ・関税・返品・まとめ買い・その他）を分け、
  種類ごとの返事の案（英語の決まった文）を Discord に知らせる。返事は人が eBay のメッセージから送る。
- 4章：本文・送り主（買い手のID・名前）はプログラムの中だけで使い、記録にも知らせにも出さない（AI も読まない）。
  記録するのはメッセージの番号・出品ID・SKU・種類だけ（data/質問/知らせた.json）。"""
import datetime as dt, os, re, sys, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, jst, load_json, save_json, read_ledger, notify, write_run, mark_started

NAME = "質問の返事案"
NS = {"e": "urn:ebay:apis:eBLBaseComponents"}
KINDS = [
    ("関税", r"customs|duty|duties|tax|import fee|vat", "Hello, thank you for your message. For US orders, import duties are prepaid at checkout (DDP), so there is nothing extra to pay on delivery. For other countries, import duties may be charged by your local customs. Please let me know if you have any other questions."),
    ("届く日数", r"when.*(arrive|ship|deliver)|how long|delivery time|days to|arrive by|tracking|shipped yet", "Hello, thank you for your message. Your item ships from Okinawa, Japan within the handling time shown on the listing, and usually arrives in about 1-2 weeks after shipping. We upload the tracking number to eBay as soon as it ships."),
    ("送料", r"shipping cost|ship to|shipping to|postage|combined shipping|international shipping|do you ship", "Hello, thank you for your message. Shipping is free to the US and the listed countries. If your country is not shown at checkout, unfortunately we cannot ship there at this time."),
    ("値下げ", r"lower|discount|best price|cheaper|offer|deal|negotiat|reduce", "Hello, thank you for your interest! Please feel free to use the Make Offer button. We review every offer and will reply as soon as possible."),
    ("まとめ買い", r"bundle|combine|more than one|multiple|both items|two items", "Hello, thank you for your interest! If you purchase multiple items, please add them to your cart and we will ship them together whenever possible."),
    ("返品", r"return|refund|money back|warranty|guarantee", "Hello, thank you for your message. We accept returns as stated in the listing's return policy. If there is any problem with your item, please contact us through eBay first and we will do our best to help."),
    ("状態", r"condition|scratch|work|working|tested|function|battery|damage|mold|fungus|haze|defect|photo|picture|accessor|included|box|manual|charger", "Hello, thank you for your message. The item is exactly as shown in the photos and described in the listing. Please check the photos and the Condition notes for details. Let me know if you need anything else."),
]
OTHER = "Hello, thank you for your message. We will check and get back to you as soon as possible."


def main():
    mark_started(NAME)
    eb = Ebay()
    end = dt.datetime.utcnow()
    start = end - dt.timedelta(days=7)
    x = eb.trading("GetMemberMessages", "<MailMessageType>AskSellerQuestion</MailMessageType><MessageStatus>Unanswered</MessageStatus>"
                   "<StartCreationTime>%s</StartCreationTime><EndCreationTime>%s</EndCreationTime>" % (start.strftime("%Y-%m-%dT%H:%M:%S.000Z"), end.strftime("%Y-%m-%dT%H:%M:%S.000Z")))
    root = ET.fromstring(x)
    lp = os.path.join(ROOT, "data", "質問", "知らせた.json")
    log = load_json(lp, {"知らせた": {}})
    done = log.setdefault("知らせた", {})
    by = {r.get("eBayの出品ID"): r for r in read_ledger() if r.get("eBayの出品ID")}
    new, unanswered = [], 0
    for ex in root.findall(".//e:MemberMessageExchange", NS):
        mid = ex.findtext("e:Question/e:MessageID", "", NS)
        if not mid:
            continue
        unanswered += 1
        if mid in done:
            continue
        lid = ex.findtext("e:Item/e:ItemID", "", NS)
        body = (ex.findtext("e:Question/e:Subject", "", NS) or "") + " " + (ex.findtext("e:Question/e:Body", "", NS) or "")   # プログラムの中だけ
        kinds = [k for k, rx, _ in KINDS if re.search(rx, body, re.I)]
        kind = kinds[0] if kinds else "その他"
        draft = next((d for k, _, d in KINDS if k == kind), OTHER)
        sku = (by.get(lid) or {}).get("SKU", "台帳に無い出品")
        done[mid] = {"日時": jst(), "出品ID": lid, "SKU": sku, "種類": kind, "ほかの種類": kinds[1:]}
        new.append((sku, lid, kind, kinds[1:], draft))
    save_json(lp, log)
    if new:
        parts = ["・%s（出品 %s）種類：%s%s\n  返事の案：%s" % (s, l, k, ("（ほかに %s）" % "・".join(o)) if o else "", d) for s, l, k, o, d in new[:10]]
        notify("【質問の返事案】%s 新しい質問 %d件（返事していない質問 %d件）\n送るのは人：Seller Hub のメッセージ https://www.ebay.com/mesh/ord から、案を直して送ってください。\n%s" % (
            jst(), len(new), unanswered, "\n".join(parts)))
    print("返事していない質問", unanswered, "新しい", len(new))
    write_run(NAME, True, len(new), 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
