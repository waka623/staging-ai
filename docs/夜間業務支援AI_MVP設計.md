# 夜間業務支援AI MVP設計書

作成日：2026-11-30　／　対象：障害者支援施設などの夜勤帯（入所系を想定）

> 表記ルール：**【仮説】**は現場への確認が必要な前提です。**【要確認】**は法令・規約・料金など、公式資料で確かめる必要がある事項です。本書では外部資料の原文を閲覧できていないため、数値は載せていません。

---

## 0. 結論：MVPは「① 音声入力＆申し送り自動要約」

| 候補 | 開発コスト | 期間 | 効果の体感 | 主なリスク | 判定 |
|---|---|---|---|---|---|
| **① 音声メモ → 記録構造化 → 申し送り要約** | 低（入力1画面と確認1画面、LLMは1回の呼び出し） | 短 | **毎勤務の記録・申し送り作成で、すぐに体感できる** | 原文にない内容の追加 → 職員の確認で防ぐ | **採用** |
| ② 夜間トリアージ＆オンコール報告 | 中（施設マニュアルの整備と、RAGの品質検証が必要） | 中 | 緊急時だけで、頻度が低い | 判断を誤ると利用者の健康に直結する。医療的判断との線引きが要る | 第2段階 |
| ③ 行動データ相関・予兆ダッシュボード | 高（数か月分のデータ蓄積と統計検証が必要） | 長 | 効果が出るまで時間がかかる | 相関の誤解釈、データ不足 | 第3段階（①のデータを流用） |

**選定理由**

1. 夜勤では記録と申し送りが**毎回**発生するため、1勤務目から効果を測れます【仮説：先方で確認】。
2. AIの役割は「書き起こし・整理」に限られ、**最終判断は職員の確認**で担保できます。医療判断に踏み込む②より安全です。
3. ①で蓄積した構造化記録（睡眠・不穏・食事など）は、そのまま②のトリアージ入力と③の分析データになります。**最初に作るデータ基盤として無駄がありません。**

---

## 1. ターゲットユーザーと夜間の操作フロー

### 1-1. ユーザー

| ロール | 想定 | UIの要件 |
|---|---|---|
| 夜勤職員 | ITが苦手な層や外国人職員を含む。片手でスマホを操作 | 大きなボタン、1画面1操作、ふりがな付きのやさしい日本語、母語での入力 |
| 日勤リーダー／サビ管 | 朝に申し送りを受け取る | 一覧で確認し、元のメモに戻って確かめられること |
| 管理者 | 利用者・職員のマスタと権限を管理する | PC画面 |

### 1-2. 夜勤中の操作フロー（例）

```
[22:00 巡視] → [02:30 Aさん起きてくる] → [05:00 巡視] → [06:30 勤務終了前]
     │                │                        │                 │
  ①メモ入力        ①メモ入力               ①メモ入力        ②まとめて確認 → ③申し送り確定
```

1. **メモ入力（1件あたり約10〜20秒を目標【仮説】）**
   - ホーム画面に利用者の顔なしカードが並びます（居室番号と呼び名）。
   - カードをタップし、🎤ボタンを押して話します。MVPでは**スマホのOS標準キーボードの音声入力**で文字にします。追加費用はかからず、アプリ側に音声を保存しません。
   - 例：「2時半、Aさん起きてきて『家に帰りたい』って。トイレ誘導して3時に入眠」
   - 「保存」で完了します。**この時点ではAIを呼びません**（入力を待たせないため）。
   - 母語で入力した場合は「原文」として保存し、AIが日本語の記録案を作ります（原文は常に併記）。
2. **まとめて構造化（勤務終了前の1回）**
   - 「記録をつくる」ボタンを押すと、その勤務のメモを利用者ごとにAIが構造化します。
   - 画面には**左に元メモ、右にAIの記録案**を並べます。区分（本人の発言／職員の観察／家族などからの情報／対応）、時刻、**要確認フラグ**を表示します。
   - 職員は修正して「確認済み」を押します。**確認済みでない記録は申し送りに出しません。**
