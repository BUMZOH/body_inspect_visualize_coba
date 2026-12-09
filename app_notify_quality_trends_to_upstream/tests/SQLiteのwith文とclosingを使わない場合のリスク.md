# SQLiteのwith文とclosingを使わない場合のリスク

## 1. 目的と結論

Pythonのsqlite3で従来から使用している次の書き方について、接続管理上のリスクを理解する。

```python
with sqlite3.connect(DB_PATH) as conn:
    conn.execute(sql)
```

この書き方は誤りではない。通常のトランザクション設定ではcommit・rollbackを自動化できる。ただし、接続の終了は自動化されない。

今回のPLC異常通知モジュールでは、接続を短い関数内で使用し、通常はPapermillによるNotebookの実行ごとにカーネルが終了するため、接続の長期蓄積リスクは比較的小さいと考えられる。従来方式を採用することは合理的だが、接続の解放時期を保証する設計ではないことを理解して運用する。

## 2. commit・rollback・closeの違い

| 操作 | 役割 |
| --- | --- |
| commit() | トランザクションの変更を確定する |
| rollback() | 未確定の変更を取り消す |
| close() | DB接続を閉じ、関連リソースを解放する |

commitは接続終了ではない。接続を維持したまま複数のトランザクションを実行できる。

```text
接続開始
  ↓
SQL実行
  ↓
commit（変更確定）
  ↓
接続はまだ有効
  ↓
close（接続終了）
```

## 3. 3種類の書き方

### A. 従来方式（今回採用）

```python
with sqlite3.connect(DB_PATH) as conn:
    conn.execute(sql)
```

正常終了時に開いているトランザクションをcommitし、例外が外に伝わる場合にはrollbackする。closeは実行しない。with文は変数のスコープを作らないので、ブロックの外でもconnを使用できる。

### B. try-finally方式

```python
conn = sqlite3.connect(DB_PATH)
try:
    with conn:
        conn.execute(sql)
finally:
    conn.close()
```

正常終了、例外、途中returnでもfinallyによってcloseする。

### C. closing方式

```python
from contextlib import closing

with closing(sqlite3.connect(DB_PATH)) as conn:
    with conn:
        conn.execute(sql)
```

Bと同等の接続管理を簡潔に記述できる。closing自体はcommit・rollbackを行わないので、内側のwith connが必要になる。

| 項目 | A | B | C |
| --- | --- | --- | --- |
| 自動commit・rollback | あり | あり | あり |
| 正常終了時の明示的close | なし | あり | あり |
| 例外・return時の明示的close | なし | あり | あり |
| 接続終了時期 | オブジェクト管理に依存 | 明確 | 明確 |

※ 通常のトランザクション設定を前提とする。autocommit=Trueの場合などは挙動が異なる。強制終了や電源断時にfinallyやclosingが実行される保証はない。

## 4. なぜ従来方式でも問題が起きにくいのか

```python
def get_data():
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT * FROM sample").fetchall()
    return rows
```

関数終了後、connやカーソルへの参照が残らなければ、Connectionオブジェクトは回収対象になる。CPythonでは参照カウントと循環参照を回収するGC（ガベージコレクション）が働く。Connectionが破棄されれば接続も解放される。

ただし、関数終了と接続終了が必ず同時になるわけではない。SQLiteのConnection内部の参照関係や、カーソル、例外のトレースバックなどによって回収が遅れることがある。Pythonの実装によっても回収時期は異なる。

## 5. closingを使わない場合の具体的リスク

### 5.1 ファイルハンドル・メモリの蓄積

接続はDBファイルを扱うためのOSリソースやSQLite内部のキャッシュなどを使用する。接続を繰り返し生成し、参照が残ると、リソースが増加する可能性がある。長時間稼働するTkinterアプリや常駐プログラムでは注意する。

### 5.2 データベースロック

接続が残っているだけで必ずロックが残るわけではない。通常、commit・rollbackが完了し、実行中のSQLもなければ書き込みロックは解放される。

一方、読み出し途中のカーソルや未終了のトランザクションが残ると、他の接続の書き込みやcommitが妨げられる場合がある。WALモードでは長い読み出しがチェックポイントを妨げることもある。症状の例は `sqlite3.OperationalError: database is locked` である。ただし、このエラーだけでclose忘れが原因とは断定できない。

### 5.3 WindowsでのDBファイル操作

開いたファイルハンドルが残ると、DBファイルの削除・名前変更・置換ができない場合がある。バックアップや復旧作業で問題になることがある。なお、稼働中のDBを単純コピー・置換すること自体にも整合性上の注意が必要であり、バックアップにはSQLiteのbackup APIなどを検討する。

### 5.4 例外や途中return

with文から例外が伝わればトランザクションはrollbackされるが、接続はcloseされない。例外のトレースバックが関数のローカル変数を保持する場合もある。途中returnでも明示的closeは行われない。

