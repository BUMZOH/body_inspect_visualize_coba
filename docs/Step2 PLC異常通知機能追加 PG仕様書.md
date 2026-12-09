# 測定トレンド監視システム PLC異常通知機能追加仕様書

- 作成日：2026-12-09
- 状態：実装前仕様書（変更案）
- 対象：ボディ検査設備の測定トレンド監視システム

## 1. 目的

測定トレンドグラフのデータに5回以上連続したNGが存在する場合、同一ネットワーク上の異常通知専用KEYENCE PLCに通知し、ランプとブザーによって現場作業者に異常を知らせる。

既存の測定データ収集、グラフ作成、HTMLレポート更新機能を維持し、異常通知機能を外部モジュールとして独立させる。KISSを優先し、既存のPLC通信モジュールを再利用する。

## 2. 現行システム

| ファイル | 役割 |
|---|---|
| `insert_csv_to_db.py` | PLCからCSVをFTP取得し測定DBに登録 |
| `db.py` | 測定DB及びテーブル作成 |
| `config.json` | 既存検査設備の通信設定等 |
| `kv_com.py` | KEYENCE PLCの上位リンク通信等 |
| `body_insp_measurement_trend.ipynb` | ロット選択、測定データ取得、グラフ作成 |
| `create_realtime_report.py` | PapermillによるNotebook実行、HTML生成・更新 |

測定DBは `data/body_insp_measurement_data.db`、テーブルは `measurement_result`。CSV収集処理は各項目の最新時間帯のCSVを除外して登録し、処理終了後300秒待機する。HTML生成処理は更新処理終了後60秒待機し、ブラウザも60秒間隔で再読み込みする。従って異常通知は測定直後ではなく、CSV登録とNotebook実行のタイミングに依存する。

Notebookでは検査項目ごとにFigureを作成し、5台分のAxesを3行×2列に配置する（余った1枠は非表示）。5項目×5台で最大25個の個別グラフがある。

対象ロットは `get_latest_lot_id()` により基準日時以前の最新測定レコードから選択する。`get_lot_measurements()` はそのロットの測定データ全体を測定日時昇順で取得する。現行処理ではロット内の取得データ自体に基準日時による上限はない。今回この既存仕様は変更しない。

## 3. 改造後の構成

```text
検査設備PLC（5台）
    ↓ FTP / CSV
insert_csv_to_db.py
    ↓
body_insp_measurement_data.db
    ↓
body_insp_measurement_trend.ipynb ← create_realtime_report.py
    ├─ 既存のグラフ描画 → HTMLレポート
    └─ グラフ単位のDataFrame
          ↓
       notify_abnormality_to_plc.py
          ├─ NG連続判定
          ├─ plc_notification.db（通知履歴）
          └─ kv_com.py（上位リンク通信）
                ↓
             異常通知専用PLC
                ↓
             ランプ・ブザー
```

新規モジュール名は `notify_abnormality_to_plc.py` とする。notify = 通知する、abnormality = 異常、to_plc = PLCへ。

Notebookからは `notify_abnormality_to_plc(df)` を呼び出す。通信、通知先選択、履歴管理は新規モジュール内で完結させる。

## 4. NG連続判定仕様

- グラフに使用するDataFrameの `judgment` を使用する。測定値と上下限から再判定しない。
- `measured_at` の昇順で確認する。
- `NG` が5回以上連続した場合を通知対象とする。
- `OK` またはNG以外（欠損値含む）で連続カウントを0に戻す。
- 最新5点だけでなく、グラフ内の全データを対象とする。CSVによる一括登録の途中で発生した連続NGも検出するためである。
- 空データ、対象ロットなし、5回未満の連続NGでは通知しない。
- 異なる検査機、検査項目、ロットをまたいでカウントしない。
- ここでいう連続とはグラフ内の測定レコードの並びであり、時間間隔によるリセットや欠落測定の推定は行わない。

| 測定順の判定例 | 最大連続NG | 通知対象 |
|---|---:|---|
| OK NG NG NG OK NG NG | 3 | いいえ |
| NG NG NG NG | 4 | いいえ |
| OK NG NG NG NG NG OK | 5 | はい |
| NG NG NG NG NG NG NG | 7 | はい |
| NG NG OK NG NG NG | 3 | いいえ |