3. **申し送り確定**
   - 確認済みの記録から「日勤へ引き継ぐ事項」だけを抽出します。**引き継ぎ事項がない利用者は行を作りません。**
   - 各行に元記録へのリンクを付けます。日勤リーダーは「読了」チェックを付けます（口頭連絡が届いたか分からない、という問題への対策）。

### 1-3. 緊急時の扱い（MVPの範囲外を明示）

- 記録画面に「🚑 緊急時はこのアプリより先に、施設の緊急連絡手順に従う」を常時表示します。
- MVPのAIは**症状の評価・緊急度判定・医療的助言をしません**。これは②で、看護職と手順を整備してから扱います。

---

## 2. 推奨技術スタック

既存リポジトリ（Next.js 16 / Supabase / Anthropic SDK / Tailwind 4）と同じ構成にし、学習コストと運用コストを抑えます。

| 層 | 採用 | 理由 |
|---|---|---|
| フロントエンド | **Next.js 16（App Router）＋ Tailwind CSS 4、PWA** | スマホのホーム画面に追加でき、アプリストアへの申請は不要。既存の知見を流用できる |
| 音声入力 | **OS標準キーボードの音声入力**（MVP） | 実装・費用ゼロ。音声データがアプリのサーバーを通らない。※OS側の音声処理の扱いは端末ポリシーとして【要確認】 |
| バックエンド | **Next.js Server Actions / Route Handlers** | 別サーバーが不要。LLM呼び出しはサーバー側だけで行う |
| DB・認証 | **Supabase（Postgres＋Auth＋RLS）** | 施設単位のデータ分離をRLSで強制できる。リージョンの選択は【要確認】 |
| LLM | **Anthropic Claude API（`@anthropic-ai/sdk`）、モデル `claude-opus-5-5`** | 日本語の構造化に強い。structured outputs でJSONスキーマを守らせられる |
| 入力検証 | **zod** | LLMの出力とフォーム入力をサーバー側で検証する |
| ホスティング | Vercel（または国内リージョンのPaaS） | 個人情報の保存場所の要件次第で選ぶ【要確認】 |

### 2-1. LLM呼び出しの構成

- **呼び出しは「構造化」と「申し送り抽出」の2種類だけ**にします。どちらも1回の Messages API 呼び出しで完結し、エージェント化はしません。
- 設定（Opus 5.5 の仕様に合わせる）
  - `thinking` は**省略**します（Opus 5.5 では無効化できない）。`output_config.effort` は `"low"` から評価を始め、品質が足りなければ `"medium"` に上げます。
  - **structured outputs**（`output_config.format` に JSON Schema）で出力形式を固定し、さらに zod で再検証します。※Opus 5.5 は `tool_choice` で特定ツールを強制できないため、forced tool-use ではなく structured outputs を使います。
  - **システムプロンプトにプロンプトキャッシュ**（`cache_control`）を付け、固定部分のコストを下げます。
  - **拒否時のフォールバック**：`betas: ["server-side-fallback-2026-07-01"]` と `fallbacks: "default"` を設定します。`stop_reason` は必ず確認し、失敗時は「元メモのまま手動で記録」に切り替えます。
- **コスト**：モデル単価（Opus 5.5 は入力 $4／出力 $20 per 1M tokens）× 1勤務あたりのトークン数で見積もります。実際のトークン数は試作後に `usage` を記録して測ります（本書では推定値を出しません）。より安価なモデル（例：Haiku 5.5）への切り替えは、同じ評価セットで品質を比べてから判断してください。

---

## 3. データベース設計

### 3-1. 方針（プライバシー）

- **LLMには実名を送りません。** 利用者・職員の実名はDBにだけ保存し、LLMには `[R01]` `[S01]` のような**仮名トークン**で渡します。表示するときにサーバー側で実名に戻します。
- 障害や病歴に関する情報は、個人情報保護法上の**要配慮個人情報**にあたる可能性が高いため、取得・第三者提供（外部APIへの送信を含む）の扱いを利用規約・同意書で整理します【要確認：法務】。
- **全テーブルに `facility_id`** を持たせ、RLSで「自分の施設のデータだけ」に制限します。
- 原文メモは**改ざんできない**ようにします（更新を禁止し、訂正は新しい行で行う）。AIの出力と職員の確定版は別々に保存します。

### 3-2. テーブル

