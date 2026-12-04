"""判定と出品（judge_list）の見送りの決まりの言葉。一括の出品（bulk_list）でも同じものを使う（12/03 17:38）。judge_list.py と同じ中身。"""
import re
BIKE = re.compile(r"自転車|ロードバイク|クロスバイク|MTB|マウンテンバイク|カセットスプロケット|スプロケット|ディレイラー|ディレーラー|クランク|チェーンリング|ブレーキ|シフター|STIレバー|ハブ|ホイール|ボトムブラケット|ペダル|デュラエース|DURA-?ACE|アルテグラ|ULTEGRA|ティアグラ|TIAGRA|クラリス|CLARIS|DEORE|デオーレ", re.I)
BIKE_MODEL = re.compile(r"(BR|RD|FD|ST|FC|CS|WH|SL|PD|BL|SM|HB|FH|CN|BB|SG|MT)-?[A-Z]{0,2}\d", re.I)
HEAVY = re.compile(r"カーオーディオ|カーナビ|カーステ|カーアンプ|パワーアンプ|プリメイン|アンプ|スピーカー|サブウーファー|ウーファー|ウーハー|レコードプレーヤー|ターンテーブル|"
                   r"カセットデッキ|デッキ|コンポ|レシーバー|チューナー|CDプレーヤー|CDプレイヤー|DVDプレーヤー|ブルーレイ|シンセサイザー|キーボード|電子ピアノ|ミキサー|"
                   r"1DIN|2DIN|１DIN|２DIN|car audio|amplifier|subwoofer|speakers?\b|turntable|receiver|cassette deck|synthesizer|keyboard", re.I)
# 12/05 06:04 オーナー「出品しないで！」（Panasonic RX-MDX77 CD/MD ラジカセ）：ラジカセ類は「ポータブル」と書いてあっても大きい品
BIG_ALWAYS = re.compile(r"ラジカセ|CDラジカセ|MDラジカセ|ラジオカセット|CDラジオ|MDラジオ|パーソナルMDシステム|パーソナルシステム|ミニコンポ|"
                        r"boom ?box|radio cassette|cd radio|md radio|personal md system|RX-[A-Z]{1,3}\d|RC-[A-Z]{1,3}\d|CFD-|ZS-[A-Z]?\d|RX-MD|RX-ED|RX-DT|RX-FT|RX-MDX", re.I)
LIGHT = re.compile(r"ポータブル|ウォークマン|walkman|portable|ヘッドホンアンプ|ポタアン|イヤホン|ヘッドホン|ミニキーボード|volca|リズムマシン|エフェクター|ペダル|"
                   r"ワイヤレススピーカー|bluetoothスピーカー|ポケット|小型|カメラ|レンズ|時計", re.I)
