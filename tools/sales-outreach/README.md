# 営業メール一括配信ツール

各社サイトから公開メールアドレスを集め、テンプレートで社名を差し込んだ営業メールを1日あたりの上限を守って自動送信するコマンドラインツールです。Python 3.10以上の標準ライブラリだけで動きます（インストール不要）。

## 流れ

```bash
cd tools/sales-outreach
cp config.example.json config.json      # 送信者情報を記入
cp template.example.txt template.txt    # 文面を記入（飲食・美容・宿泊など店舗向け。教育業向けは template.education.example.txt）

# 1. リストを作る（どちらか、または両方）
python3 outreach.py harvest "https://業界団体の会員一覧ページ"   # → urls.txt に各社URLを追記
python3 outreach.py harvest "https://example.or.jp/hotels/" --follow "^/hotels/[^/]+/?$"  # 一覧→各社の詳細ページ→自社サイト の場合
python3 outreach.py import my_list.csv                         # 手持ちCSV (name,url,email)

# 2. 各社サイトからメールアドレスを収集
python3 outreach.py collect urls.txt

# 3. 結果をExcelで確認（任意）
python3 outreach.py export --out companies.csv

# 4. 文面確認 → ドライラン → 本番
python3 outreach.py preview
python3 outreach.py preview --template template_education.txt   # 別の文面で確認する場合
python3 outreach.py send                          # ドライラン（何も送らない）
python3 outreach.py send --test-to 自分@example.com  # 自分宛てに最大3通だけ実送信
python3 outreach.py send --live

# 進捗をブラウザで見る（ダッシュボード）。初回はログインユーザーを作成
python3 outreach.py user add yamada
python3 outreach.py dashboard

# 配信停止の申し出があったら
python3 outreach.py unsub someone@example.co.jp
python3 outreach.py status
```

## 宛先ごとの書き分け

`collect` は、メールアドレスと一緒に、宿のサイトから **都道府県** と **特徴**（露天風呂付きの客室、カニ料理、但馬牛の料理など）を読み取ります。
以前に集めた宛先は、`py outreach.py enrich` で読み取れます。

テンプレートで使える差し込み:

| 差し込み | 入る内容 |
|---|---|
| `{region_message}` | 北陸の宿・関西の宿・不明で変わる一文（config.json の `region_messages` で書き換え可） |
| `{highlight}` | 「中でも〇〇や〇〇は、写真や動画で伝えることで…」。特徴が読み取れない宛先では、この行ごと消えます |
| `{region}` | 都道府県名（例: 石川県） |

特徴は、サイト内に2回以上出てくる言葉だけを使います。読み取りが間違うこともあるので、`py outreach.py preview -n 20` で確認してから送ってください。

## 毎日の自動送信

```bash
copy secrets.example.json secrets.json     # Mac は cp。送信用の鍵を記入
py outreach.py schedule on                  # 平日 9:30 に自動送信（Windows タスク スケジューラに登録）
py outreach.py schedule on --time 08:45 --days mon,wed,fri   # 時刻・曜日を変える
py outreach.py schedule status              # 次回の実行時刻と send.log の最新部分
py outreach.py schedule off                 # 停止
```

- 1日に送るのは `config.json` の `daily_limit` 件まで（手動送信分も含めて数えます）。1000社なら50件/日で約20営業日です
- 登録前に、設定ファイル・文面・送信用の鍵が揃っているか、サンプルの値が残っていないかを自動チェックします
- PCの電源が切れていて送れなかった日は、次に起動したときに送信します。PCが起動していないと送信されません
- 結果は `send.log` に記録され、ダッシュボード上部に最終実行日時とエラーの有無が出ます
- 送信用の鍵は `secrets.json`（gitignore済み）か環境変数で設定します。自動送信は PowerShell で設定した一時的な環境変数を読めないため、`secrets.json` を使ってください
- Windows 以外では `schedule on` が crontab に追加する1行を表示します

## ダッシュボード

`python3 outreach.py dashboard` を実行するとブラウザで http://127.0.0.1:8765/ が開きます（自分のPCの中だけで動き、外部には公開されません）。

- 送信済（目標1000社に対する達成率）、本日の送信数、送信待ち（完了までの見込み日数）、返信・商談化の数と率、アドレス取得率
- ファネル（収集 → アドレス取得 → 送信 → 返信 → 商談化）とステータス内訳
- 直近30日の日別送信数
- 送信先リスト（検索・ステータス絞り込み）。返信が来た会社は「返信あり」「商談化」、断られた会社は「配信停止」に画面から変更できます

30秒ごとに自動更新されます。

### デスクトップのアイコンから開く（Windows）

```
py outreach.py desktop
```

デスクトップに赤い封筒のアイコンができます。ダブルクリックすると、ダッシュボードがアプリのような専用ウィンドウ（Edge / Chrome）で開きます。
ウィンドウを閉じても、裏側の小さなサーバーはPCを再起動するまで動き続けます（もう一度アイコンを押せば、すぐ開きます）。

### ログイン

ダッシュボードはログインが必要です。ユーザーはコマンドで管理します（パスワードはハッシュ化してDBに保存）。

```bash
python3 outreach.py user add 名前       # 追加（パスワードを2回入力、8文字以上）
python3 outreach.py user passwd 名前    # パスワード変更
python3 outreach.py user remove 名前    # 削除
python3 outreach.py user list           # 一覧
```

- ログインは12時間操作がないと切れます。サーバーを再起動すると全員ログアウトされます
- 同じ端末から5回続けて失敗すると5分間ログインできません
- 社内の他のPCから見る場合は `dashboard --host 0.0.0.0` で起動し、`http://起動したPCのIPアドレス:8765/` を開きます。通信は暗号化されないので、社外に公開しないでください
目標社数は `config.json` の `goal`（省略時1000）で変えられます。

## 送信手段

| provider | 必要な環境変数 | 備考 |
|---|---|---|
| `resend` | `RESEND_API_KEY`（secrets.json か環境変数） | 独自ドメインを Resend で認証（SPF/DKIM）しておく。`from_email` はそのドメインのアドレス |
| `gmail` | `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | Googleアカウントで2段階認証を有効にしてアプリパスワードを発行 |

## ステータス

| status | 意味 |
|---|---|
| `ready` | 送信待ち |
| `sent` | 送信済み（同じアドレスへは二度送らない） |
| `no_email` | メール記載なし／フォームのみ（手動でフォーム営業する対象） |
| `skipped` | robots.txt で収集禁止、または「営業メールお断り」等の表示あり |
| `unsubscribed` | 配信停止 |
| `failed` | 送信・接続失敗（`error` 列に理由） |

## 法令面で組み込んでいること（特定電子メール法）

- 送信先は「サイトで公表されているアドレス」に限定し、「営業メールお断り」等の表示があるサイトは自動除外
- 全メールに送信者の氏名・住所・電話・メール、配信停止の方法を自動で付記（`config.json` の sender が未記入だと送信不可）
- 配信停止登録したアドレスへは送らない（`List-Unsubscribe` ヘッダーも付与）

拒否表示の検出は文言パターンによる自動判定のため、取りこぼしがありえます。送信前に `export` したCSVを目視で確認することをおすすめします。