```sql
-- 施設
create table facilities (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  created_at timestamptz not null default now()
);

-- 職員（Supabase Auth の users と 1:1）
create table staff (
  id uuid primary key references auth.users(id),
  facility_id uuid not null references facilities(id),
  display_name text not null,           -- 実名（LLMには送らない）
  pseudonym text not null,              -- 'S01' など
  role text not null check (role in ('night_staff','leader','admin')),
  preferred_language text not null default 'ja',  -- UI表示言語
  unique (facility_id, pseudonym)
);

-- 利用者
create table residents (
  id uuid primary key default gen_random_uuid(),
  facility_id uuid not null references facilities(id),
  pseudonym text not null,              -- 'R01'（LLMに渡すのはこれだけ）
  display_name text not null,           -- 画面表示用の呼び名
  name_aliases text[] not null default '{}', -- マスキング辞書（フルネーム、愛称、読みなど）
  room_label text,                      -- 居室番号
  active boolean not null default true,
  unique (facility_id, pseudonym)
);

-- 勤務（夜勤1回 = 1行）
create table shifts (
  id uuid primary key default gen_random_uuid(),
  facility_id uuid not null references facilities(id),
  staff_id uuid not null references staff(id),
  starts_at timestamptz not null,
  ends_at timestamptz,
  status text not null default 'open' check (status in ('open','structuring','closed'))
);

-- 音声メモ（原文。更新禁止）
create table memos (
  id uuid primary key default gen_random_uuid(),
  facility_id uuid not null references facilities(id),
  shift_id uuid not null references shifts(id),
  resident_id uuid references residents(id),   -- 未選択も許容
  observed_at timestamptz not null,            -- 出来事の時刻（入力時刻と分ける）
  raw_text text not null,                      -- 原文（母語可）
  input_language text not null default 'ja',
  masked_text text not null,                   -- 仮名化済み（LLMに送るのはこれ）
  created_by uuid not null references staff(id),
  created_at timestamptz not null default now()
);

-- 介護記録（AI案と確定版を同じ行で、別カラムに保存）
create table care_records (
  id uuid primary key default gen_random_uuid(),
  facility_id uuid not null references facilities(id),
  shift_id uuid not null references shifts(id),
  resident_id uuid not null references residents(id),
  ai_draft jsonb not null,           -- LLM出力（スキーマは 4-1 を参照）
  final_record jsonb,                -- 職員が確定した内容
  status text not null default 'draft' check (status in ('draft','confirmed')),
  source_memo_ids uuid[] not null,   -- 根拠メモ
  confirmed_by uuid references staff(id),
  confirmed_at timestamptz,
  llm_model text not null,
  prompt_version text not null
);

-- 申し送り（引き継ぎ事項のある利用者のみ、1行ずつ）
create table handover_items (
  id uuid primary key default gen_random_uuid(),
  facility_id uuid not null references facilities(id),
  shift_id uuid not null references shifts(id),
  resident_id uuid not null references residents(id),
  priority text not null check (priority in ('high','normal')),
  summary text not null,
  action_for_day_shift text,         -- 日勤がすべきこと（職員が確定）
  source_record_id uuid not null references care_records(id),
  status text not null default 'draft' check (status in ('draft','confirmed')),
  acknowledged_by uuid references staff(id),   -- 日勤の読了
  acknowledged_at timestamptz
);

-- 監査ログ（閲覧・LLM送信・確定・エクスポート）
create table audit_logs (
  id bigint generated always as identity primary key,
  facility_id uuid not null,
  actor_id uuid,
  action text not null,              -- 'llm_request','confirm','view','export' など
  target_table text,
  target_id uuid,
  detail jsonb,                      -- LLM送信時は件数とトークン数のみ。本文は残さない
  created_at timestamptz not null default now()
);

-- RLS（例：memos。ほかのテーブルも同じ形）
alter table memos enable row level security;
create policy memos_same_facility on memos
  for select using (facility_id = (select facility_id from staff where id = auth.uid()));
create policy memos_insert_own on memos
  for insert with check (
    created_by = auth.uid()
    and facility_id = (select facility_id from staff where id = auth.uid())
  );
-- UPDATE / DELETE のポリシーは作らない（原文の改ざんを防ぐ）
```