通知対象であっても、既に通知履歴が存在する場合はPLCに再送しない。

追加する判定関数：

```python
NG_THRESHOLD = 5


def has_consecutive_ng(df):
    count = 0
    for judgment in df.sort_values("measured_at")["judgment"].fillna(""):
        count = count + 1 if judgment == "NG" else 0
        if count >= NG_THRESHOLD:
            return True
    return False
```

## 5. PLC異常通知仕様

通知先は既存の検査設備PLCではなく、ランプとブザーを動作させる小規模な専用PLCとする。IPアドレスは未確定のため空文字を初期値とし、実機確認前に設定する。既存検査設備のIPアドレスを流用しない。

当初のLR10.0固定案は廃止し、検査機番号と検査項目の組み合わせで25点のデバイスを選択する。

### 5.1 デバイス割り付け（訂正反映済み）

| 検査項目 | 412 | 413 | 416 | 421 | 428 |
|---|---|---|---|---|---|
| 全長 | LR10.0 | LR10.1 | LR10.2 | LR10.3 | LR10.4 |
| 厚さ | LR11.0 | LR11.1 | LR11.2 | LR11.3 | LR11.4 |
| ボトム厚 | LR12.0 | LR12.1 | LR12.2 | LR12.3 | LR12.4 |
| 深さφ0.71 | LR13.0 | LR13.1 | LR13.2 | LR13.3 | LR13.4 |
| 内径 | LR14.0 | LR14.1 | LR14.2 | LR14.3 | LR14.4 |

当初の割り付け画像ではボトム厚が全号機LR12.0だったが、記載ミスであることを確認済み。本表を正式な変更仕様とする。

### 5.2 上位リンク通信形式

`kv_com.py` の `write_device_b(ip_add, device, value)` を使用する。ポート番号8501、通信タイムアウト設定0.5秒は既存モジュールに従う。LR10.0（LR10.00）は通信時に `LR1000` と指定する。

例：416号機の厚さ異常の場合、LR11.2をONする。

```python
response = write_device_b(PLC_IP, "LR1102", 1)
```

送信コマンドは `WR LR1102 1\r`。正常応答は `OK`。その他の応答や通信例外は正常完了と扱わない。

Python側はON書き込みのみ行う。OFF処理、ランプ点灯時間、ブザー鳴動時間、解除操作はPLC側で実装する想定。詳細はPLC設計時に確定する。既にONのビットに再度1を書いても新たな立上りにならないため、次のロットの通知を受けられるようPLC側の解除方式を確認する。

### 5.3 設定とデバイス選択

新規モジュールの冒頭に設定を集約する。番号を計算で生成せず明示的な辞書を使用し、PLC割り付け表との照合を容易にする。

```python
PLC_IP = ""
NG_THRESHOLD = 5
PLC_DEVICES = {
    "total_length":     {412: "LR1000", 413: "LR1001", 416: "LR1002",
                         421: "LR1003", 428: "LR1004"},
    "thickness":        {412: "LR1100", 413: "LR1101", 416: "LR1102",
                         421: "LR1103", 428: "LR1104"},
    "bottom_thickness": {412: "LR1200", 413: "LR1201", 416: "LR1202",
                         421: "LR1203", 428: "LR1204"},
    "depth_phi071":     {412: "LR1300", 413: "LR1301", 416: "LR1302",
                         421: "LR1303", 428: "LR1304"},
    "inner_diameter":   {412: "LR1400", 413: "LR1401", 416: "LR1402",
                         421: "LR1403", 428: "LR1404"},
}
```

検査項目名は現行Notebookの `INSP_ITEMS` と一致させる。

```python
device = PLC_DEVICES.get(inspection_item, {}).get(insp_machine_no)
if device is None:
    print(f"異常通知: デバイス未設定 / {inspection_item} / {insp_machine_no}")
    return
```

IPアドレス未設定、未登録の検査機・項目の場合は通信せず、通知履歴も登録しない。グラフ作成は継続する。将来の割り付け変更は原則として辞書の変更だけで対応する。

## 6. 重複通知防止仕様

### 6.1 1つのグラフの定義

