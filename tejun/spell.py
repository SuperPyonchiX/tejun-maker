"""画像から読んだ文字の、読み間違いを直す。Windows には触らない。

文字読み取りは、小さな文字の「パ」を「バ」、「規」を「現」などと間違える。大きさを変えて何度か読んだ結果を比べ、
画面でよく使う言葉（WORDS）に当てはまれば、その言葉にする。
"""

import unicodedata
from difflib import SequenceMatcher

WORDS = """
OK キャンセル 閉じる 開く 保存 名前を付けて保存 上書き保存 新規 新規作成 作成 追加 削除 編集 変更 更新 適用 完了 終了 開始 停止 中止 中断
再開 一時停止 実行 再実行 次へ 戻る 進む 前へ 最初 最後 はい いいえ 続ける 続行 確認 確定 決定 選択 すべて選択 解除 選択解除 有効 無効 有効にする 無効にする
コピー 貼り付け 切り取り 元に戻す やり直し 検索 置換 すべて置換 移動 複製 並べ替え グループ化 フィルター クリア リセット 初期化 既定値に戻す
ファイル ホーム 挿入 デザイン レイアウト 表示 ツール ウィンドウ ヘルプ オプション 設定 詳細設定 詳細 環境設定 プロパティ 書式 書式設定 数式 データ 校閲 描画
印刷 印刷プレビュー プレビュー ページ設定 エクスポート インポート ダウンロード アップロード インストール アンインストール セットアップ アップデート
サインイン サインアウト ログイン ログアウト 接続 切断 再接続 送信 受信 返信 全員に返信 転送 添付 登録 登録する 解約 申し込む 購入 ユーザー名 パスワード アカウント プロフィール
参照 フォルダー 新しいフォルダー フォルダーを開く ファイルを開く 最近使ったファイル お気に入り ブックマーク 履歴 共有 リンク リンクのコピー 同期 通知 許可 拒否 ブロック
コンパイル ビルド リビルド デバッグ デバッグの開始 ブレークポイント ステップイン ステップオーバー ステップアウト ターミナル エディター プロジェクト ソリューション
エクスプローラー ナビゲーター ナビゲータ ツールボックス ライブラリ テンプレート スクリプト プログラム コマンド コンソール リポジトリ コミット プッシュ プル マージ ブランチ
テスト テスター ストラテジーテスター エキスパート インジケーター インディケータ チャート 口座履歴 リアルタイム 新規注文 自動売買 アルゴリズム取引 最適化 パラメータ パラメーター
エラー 警告 メッセージ ジャーナル 記事 検索結果 スタイル フォント サイズ 段落 図形 画像 グラフ テーブル ヘッダー フッター コメント 変更履歴 スライド スライドショー
拡大 縮小 全画面 全画面表示 最大化 最小化 元のサイズ 再生 録音 録画 撮影 ミュート 音量 カメラ マイク スピーカー メニュー メイン 一般 全般 その他 バージョン情報 終了する
言語 地域 日付 時刻 カレンダー 予定 タスク 連絡先 メール 受信トレイ 送信済み 下書き ゴミ箱 ごみ箱 アーカイブ 迷惑メール ネットワーク プライバシー セキュリティ システム デバイス
Open Save Close Cancel Apply Settings Options Preferences Help File Edit View Tools Window Search Replace Copy Paste Cut Delete Remove Add New Create
Build Compile Debug Run Start Stop Pause Resume Reset Refresh Reload Update Download Upload Install Uninstall Import Export Print Next Back Previous Finish
Continue Submit Send Login Logout Browse Connect Disconnect Commit Push Pull Merge Branch Terminal Explorer Extensions Yes No About Home Insert Format
""".split()
ALIKE = 0.5                      # 読み間違いとみなす、文字の重なりの割合
# 形が似ていて、取り違えられやすい字
TWINS = str.maketrans("ロカニタエトハーハへべぺッャュョァィゥェォ一|l1", "口力二夕工卜八一八ヘベペツヤユヨアイウエオーIII")


def plain(text: str) -> str:
    """見た目の細かな違いを除いた文字。"""
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum() or c == "ー")


def _shape(text: str) -> str:
    """濁点・半濁点と、似た字の違いを除く。"""
    bare = "".join(c for c in unicodedata.normalize("NFD", plain(text)) if not unicodedata.combining(c))
    return bare.translate(TWINS).translate(TWINS)


KNOWN = {plain(word): word for word in WORDS}
SHAPES: dict[str, str] = {}
for _word in WORDS:
    SHAPES.setdefault(_shape(_word), _word)


def known(text: str) -> str:
    """text が、よく使う言葉か、その読み間違いなら、その言葉。違えば空。"""
    if found := KNOWN.get(plain(text)) or SHAPES.get(_shape(text)):
        return found
    shape = _shape(text)
    if len(shape) < 5:                       # 短い言葉は、1文字違いの別の言葉が多い
        return ""
    near = {word for other, word in SHAPES.items()
            if len(other) == len(shape) and sum(a != b for a, b in zip(other, shape)) == 1}
    return near.pop() if len(near) == 1 else ""


def alike(first: str, second: str) -> bool:
    """読み間違いや読み落としがあっても、同じ言葉とみなせるか。"""
    first, second = _shape(first), _shape(second)
    return _overlap(first, second) >= ALIKE * max(1, min(len(first), len(second)))


def same(name: str, word: str) -> bool:
    """確かに読めた word が、name か、その一部か。「名前を付けて保存」のうち「保存」だけ読めることがある。"""
    first, second = _shape(name), _shape(word)
    return first in second or second in first or _overlap(first, second) > ALIKE * max(len(first), len(second))


def _overlap(first: str, second: str) -> int:
    return sum(block.size for block in SequenceMatcher(None, first, second, autojunk=False).get_matching_blocks())


def agreed(readings: list[str]) -> tuple[str, bool]:
    """何度か読んだ結果から決めた文字と、確かかどうか。読むたびにまるで違えば、当てにならないので空にする。"""
    readings = [text for text in readings if text]
    for text in readings:
        if plain(text) in KNOWN:
            return KNOWN[plain(text)], True
    for text in readings:
        if word := known(text):
            return word, True
    def nearest(at: int) -> list[float]:
        return sorted((SequenceMatcher(None, readings[at], other, autojunk=False).ratio()
                       for number, other in enumerate(readings) if number != at), reverse=True)
    # 同じくらい似ていれば、読み落としの少ない、長いほうにする
    best = max(range(len(readings)), key=lambda at: (round(sum(nearest(at)), 1), len(readings[at])), default=None)
    trusted = best is not None and nearest(best)[:1] > [ALIKE]
    return (readings[best] if trusted else ""), False