### 3-3. マスキング処理（`lib/privacy/mask.ts`）

1. 施設の `residents.name_aliases` と `staff.display_name` から辞書を作り、**長い語から順に**置換します（「山田太郎」→`[R01]`、「タロウさん」→`[R01]`）。
2. 電話番号、郵便番号、メールアドレス、生年月日らしき日付、住所の番地パターンは正規表現で `[PHONE]` などに置き換えます。
3. 家族の続柄（母・兄など）は記録上必要なので残します。家族の**氏名**は辞書にないため、AIへの指示で「人名らしき語は `[NAME]` と書く」とします。さらに保存前の画面で、**未マスクの可能性がある語をハイライト**します。
4. LLMの出力を表示するときに、トークンを実名へ戻します（`unmask`）。**未知のトークンが含まれていたら、エラーとして職員に確認を促します。**

> 辞書による置換では漏れを防ぎきれません。MVPでは、入力画面で「利用者の名前はカードで選び、本文には書かなくてよい」と案内し、漏れが起きにくい運用にします。

---

## 4. コアとなるシステムプロンプト案

### 4-1. 構造化（メモ → 介護記録案）

```text
あなたは障害者支援施設の夜勤記録を整理するアシスタントです。
職員が書いた短いメモを、施設の記録様式に沿って整理します。判断や評価はしません。

# 入力
- 1人の利用者について、1回の夜勤中に書かれたメモのリスト（id、時刻、本文）。
- 人名は [R01]（利用者）、[S01]（職員）、[NAME]（その他の人物）に置き換え済みです。
- 本文は日本語以外の言語で書かれていることがあります。

# 必ず守ること
1. メモに書かれていない事実、原因、診断、感情の推測を書かない。
   例：「眠れなかった」とだけ書かれていれば「不眠のため不穏」とは書かない。
2. 情報を次の区分に分ける。
   - resident_statement：本人の発言。かぎかっこで書かれた言葉は原文のまま残す。
   - staff_observation：職員が見たこと・測ったこと（時刻、数値、様子）。
   - third_party_info：家族・他職員などから聞いた情報。誰から聞いたかを書く。
   - staff_action：職員が行った対応。
   どの区分か判断できないときは staff_observation に入れ、needs_check に理由を書く。
3. 時刻・数値・薬の名前はメモのとおりに書き写す。表記の補正（2時半→02:30）だけは行ってよい。
4. メモどうしの矛盾、時刻の欠落、読み取れない語は needs_check に書く。自分で補わない。
5. 日本語以外の入力は日本語に訳す。訳しにくい語は needs_check に原語のまま書く。
6. 人名が置換されずに残っているように見える場合は、その語を [NAME] に置き換え、needs_check に「人名の可能性」と書く。
7. 文体は「〜する。」「〜あり。」の簡潔な記録体にする。敬語や形容は加えない。
8. 各項目に、根拠となるメモの id を source_memo_ids として付ける。

# 出力
指定された JSON スキーマに従う。該当する内容がない区分は空の配列にする。
```

**出力スキーマ（`output_config.format`、zod でも同じ定義）**

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["entries", "needs_check"],
  "properties": {
    "entries": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["time", "category", "text", "source_memo_ids"],
        "properties": {
          "time": { "type": ["string", "null"], "description": "HH:MM。不明なら null" },
          "category": { "type": "string", "enum": ["resident_statement", "staff_observation", "third_party_info", "staff_action"] },
          "text": { "type": "string" },
          "source_memo_ids": { "type": "array", "items": { "type": "string" } }
        }
      }
    },
    "needs_check": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["reason", "source_memo_ids"],
        "properties": {
          "reason": { "type": "string" },
          "source_memo_ids": { "type": "array", "items": { "type": "string" } }
        }
      }
    }
  }
}
```

### 4-2. 申し送り抽出（確定済み記録 → 日勤向け）

```text
あなたは夜勤から日勤への申し送りを作るアシスタントです。
入力は、職員が確認済みの介護記録です（利用者ごと、仮名化済み）。

# 必ず守ること
1. 日勤が「知っておく、または対応する必要がある」事項だけを抜き出す。
   対象の例：体調の変化、睡眠の大きな乱れ、転倒・ヒヤリハット、服薬の変更・拒否、
   本人の強い訴え、家族からの依頼、物品の不足。