### 5.5 Jupyter Notebook

セルのトップレベルで作成したconnはセル終了後もカーネル内に残る。関数内で完結する場合より接続が残りやすい。カーネルを長時間起動したまま使う場合は特に注意する。

### 5.6 Python 3.13以降の警告

Python 3.13以降ではclose()を呼ばずにConnectionが破棄されるとResourceWarningが発生する。通常の警告設定では表示されない場合がある。警告が見えないことは接続管理が適切である証明にはならない。

## 6. 今回のPLC異常通知プログラムの評価

対象：添付された `notify_abnormality_to_plc_style_A(1).py` の39〜94行目。

接続部分の構造を抜粋・簡略化すると次のようになる。

```python
with sqlite3.connect(DB_PATH) as conn:
    # テーブル作成
    # INSERT OR IGNOREでpendingを登録
    ...

if cursor.rowcount == 0:
    return

# PLCへの異常通知処理
...

with conn:
    # 通知結果をUPDATE
    ...
```

1回目のwithを抜けた時点で通知履歴が確定する。既に登録済みならreturnする。新規の場合はPLC通信を実施し、2回目のwithで結果を確定する。接続は1回、書き込みトランザクションは通常2回である（テーブル作成DDLは別途確定される場合がある）。

この構造では、最初のwithでcloseされない性質を利用して同じconnを再使用している。PLC通信中に書き込みトランザクションを保持しない設計である。

### リスクが比較的小さい理由

- connとcursorは関数のローカル変数で、外部に返していない。
- NG条件を満たさない場合はDB接続自体を行わない。
- SELECTの未消費結果を保持する構造ではない。
- PLC通知前と通知後にトランザクションを確定している。
- 通常のPapermill運用ではNotebook実行ごとにカーネルが終了し、プロセス終了時にOSリソースが解放される。

### 残る注意点

重複通知時のreturnを含め、明示的closeは存在しない。関数終了直後の解放は保証されない。将来、同じプロセスで何度も呼び出す常駐方式に変更する場合は再評価する。

なお、pendingを送信前に確定するため、通信失敗や送信前の異常終了でも自動再送されない。これは重複通知を避けるための既存仕様であり、closingの有無とは別の問題である。

## 7. 接続が残ることを確認する実験

既存DBに影響しないよう、メモリDBを使用する。

```python
import sqlite3

with sqlite3.connect(":memory:") as conn:
    conn.execute("CREATE TABLE sample (value INTEGER)")
    conn.execute("INSERT INTO sample VALUES (100)")

print(conn.execute("SELECT * FROM sample").fetchall())
conn.close()
```

期待結果：`[(100,)]`。with終了後も接続が有効であることが分かる。

```python
from contextlib import closing

with closing(sqlite3.connect(":memory:")) as conn:
    with conn:
        conn.execute("CREATE TABLE sample (value INTEGER)")

try:
    conn.execute("SELECT * FROM sample")
except sqlite3.ProgrammingError as error:
    print(error)
```

期待結果：`Cannot operate on a closed database.`。意図的なエラーであり、closingによって接続が閉じられたことを確認できる。

## 8. 今後の運用方針

今回のモジュールは従来方式Aを採用する。既存アプリを一律に書き換える必要はない。ただし、次の場合はclosingまたはtry-finallyの採用を優先して検討する。

- 同一プロセスでDB接続を高頻度に繰り返す常駐アプリ。
- Notebookのセル直下で接続を作成する場合。
- DBファイルを直後に削除・置換する必要がある場合。
- 接続やカーソルを外部へ渡す場合（所有者とcloseの責任を明確にする）。
- メモリ、ハンドル数、ロックエラーが増加する場合。

実機運用時にはWindowsタスクマネージャーの詳細タブなどで対象プロセスのメモリやハンドル数の長期的な推移を確認する。増加が続く場合は原因を調査する。今回の評価は添付コードの静的確認と一般的なSQLiteの仕様に基づくもので、実機PLC通信、長時間稼働、実際のカーネル終了状況は未検証である。

## 9. まとめ

従来のwith文はトランザクションを管理する。closingは接続を管理する。closingを使用しないこと自体が直ちに不具合になるわけではないが、接続の解放時期が不明確になる。今回のような短い関数とNotebookの実行単位を利用する構成では従来方式を選択できるが、運用形態が変われば見直す。

## 参考資料

- [Python公式：sqlite3 — Connectionのコンテキストマネージャ](https://docs.python.org/ja/3/library/sqlite3.html#how-to-use-the-connection-context-manager)
- [Python公式：contextlib.closing](https://docs.python.org/ja/3/library/contextlib.html#contextlib.closing)
- [SQLite公式：Transaction](https://www.sqlite.org/lang_transaction.html)