1つのFigure全体ではなく、検査機1台・検査項目1種類・ロット1つの個別グラフを単位とする。

| カラム | 意味 | 例 |
|---|---|---|
| insp_machine_no | 検査機番号 | 412 |
| inspection_item | 検査項目 | thickness |
| part_no | 品番 | A001 |
| proc_machine_no | 加工機番号 | 25 |
| process_date | 加工日 | 2026-12-09 |

ロットIDは後ろ3項目の組み合わせ。上記5項目を通知履歴の複合主キーとする。基準日時やレポート更新日時はキーに含めない。

| 状況 | 通知動作 |
|---|---|
| 初めて5回連続NGを検出 | 通知する |
| 同じグラフを再作成 | 通知しない |
| 同じロットで別の連続NGが発生 | 通知しない |
| アプリ・PCを再起動 | 通知しない |
| 別の検査機または項目で連続NG | 独立して通知する |
| 品番・加工機・加工日のいずれかが変わる | 新しいキーとして判定する |
| 以前通知したロットに戻る | 通知しない |

### 6.2 SQLiteの構成

既存測定DBとは分離し、`data/plc_notification.db` を新設する。テーブル名は `notification_history`。初回の通知対象処理時にディレクトリ、DB及びテーブルを自動作成する。`db.py` は変更不要。

```sql
CREATE TABLE IF NOT EXISTS notification_history (
    insp_machine_no INTEGER NOT NULL,
    inspection_item TEXT NOT NULL,
    part_no TEXT NOT NULL,
    proc_machine_no INTEGER NOT NULL,
    process_date TEXT NOT NULL,
    attempted_at TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (insp_machine_no, inspection_item, part_no,
                 proc_machine_no, process_date)
);
```

`attempted_at` は通知処理開始日時（YYYY-MM-DD HH:MM:SS）、`status` は通知結果を表す。

| status | 意味 |
|---|---|
| pending | 送信前の予約記録。処理中断等で結果未確定の場合も残る |
| sent | PLCからOK応答を受信した |
| uncertain | 通信例外またはOK以外の応答。実機確認が必要 |

`sent` はPLCの書き込み応答を意味し、ランプ・ブザーの実動作を確認したことまでは意味しない。

### 6.3 通知処理フロー

```text
DataFrame取得
    ↓
空データまたは連続NGなし？ ─ Yes → 終了
    ↓ No
IP・デバイス設定が有効？ ─ No → ログ出力して終了
    ↓ Yes
5項目のキーを取得
    ↓
SQLiteへ pending を INSERT OR IGNORE
    ↓
新規登録できた？ ─ No → 通知済みとして終了
    ↓ Yes
DBのコミット完了
    ↓
PLCデバイスへ1を書き込む
    ↓
OK応答？ ─ Yes → sent
    └ No・例外 → uncertain
    ↓
SQLiteに結果をUPDATEしてコミット
    ↓
DB接続を閉じて終了
```

単純なSELECT後のINSERTではなく、複合主キーと `INSERT OR IGNORE` の結果（`cursor.rowcount`）を使用する。同時実行時にも同一キーの予約が重複しないようにする。

```python
with conn:
    cursor = conn.execute("""
        INSERT OR IGNORE INTO notification_history
        VALUES (?, ?, ?, ?, ?, ?, 'pending')
    """, (*key, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

if cursor.rowcount == 0:
    return

# コミット後にPLC通信を実行する
```

DB接続は `contextlib.closing` 等で確実に閉じる。通信中はDBの書き込みトランザクションを保持しない。

### 6.4 通信失敗・中断時の方針

PLCとSQLiteは別システムであり、厳密な意味での「必ず1回だけ成功」は保証できない。今回は重複通知防止を優先し、1キーにつき自動送信試行を最大1回とする。

送信後に応答だけが消失する可能性があるため、`uncertain` や `pending` でも自動再送しない。送信前にPCが停止した場合や接続失敗の場合も通知されないまま履歴が残り得る。これらは現場確認が必要である。

DB登録失敗時はPLCに書き込まない。PLC書き込み後に結果更新が失敗した場合はpendingが残り得るが、自動再送しない。エラーはログに出し、Notebookのグラフ作成を継続する。