2. 引き継ぐ事項がない利用者は出力に含めない。「特記事項なし」の行は作らない。
3. 記録にない内容、原因の推測、医療的な判断を書かない。
4. 日勤がすべきことは、記録に書かれた依頼・予定がある場合だけ書く。書かれていなければ null にする。
   自分で対応を提案しない。
5. priority は、転倒・けが・服薬の問題・体調の変化を含む場合だけ "high"、それ以外は "normal" にする。
6. 各項目に、根拠となる記録の id を付ける。
7. 1項目は60字程度までの記録体で書く。
```

---

## 5. 開発の初期ステップ

### 5-1. ディレクトリ構成（新規プロジェクト）

```
night-shift-assist/
  src/
    app/
      (staff)/                    # 夜勤職員向け（スマホ）
        shift/page.tsx            # 勤務開始・利用者カード一覧
        shift/memo/[residentId]/  # メモ入力
        shift/review/             # 元メモとAI案の比較・確定
      (leader)/
        handover/[shiftId]/       # 申し送りの閲覧・読了
      (admin)/
        residents/  staff/        # マスタ管理（別名辞書を含む）
      login/
    lib/
      ai/
        structure-memos.ts        # 4-1 の呼び出し
        extract-handover.ts       # 4-2 の呼び出し
        prompts/                  # プロンプト本文（バージョン番号付き）
        schemas.ts                # zod と JSON Schema
      privacy/
        mask.ts  unmask.ts        # 仮名化と復元
        mask.test.ts              # 最優先でテストする
      supabase/                   # client / server / admin
      audit.ts                    # 監査ログ書き込み
      i18n/                       # ja（ふりがな付き）, en, vi, id など【仮説：職員の母語で選ぶ】
    components/
      big-button.tsx  resident-card.tsx  diff-view.tsx
  supabase/migrations/0001_init.sql
  eval/
    fixtures/                     # 架空メモと期待出力
    run-eval.ts                   # 「原文にない情報の追加」と「抜け」を数える
```

### 5-2. 実装の順番

| 順 | 作るもの | 完了条件 |
|---|---|---|
| 1 | **マスキング（`mask.ts`）とテスト** | 架空の名前・愛称・電話番号を含むテストケースがすべて置換される。未知トークンの検出が動く |
| 2 | DBのマイグレーションとRLS | 他施設のユーザーで読めないことをテストで確認する |
| 3 | メモ入力画面（AIなし） | スマホで、1件を3タップ以内で保存できる |
| 4 | **構造化API（`structure-memos.ts`）＋比較・確定画面** | 架空メモ20件程度の評価セットで「原文にない情報の追加 0件」を目標に、プロンプトを調整する |
| 5 | 申し送り抽出と読了チェック | 引き継ぎ事項のない利用者の行が作られない |
| 6 | 監査ログ・デモモード | LLMに送った本文がログやコンソールに残らない |

> 最初にマスキングを作るのは、**実データを1件でも扱う前に必要な安全装置**だからです。開発中と試行の初期は**架空データだけ**で進めます。

### 5-3. セキュリティ・運用チェックリスト

- [ ] APIキーはサーバー側の環境変数のみに置き、クライアントへ渡さない
- [ ] LLMへの送信は `masked_text` だけ。リクエストとレスポンスの本文はログに出さない
- [ ] LLM提供者のデータ取扱い条件（保持期間、学習への利用の有無、リージョン）を契約前に公式規約で確認する【要確認】
- [ ] 端末紛失への対策：短いセッションの有効期限、PIN再認証、端末にデータを残さない（PWAのキャッシュに記録本文を入れない）
- [ ] 共用端末を想定したログアウト導線（勤務終了時に自動ログアウト）
- [ ] 利用者・家族への説明と同意、職員への研修（AI案は必ず確認する）
- [ ] 記録の保存年限・様式が、指定基準や自治体の運営指導の要件を満たすか確認する【要確認】
- [ ] 評価指標：入力から確定までの合計時間、転記回数、抜け件数、原文にない情報の追加件数（試行前後で比較する）
