"""M9 Chất lượng - dùng đúng cấu trúc bảng kiem_tra_chat_luong trong schema MES."""
from __future__ import annotations

import pandas as pd

from db.database import fetch_one, query_df, execute
from services.common import now_str

ALERT_DEFECT_RATE_THRESHOLD_PCT = 5.0


def get_stations() -> list[str]:
    df = query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")
    return df["ma_tram"].dropna().astype(str).tolist() if not df.empty else []


def get_defect_codes(ma_tram: str | None = None) -> list[str]:
    if ma_tram:
        df = query_df(
            "SELECT ma_loi FROM ma_loi WHERE ma_tram_phat_sinh = ? ORDER BY ma_loi",
            (ma_tram,),
        )
    else:
        df = query_df("SELECT ma_loi FROM ma_loi ORDER BY ma_loi")
    return ["NONE"] + (df["ma_loi"].dropna().astype(str).tolist() if not df.empty else [])


def record_inspection(
    ma_lsx: str,
    ma_tram: str,
    so_mau: int,
    so_dat: int,
    ma_loi: str | None = None,
    so_luong_loi: int = 0,
    ma_nv_qc: str | None = None,
    ts: str | None = None,
) -> dict:
    lsx = str(ma_lsx).strip()
    tram = str(ma_tram).strip()
    sample = int(so_mau)
    good = int(so_dat)
    bad = int(so_luong_loi)
    code = None if ma_loi in (None, "", "NONE") else str(ma_loi).strip()
    timestamp = ts or now_str()

    if not fetch_one("SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?", (lsx,)):
        raise ValueError(f"Không tìm thấy lệnh sản xuất {lsx}.")
    if not fetch_one("SELECT ma_tram FROM tram WHERE ma_tram = ?", (tram,)):
        raise ValueError(f"Không tìm thấy trạm {tram}.")
    if sample <= 0:
        raise ValueError("Số mẫu phải lớn hơn 0.")
    if good < 0 or bad < 0 or good + bad > sample:
        raise ValueError("Số đạt/số lỗi không hợp lệ; tổng không được vượt số mẫu.")
    if bad > 0 and not code:
        raise ValueError("Vui lòng chọn mã lỗi khi số lỗi lớn hơn 0.")
    if code and not fetch_one("SELECT ma_loi FROM ma_loi WHERE ma_loi = ?", (code,)):
        raise ValueError(f"Mã lỗi {code} không tồn tại trong danh mục.")

    execute(
        """
        INSERT INTO kiem_tra_chat_luong
            (ma_lsx, ma_tram, thoi_diem, so_mau, so_dat,
             ma_loi, so_luong_loi, ket_luan, ma_nv_qc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lsx, tram, timestamp, sample, good, code, bad,
            "Đạt" if bad == 0 else "Không đạt", ma_nv_qc,
        ),
    )
    return {
        "ma_lsx": lsx, "ma_tram": tram, "thoi_diem": timestamp,
        "so_mau": sample, "so_dat": good, "ma_loi": code,
        "so_luong_loi": bad, "ma_nv_qc": ma_nv_qc,
    }


def defect_rate_by_station() -> pd.DataFrame:
    stations = get_stations()
    df = query_df(
        """
        SELECT ma_tram, SUM(so_mau) AS tong_mau,
               SUM(so_dat) AS tong_dat, SUM(so_luong_loi) AS tong_loi
        FROM kiem_tra_chat_luong
        GROUP BY ma_tram
        """
    )
    if df.empty:
        return pd.DataFrame([
            {"ma_tram": station, "tong_mau": 0, "tong_dat": 0,
             "tong_loi": 0, "ty_le_loi_pct": 0.0}
            for station in stations
        ])
    df["ty_le_loi_pct"] = (
        df["tong_loi"].fillna(0) / df["tong_mau"].replace(0, pd.NA) * 100
    ).fillna(0).round(2)
    return df.sort_values("ty_le_loi_pct", ascending=False).reset_index(drop=True)


def pareto_defects() -> pd.DataFrame:
    df = query_df(
        """
        SELECT ma_loi, SUM(so_luong_loi) AS so_luong_loi
        FROM kiem_tra_chat_luong
        WHERE so_luong_loi > 0 AND ma_loi IS NOT NULL
        GROUP BY ma_loi ORDER BY so_luong_loi DESC
        """
    )
    if df.empty:
        return pd.DataFrame(columns=["ma_loi", "so_luong_loi", "cumulative_pct"])
    total = float(df["so_luong_loi"].sum())
    df["cumulative_pct"] = (df["so_luong_loi"].cumsum() / total * 100).round(2) if total else 0
    return df


def quality_alerts() -> list[dict]:
    rates = defect_rate_by_station()
    alerts = []
    for _, row in rates.iterrows():
        rate = float(row["ty_le_loi_pct"] or 0)
        if rate > ALERT_DEFECT_RATE_THRESHOLD_PCT:
            alerts.append({
                "ma_tram": row["ma_tram"],
                "ty_le_loi_pct": rate,
                "message": (
                    f"Trạm {row['ma_tram']} có tỷ lệ lỗi {rate:.2f}% "
                    f"(vượt ngưỡng {ALERT_DEFECT_RATE_THRESHOLD_PCT:.2f}%)."
                ),
            })
    return alerts
