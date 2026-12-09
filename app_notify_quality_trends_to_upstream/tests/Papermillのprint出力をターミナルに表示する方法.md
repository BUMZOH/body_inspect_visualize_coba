# Papermillのprint出力をターミナルに表示する方法

## 1. 目的

`create_realtime_report.py` からPapermillを利用してJupyter Notebookを実行している。
Notebookから呼び出す `notify_abnormality_to_plc.py` の `print()` 出力を、リアルタイムレポートを起動したPythonのターミナルで確認できるようにする。

これにより、DBを開かなくてもPLCへの異常通知結果を確認でき、不具合調査も容易になる。

## 2. print出力の仕組み

通常、Notebook内やそこから呼び出されたモジュールの `print()` はNotebookのセル出力として記録される。Papermillの既定設定では、その出力はターミナルに逐次表示されない。

```text
create_realtime_report.py
    │ Papermillで実行
    ▼
body_insp_measurement_trend.ipynb
    │ 関数呼び出し
    ▼
notify_abnormality_to_plc.py
    │ print()
    ▼
Notebookのセル出力
    │ log_output=True
    ▼
Pythonのlogging → ターミナル
```

## 3. 修正内容

修正対象は `create_realtime_report.py` のみ。Notebookおよび異常通知モジュールの変更は不要。

### 3.1 loggingのインポート

プログラム先頭のimport部分に追加する。

```python
import logging
```

### 3.2 ログレベルの設定

`main()` の先頭に追加する。

```python
def main():
    # Papermillのログをターミナルに表示するため、ログレベルをINFOに設定する
    logging.basicConfig(level=logging.INFO)

    print(f"実行環境 = {sys.executable}")
```

`logging.basicConfig()` はPythonのルートロガーの基本設定を行う。通常の未設定状態では、INFO以上のログを標準エラー出力（通常はターミナル）に表示する。

| ログレベル | 数値 | 意味 | INFO設定時 |
| --- | ---: | --- | --- |
| DEBUG | 10 | デバッグ情報 | 非表示 |
| INFO | 20 | 通常の動作情報 | 表示 |
| WARNING | 30 | 警告 | 表示 |
| ERROR | 40 | エラー | 表示 |
| CRITICAL | 50 | 重大なエラー | 表示 |

この設定はPapermill専用ではないため、他のモジュールのログも表示される場合がある。既にルートロガーにハンドラが設定されている場合、通常の `basicConfig()` は設定を変更しない。

### 3.3 Papermillの出力設定

修正前：

```python
pm.execute_notebook(
    NOTEBOOK_PATH,
    OUTPUT_NOTEBOOK_PATH,
    cwd=str(BASE_DIR),
    parameters={
        "STD_DATETIME": std_datetime,
        "ENABLE_PLC_NOTIFICATION": enable_plc_notification,
    },
)
```

修正後：

```python
pm.execute_notebook(
    NOTEBOOK_PATH,
    OUTPUT_NOTEBOOK_PATH,
    cwd=str(BASE_DIR),
    parameters={
        "STD_DATETIME": std_datetime,
        "ENABLE_PLC_NOTIFICATION": enable_plc_notification,
    },
    log_output=True,
)
```

`log_output=True` により、Notebookの出力をPapermillのログにも出力する。INFOレベルの表示設定と組み合わせることで、Notebook内のprint出力をターミナルで確認できる。

## 4. 実機動作確認（2026-12-09）

異常通知モジュールには既に次のprint文がある。

```python
print(f"PLC異常通知: {key} / {device} / {response}")
```

実際にターミナルに表示されたログ（抜粋）：

```text
INFO:papermill:PLC異常通知: (421, 'bottom_thickness', '299626-0010', 615, '2026-12-03') / LR1203 / OK
INFO:papermill:PLC異常通知: (428, 'inner_diameter', '299526-3530', 614, '2026-12-08') / LR1404 / OK
```

| 確認項目 | 結果 |
| --- | --- |
| Notebook実行 | 正常終了（10セル） |
| モジュール内のprint出力 | ターミナルに表示 |
| PLCへの異常通知 | 2件ともOK応答 |
| HTML生成・置き換え | 正常 |
| 一時Notebookの削除 | 正常 |

実際のランプ・ブザーの作動は、このログだけでは確認できない。

## 5. 表示された警告について

### 5.1 IPKernelApp

`Kernel is running over TCP without encryption.`

JupyterカーネルとのTCP通信が暗号化されていないという警告。同一PC内のループバック通信に限定されていればリスクは比較的小さいが、今回のログだけでは接続先や公開範囲は確認できない。

### 5.2 NbConvertApp

`Alternative text is missing on 5 image(s).`

5枚の画像に代替テキストがないというアクセシビリティ上の警告。今回のHTML生成は正常に完了している。

## 6. 注意点

- PLC通知だけでなく、Notebookの他のテキスト出力やセルの実行情報も表示されるため、ログ量が増える。
- Notebookのセル出力にもprint内容は残る。HTML変換時の設定によってはHTMLにも表示される。
- 今回の変更はログ表示の追加であり、異常判定・通知・重複防止の仕様は変更しない。

## 7. まとめ

PapermillでNotebookを実行するアプリでは、以下の組み合わせで内部のprint出力をターミナルから確認できる。

```python
import logging

logging.basicConfig(level=logging.INFO)
```

```python
pm.execute_notebook(
    NOTEBOOK_PATH,
    OUTPUT_NOTEBOOK_PATH,
    log_output=True,
)
```

今後、Papermillを利用したアプリの動作確認やデバッグにも活用できる。
