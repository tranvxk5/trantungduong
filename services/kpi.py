
"""M7 Báo cáo KPI và xuất báo cáo về ERP."""
import os
import pandas as pd

from db.database import query_df
from services.common import minutes_between
from services import planning as P


def order_results():
    """
    Mỗi lệnh đã hoàn thành:
    thời điểm bắt đầu T1, kết thúc T5, lead time và tình trạng giao hàng.
    """
    df = query_df(
        """
        SELECT
            l.ma_lsx,
            l.ma_dh,
            l.ma_san_pham,
            sp.ten_san_pham,
            l.so_luong_ke_hoach,
            l.so_luong_dat,
            l.so_luong_loi,
            l.trang_thai,
            d.ngay_dat,
            d.ngay_giao,

            (
                SELECT n.thoi_diem_bat_dau
                FROM nhat_ky_cong_doan n
                JOIN quy_trinh q
                    ON q.ma_san_pham = l.ma_san_pham
                   AND q.ma_tram = n.ma_tram
                WHERE n.ma_lsx = l.ma_lsx
                ORDER BY q.thu_tu ASC
                LIMIT 1
            ) AS thoi_diem_bat_dau,

            (
                SELECT n.thoi_diem_ket_thuc
                FROM nhat_ky_cong_doan n
                JOIN quy_trinh q
                    ON q.ma_san_pham = l.ma_san_pham
                   AND q.ma_tram = n.ma_tram
                WHERE n.ma_lsx = l.ma_lsx
                  AND n.thoi_diem_ket_thuc IS NOT NULL
                ORDER BY q.thu_tu DESC
                LIMIT 1
            ) AS thoi_diem_ket_thuc

        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        JOIN san_pham sp ON sp.ma_san_pham = l.ma_san_pham
        WHERE l.trang_thai IN (?, ?)
        ORDER BY l.ma_lsx
        """,
        (P.HOAN_THANH, P.DA_DONG),
    )

    if df.empty:
        df["lead_time_phut"] = pd.Series(dtype=float)
        df["giao_dung_han"] = pd.Series(dtype=bool)
        df["ket_qua_giao_hang"] = pd.Series(dtype=str)
        return df

    lead_times = []
    on_times = []

    for _, row in df.iterrows():
        start = row["thoi_diem_bat_dau"]
        finish = row["thoi_diem_ket_thuc"]

        if pd.notna(start) and pd.notna(finish):
            lead_times.append(round(minutes_between(start, finish), 2))
            on_times.append(str(finish)[:10] <= str(row["ngay_giao"])[:10])
        else:
            lead_times.append(None)
            on_times.append(False)

    df["lead_time_phut"] = lead_times
    df["giao_dung_han"] = on_times
    df["ket_qua_giao_hang"] = [
        "Đúng hạn" if value else "Trễ hạn"
        for value in on_times
    ]

    return df


def kpi_summary():
    """Tổng hợp chỉ số KPI cho dashboard."""
    production = query_df(
        """
        SELECT
            COALESCE(SUM(so_luong_dat), 0) AS thanh_pham_dat,
            COALESCE(SUM(so_luong_loi), 0) AS san_pham_loi
        FROM lenh_san_xuat
        """
    )

    good = int(production.iloc[0]["thanh_pham_dat"])
    bad = int(production.iloc[0]["san_pham_loi"])
    total = good + bad

    defect_rate = bad / total if total > 0 else 0.0

    statuses = query_df(
        """
        SELECT trang_thai, COUNT(*) AS so_luong
        FROM lenh_san_xuat
        GROUP BY trang_thai
        """
    )

    status_dict = {
        row["trang_thai"]: int(row["so_luong"])
        for _, row in statuses.iterrows()
    }

    results = order_results()

    if not results.empty:
        completed = results.dropna(subset=["lead_time_phut"])
        lead_time = (
            float(completed["lead_time_phut"].mean())
            if not completed.empty else 0.0
        )

        on_time_rate = (
            float(results["giao_dung_han"].mean())
            if len(results) > 0 else 0.0
        )

        on_time_count = int(results["giao_dung_han"].sum())
        completed_count = len(results)
    else:
        lead_time = 0.0
        on_time_rate = 0.0
        on_time_count = 0
        completed_count = 0

    return {
        "thanh_pham_dat": good,
        "san_pham_loi": bad,
        "ty_le_loi": defect_rate,
        "giao_dung_han": on_time_count,
        "tong_lenh_hoan_thanh": completed_count,
        "ty_le_giao_dung_han": on_time_rate,
        "lead_time_tb_phut": lead_time,
        "lenh_theo_trang_thai": status_dict,
    }


def export_erp_report(path):
    """
    Xuất báo cáo sản xuất và tiêu hao vật tư sang CSV UTF-8 BOM.
    Mỗi dòng tương ứng một lệnh - một lô vật tư đã xuất.
    """
    if not path:
        raise ValueError("Bạn chưa cung cấp đường dẫn lưu báo cáo")

    df = query_df(
        """
        SELECT
            l.ma_lsx,
            l.ma_dh,
            l.ma_san_pham,
            sp.ten_san_pham,
            l.so_luong_ke_hoach,
            l.so_luong_dat,
            l.so_luong_loi,
            l.trang_thai,
            d.ngay_dat,
            d.ngay_giao,

            g.ma_lo,
            lv.ma_vat_tu,
            vt.ten_vat_tu,
            g.so_luong AS so_luong_vat_tu_xuat,
            g.thoi_diem AS thoi_diem_xuat

        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        JOIN san_pham sp ON sp.ma_san_pham = l.ma_san_pham

        LEFT JOIN giao_dich_kho g
            ON g.ma_lsx = l.ma_lsx
           AND g.loai = 'xuất'

        LEFT JOIN lo_vat_tu lv ON lv.ma_lo = g.ma_lo
        LEFT JOIN vat_tu vt ON vt.ma_vat_tu = lv.ma_vat_tu

        ORDER BY l.ma_lsx, g.thoi_diem, g.ma_lo
        """
    )

    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)

    df.to_csv(path, index=False, encoding="utf-8-sig")

    return path