通知履歴DBは永続保存する。削除・復元・別PCへの移行によって重複通知が起きる可能性がある。自動削除は今回実装しない。再通知が必要な場合の履歴解除手順は別途決める。

## 7. プログラム変更箇所

### 7.1 notify_abnormality_to_plc.py（新規）

追加する要素：

| 要素 | 内容 |
|---|---|
| DB_PATH | モジュール位置を基準に通知履歴DBを指定 |
| PLC_IP | 専用PLCのIPアドレス |
| PLC_DEVICES | 25通りのデバイス辞書 |
| NG_THRESHOLD | 連続NGの閾値（5） |
| has_consecutive_ng(df) | 連続NGの有無を判定 |
| notify_abnormality_to_plc(df) | 通知条件確認、履歴予約、通信、結果保存 |

```python
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "plc_notification.db"
```

DataFrameの先頭行から5項目のキーを取得する。検査機番号と加工機番号はint、その他はstrに変換する。入力は既存Notebookが取得した単一グラフ分のデータを前提とする。

```python
row = df.iloc[0]
key = (
    int(row["insp_machine_no"]), str(row["inspection_item"]),
    str(row["part_no"]), int(row["proc_machine_no"]),
    str(row["process_date"]),
)
```

PLC通信には既存関数を使用する。正常応答以外及び例外はuncertainとして保存する。

```python
from kv_com import write_device_b

try:
    response = write_device_b(PLC_IP, device, 1)
    status = "sent" if response == "OK" else "uncertain"
    print(f"PLC異常通知: {key} / {device} / {response}")
except Exception as error:
    status = "uncertain"
    print(f"PLC異常通知失敗（要確認）: {key} / {device} / {error}")
```

その後、5項目のキーをWHERE条件にしてstatusをUPDATEする。SQLにはプレースホルダを使用する。

### 7.2 body_insp_measurement_trend.ipynb（変更）

Importセルに追加：

```python
from notify_abnormality_to_plc import notify_abnormality_to_plc
```

Settingsセルに追加（Papermillのパラメータ対象セル）：

```python
ENABLE_PLC_NOTIFICATION = False
```

`create_measurement_trend_figure()` 内の5台分の描画ループで、既存の `plot_measurement_trend(df, ax)` の直後に追加する。

```python
# 1台分のグラフを描画（既存）
plot_measurement_trend(df, ax)

# PLCへの異常通知（追加）
if ENABLE_PLC_NOTIFICATION:
    try:
        notify_abnormality_to_plc(df)
    except Exception as error:
        print(f"異常通知処理エラー: {error}")
```

対象ロットなしの場合は既存のcontinueにより通知処理に進まない。グラフ描画関数、ロット検索SQL、集計、レイアウトは変更しない。

### 7.3 create_realtime_report.py（変更）

過去データ確認時の誤通知防止のため、リアルタイム実行時のみ通知を有効化する。

関数定義の変更：

```python
def create_html_report(std_datetime, enable_plc_notification=False):
```

既存の `pm.execute_notebook()` のparametersに追加：

```python
parameters={
    "STD_DATETIME": std_datetime,
    "ENABLE_PLC_NOTIFICATION": enable_plc_notification,
},
```

main()の呼び出し箇所を変更：

```python
create_html_report(
    current_std_datetime,
    enable_plc_notification=std_datetime is None,
)
```

`std_datetime` は起動時の入力が空ならNone、日時指定があれば正規化された日時文字列である。毎回生成する `current_std_datetime` ではなく、起動時入力の有無で通知可否を決める。

| 実行方法 | 通知 |
|---|---|
| 起動時にEnter（現在日時） | 有効 |
| 起動時に基準日時を入力 | 無効 |
| Notebookを直接実行 | 初期設定では無効 |
| ブラウザの再読み込み | PLC通信なし（HTML表示のみ） |

Papermillによる一時Notebook生成、nbconvert、HTML置換、自動更新タグ、既存更新間隔は変更しない。

注意：リアルタイム実行開始時に既に表示対象ロット内に連続NGが存在し、履歴がない場合は通知される。新規測定分だけに限定する仕様ではない。

### 7.4 変更しないファイル

