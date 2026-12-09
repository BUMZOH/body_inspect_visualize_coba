"""測定データの連続NGを検出し、PLCへ異常通知する。"""
import sqlite3
from pathlib import Path
from datetime import datetime

# 独自モジュール
from common_lib_mw import kv_com


# ================================================
# Settings
# ================================================
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "plc_notification.db"

PLC_IP = "192.168.8.104"    # 異常通知専用PLCのIPアドレスを設定する

# 検査項目・検査機番号に対応する通知先デバイス
PLC_DEVICES = {
    "total_length":     {412: "LR1000", 413: "LR1001", 416: "LR1002", 421: "LR1003", 428: "LR1004"},
    "thickness":        {412: "LR1100", 413: "LR1101", 416: "LR1102", 421: "LR1103", 428: "LR1104"},
    "bottom_thickness": {412: "LR1200", 413: "LR1201", 416: "LR1202", 421: "LR1203", 428: "LR1204"},
    "depth_phi071":     {412: "LR1300", 413: "LR1301", 416: "LR1302", 421: "LR1303", 428: "LR1304"},
    "inner_diameter":   {412: "LR1400", 413: "LR1401", 416: "LR1402", 421: "LR1403", 428: "LR1404"},
}

NG_THRESHOLD = 10    # 異常検知条件(連続NG発生回数)


def has_consecutive_ng(df):
    count = 0
    for judgment in df.sort_values("measured_at")["judgment"].fillna(""):
        count = count + 1 if judgment == "NG" else 0
        if count >= NG_THRESHOLD:
            return True
    return False


def notify_abnormality_to_plc(df):
    if df.empty or not has_consecutive_ng(df):
        return
    if not PLC_IP:
        print("異常通知: PLCのIPアドレスが未設定です")
        return

    row = df.iloc[0]    # DataFrameの先頭行（1行目）を取得

    key = (
        int(row["insp_machine_no"]),
        str(row["inspection_item"]),
        str(row["part_no"]),
        int(row["proc_machine_no"]),
        str(row["process_date"]),
    )

    # 検査項目と検査機番号からPLCの通知先デバイスを取得する（未登録の場合はNone）
    # key[1]=検査項目（inspection_item）/ key[0]=検査機番号（insp_machine_no）
    device = PLC_DEVICES.get(key[1], {}).get(key[0])
    if device is None:
        print(f"異常通知: デバイス未設定 / {key[:2]}")
        return

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        # テーブル作成（初回のみ）
        conn.execute("""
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
            )
        """)

        # 異常検出履歴の登録（statusは初期値の'pending'を格納）
        cursor = conn.execute("""
            INSERT OR IGNORE INTO notification_history
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """, (*key, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    
    # 異常検出履歴が登録済みの場合は、重複通知を防ぐため関数を終了する
    if cursor.rowcount == 0:
        return

    # 送信前に記録を確定し、応答消失時にも自動再送しない。
    try:
        response = kv_com.write_device_b(PLC_IP, device, 1)
        status = "sent" if response == "OK" else "uncertain"
        print(f"PLC異常通知: {key} / {device} / {response}")
    except Exception as error:
        status = "uncertain"
        print(f"PLC異常通知失敗（要確認）: {key} / {device} / {error}")
    
    # 異常検出履歴のステータスをPLCへの通知結果（sentまたはuncertain）に更新する
    with conn:
        conn.execute("""
            UPDATE notification_history SET status = ?
            WHERE insp_machine_no = ? AND inspection_item = ?
              AND part_no = ? AND proc_machine_no = ? AND process_date = ?
        """, (status, *key))
