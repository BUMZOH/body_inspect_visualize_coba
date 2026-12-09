# SQLiteにおけるcommitの必要性とwith文によるトランザクション管理

## 1. はじめに

Pythonの標準ライブラリ `sqlite3` を使用したDB操作について、commitが必要な場合と不要な場合を整理する。

特に重要なのは、`with sqlite3.connect(DB_PATH) as conn:` を使用すると、開いているトランザクションのcommit・rollbackが自動化されることである。commitが不要になったのではなく、with文が代行している。

本資料では、特に断りがない限り、sqlite3の従来の標準トランザクション設定（Python 3.12以降では `autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL`、通常の `isolation_level`）を前提とする。

## 2. DB操作の基本命令

| 命令 | 役割 |
| --- | --- |
| `connect()` | DBへの接続を作成する |
| `execute()` | SQL命令を実行する |
| `commit()` | トランザクション内の変更を確定する |
| `rollback()` | 未確定の変更を取り消す |
| `close()` | DB接続を終了する |

トランザクションとは、複数のDB操作をひとまとまりとして扱う仕組みである。

```text
DB接続
  ↓
INSERT / UPDATE / DELETE（未確定の変更）
  ↓
commit()（変更を確定）
  ↓
close()（接続終了）
```

commit前でも同じ接続からは変更後のデータを参照できる。通常、別の接続からはcommitするまで未確定の変更は見えない。

## 3. commitが必要なSQL命令と不要なSQL命令

| SQL命令 | 内容 | 明示的なcommitの必要性（withなし） |
| --- | --- | --- |
| SELECT | データの取得 | 不要（読み出しのみの場合） |
| INSERT | データの追加 | 必要 |
| UPDATE | データの更新 | 必要 |
| DELETE | データの削除 | 必要 |
| REPLACE | データの置換 | 必要 |
| CREATE TABLE | テーブルの作成 | 原則不要（注） |
| DROP TABLE | テーブルの削除 | 原則不要（注） |
| ALTER TABLE | テーブル構造の変更 | 原則不要（注） |
| CREATE INDEX | インデックスの作成 | 原則不要（注） |
| DROP INDEX | インデックスの削除 | 原則不要（注） |

注：DDLは既存のトランザクションがなければ通常、SQL文の完了時に自動確定される。トランザクション内で実行した場合はcommitが必要である。

### 3.1 SELECT（読み出し）

```python
conn = sqlite3.connect(DB_PATH)
rows = conn.execute("SELECT * FROM sample").fetchall()
conn.close()
```

読み出しだけであれば確定する変更がないため、commitは不要である。ただし、既に開始されたトランザクションがある場合は、その終了管理が別途必要になる。

### 3.2 INSERT・UPDATE・DELETE（書き込み）

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("INSERT INTO sample VALUES (100)")
conn.commit()
conn.close()
```

UPDATEやDELETEも同様に、変更を確定するためにcommitが必要である。

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("UPDATE sample SET value = 200 WHERE value = 100")
conn.commit()
conn.close()
```

## 4. commitを忘れた場合

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("INSERT INTO sample VALUES (100)")
conn.close()
```

通常の設定では、未確定の変更は接続終了時に破棄される。100は保存されない。

**close()はcommit()の代わりにはならない。**

## 5. 複数のSQL命令をまとめてcommitする

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("INSERT INTO sample VALUES (100)")
conn.execute("INSERT INTO sample VALUES (200)")
conn.execute("INSERT INTO sample VALUES (300)")
conn.commit()
conn.close()
```

3件を1回のcommitで確定できる。SQL文ごとにcommitする必要はない。

まとめて確定することで、commitの回数を減らして処理負荷を抑えられるほか、異常時には未確定の変更をまとめてrollbackできる。ただし、トランザクションを長く維持すると他の接続の書き込みを妨げる場合がある。

## 6. with文によるcommit・rollbackの自動化

### 6.1 通常の書き方

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("INSERT INTO sample VALUES (100)")
conn.commit()
conn.close()
```

### 6.2 普段使用しているwith文

```python
with sqlite3.connect(DB_PATH) as conn:
    conn.execute("INSERT INTO sample VALUES (100)")
```

開いているトランザクションがある場合、withブロックを正常に抜けると自動commitされ、例外がブロックの外に伝わると自動rollbackされる。commit自体が失敗した場合もrollbackが試みられる。

```text
withブロック内でSQL実行
  ├─ 正常終了 → commit → 変更確定
  └─ 例外終了 → rollback → 変更取り消し
```

注意：with内部で例外を捕捉して正常終了した場合は、自動rollbackされるとは限らない。また、with文に入るだけで必ずトランザクションが開始されるわけではない。

### 6.3 with文はcloseを自動化しない

```python
with sqlite3.connect(DB_PATH) as conn:
    conn.execute("INSERT INTO sample VALUES (100)")

# この時点でもconnは使用可能
conn.close()
```

commit・rollbackとcloseは別の処理である。with文だけの場合、接続の解放はオブジェクト管理に依存する。上のcloseは正常終了時には有効だが、例外時には実行されない可能性がある。

例外時も確実にcloseするには、try-finallyまたはcontextlib.closingを使用する。

```python
from contextlib import closing