`kv_com.py`、`config.json`、`db.py`、`insert_csv_to_db.py` は変更不要。既存測定DBのテーブル構造も変更しない。

## 8. 改造後のフォルダ構成

```text
プロジェクト/
├── app/
│   ├── body_insp_measurement_trend.ipynb  # 変更
│   ├── create_realtime_report.py         # 変更
│   ├── notify_abnormality_to_plc.py      # 新規
│   ├── kv_com.py                        # 変更なし
│   ├── config.json                      # 変更なし
│   ├── db.py                            # 変更なし
│   └── insert_csv_to_db.py               # 変更なし
└── data/
    ├── body_insp_measurement_data.db     # 変更なし
    └── plc_notification.db              # 自動生成
```

## 9. 動作確認計画

まず実機通信を模擬したテストと一時SQLite DBで確認し、その後専用PLCを接続して確認する。実運用中の検査PLCにテスト書き込みを行わない。

| No. | 確認内容 | 期待結果 |
|---:|---|---|
| 1 | 空データ・対象ロットなし | 通知なし |
| 2 | 4回連続NG | 通知なし |
| 3 | 5回連続NG | 1回通知 |
| 4 | 6回以上連続NG | 1回通知 |
| 5 | 途中にOK・欠損値 | カウントリセット |
| 6 | グラフ途中に5連続NG、末尾OK | 通知対象 |
| 7 | 測定日時が順不同 | 日時順に判定 |
| 8 | 同じグラフの再作成 | 再通知なし |
| 9 | 同じロットの別の連続NG | 再通知なし |
| 10 | アプリ・PC再起動 | 再通知なし |
| 11 | ロット変更 | 独立して通知 |
| 12 | 別の検査機・検査項目 | 独立して通知 |
| 13 | 全25通りの割り付け | 指定のビットのみON |
| 14 | ボトム厚の5台 | LR12.0～LR12.4に対応 |
| 15 | IP・デバイス未設定 | 通信・履歴登録なし |
| 16 | PLC正常応答 | sentを記録 |
| 17 | PLCエラー応答・タイムアウト | uncertain、再送なし、描画継続 |
| 18 | 予約後の強制終了 | pending、再送なし |
| 19 | DB登録失敗 | PLC書き込みなし、描画継続 |
| 20 | 同一キーの同時処理 | 自動送信試行最大1回 |
| 21 | 過去日時指定 | 通知なし |
| 22 | Notebook直接実行（初期値） | 通知なし |
| 23 | リアルタイム実行 | 通知有効 |
| 24 | HTMLの再読み込み | PLC通信なし |
| 25 | PLC側の解除後、新しいロット | ランプ・ブザー再動作 |
| 26 | 改造前後のグラフ比較 | 既存表示に変化なし |

## 10. 実装前の確認事項・制約

- 専用PLCのIPアドレス、上位リンク通信設定、LRデバイス割り付けを実機で確認する。
- PLC側のランプ・ブザーの保持、解除、再通知受付の仕様は未確定。
- 通信エラー時に自動再送しない方針は、通知漏れの可能性を伴う。pending・uncertainの確認運用を決める。
- 既存ロットの初回通知を許容する方針。必要なら運用開始時の扱いを別途検討する。
- 複数PCで個別の通知DBを使用するとPC間の重複通知は防げない。通知を有効にする実行環境は原則1台とすることを推奨する。
- 現行CSV収集方式に起因する通知遅延がある。本機能は品質異常の補助通知であり、安全インターロックや即時停止制御の代替ではない。
- 実機通信、実測定DBを使った動作確認は未実施。本書のテスト項目は予定であり合格済みを意味しない。

## 11. まとめ

今回の変更では、既存Notebookの個別グラフデータを利用し、5連続NGを検出した場合に専用PLCへ通知する。検査機・検査項目に応じた25点のデバイス割り付けを明示的な辞書で管理する。SQLiteの複合主キーによって同一グラフの重複通知を防止し、過去データ閲覧時には通知を無効化する。

変更対象は既存2ファイルと新規1モジュールのみ。既存機能を維持しながら、将来のデバイス割り付けや閾値変更を容易にする。

本書は実装前の仕様書であり、今回の資料作成に伴うプログラムファイルの変更は行わない。