with closing(sqlite3.connect(DB_PATH)) as conn:
    with conn:
        conn.execute("INSERT INTO sample VALUES (100)")
```

外側は接続終了、内側はトランザクション終了を管理する。Python 3.13以降では、closeせずにConnectionが破棄されるとResourceWarningが発生する（通常の警告設定では非表示）。

## 7. CREATE TABLEなどが特殊な理由

| 分類 | 正式名称 | 代表的なSQL |
| --- | --- | --- |
| DQL | Data Query Language | SELECT |
| DML | Data Manipulation Language | INSERT、UPDATE、DELETE |
| DDL | Data Definition Language | CREATE、DROP、ALTER |
| TCL | Transaction Control Language | BEGIN、COMMIT、ROLLBACK |

従来のsqlite3設定では、DMLの実行時に必要に応じて暗黙的にトランザクションが開始される。一方、DDLのためにPythonが暗黙的にBEGINを実行することはない。

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("CREATE TABLE sample (value INTEGER)")
conn.close()
```

既存のトランザクションがなければ、テーブルは作成される。

一方、明示的にトランザクションを開始するとDDLもrollbackできる。

```python
conn = sqlite3.connect(DB_PATH)
conn.execute("BEGIN")
conn.execute("CREATE TABLE sample (value INTEGER)")
conn.rollback()
conn.close()
```

この例ではテーブル作成が取り消される。いずれもsampleテーブルが存在しない状態を前提とする。

### 7.1 autocommit設定による違い

Python 3.12以降では `sqlite3.connect()` に `autocommit` を指定できる。

- `LEGACY_TRANSACTION_CONTROL`：本資料の基本例の動作。
- `False`：トランザクションが常に開かれるよう管理される。DDLも変更確定にはcommitが必要。
- `True`：SQLiteの自動コミットモード。通常、各SQL文が個別に確定され、Pythonのcommit・rollbackやConnectionのwithによる終了処理は効果を持たない。明示的なSQLのBEGIN等を使用する場合は別途SQLで管理する。

Pythonのバージョンや接続設定によって動作が変わるため、SQLの種類だけでcommitの要否が決まるわけではない。

## 8. PLC異常通知プログラムでの実例

`notify_abnormality_to_plc_style_A.py` では、同じ接続を2回のwithブロックで使用している。以下は処理構造を示す抜粋であり、実行用の完全なコードではない。

```python
with sqlite3.connect(DB_PATH) as conn:
    # テーブル作成
    # INSERT OR IGNOREで通知履歴をpendingとして登録
    ...

# 1回目の自動commit完了

if cursor.rowcount == 0:
    return

# PLCへの異常通知処理
...

with conn:
    # UPDATEで通知結果をsentまたはuncertainに更新
    ...

# 2回目の自動commit完了
```

```text
DB接続（1回）
  ↓
通知履歴の登録（pending）
  ↓ 自動commit①
重複確認（登録済みならreturn）
  ↓
PLC通信（書き込みトランザクション外）
  ↓
通知結果の更新（sent / uncertain）
  ↓ 自動commit②
関数終了
```

PLCへの送信前に履歴を確定することで、送信後にプログラムが異常終了しても次回の重複通知を防止できる。また、PLC通信中に書き込みトランザクションを維持する必要がない。

ただし、履歴確定後、PLC送信前に異常終了すると通知が行われない可能性がある。今回の設計は重複通知防止を優先しており、未確定の送信結果を自動再送しない。pendingやuncertainは必要に応じて確認する。

DB接続とトランザクションは1対1ではない。1つの接続で複数のトランザクションを実行できる。なお、この従来方式では接続は明示的にcloseされていない。

## 9. 復習問題

以下は従来の標準設定を前提とする。

| 問題 | 答え |
| --- | --- |
| SELECTだけを実行した場合、commitは必要か | 不要 |
| INSERT後、commitせずcloseすると保存されるか | 保存されない |
| with内でDELETEした場合、明示的なcommitは必要か | 不要（正常終了時に自動commit） |
| INSERTを2回実行してcommitを1回行うと何件確定するか | 2件（両方成功した場合） |
| INSERT後に例外がwithの外へ伝わった場合、保存されるか | 保存されない（未確定なら自動rollback） |

## 10. まとめ

- SELECTだけなら変更確定のためのcommitは不要。
- INSERT・UPDATE・DELETEは通常、commitによる変更確定が必要。
- 複数のSQL命令を1回のcommitで確定できる。
- with文は開いているトランザクションのcommit・rollbackを自動化する。
- with文はDB接続のcloseを自動化しない。
- DDLやautocommit設定による例外にも注意する。

**commitが不要になったのではなく、with文がcommitを代行している。**

## 参考資料

- [Python公式ドキュメント：sqlite3](https://docs.python.org/ja/3/library/sqlite3.html)
- [SQLite公式ドキュメント：Transactions](https://www.sqlite.org/lang_transaction.html)

本資料は今回のチャットの学習内容を整理したものであり、実機PLC試験や各Pythonバージョンでの動作試験は実施していない。
