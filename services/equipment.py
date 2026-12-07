
"""M6 Thiết bị, dừng máy và OEE."""
import pandas as pd

from db.database import execute, fetch_one, query_df
from services.common import minutes_between, to_dt


def record_downtime(
    ma_tb,
    bat_dau,
    ket_thuc,
    ma_nguyen_nhan,
    ma_lsx=None,
    ghi_chu=None,
):
    """Ghi nhận thời gian dừng máy."""
    if not ma_tb or not ma_nguyen_nhan:
        raise ValueError("Phải chọn thiết bị và nguyên nhân dừng máy")

    duration = minutes_between(bat_dau, ket_thuc)
    if duration <= 0:
        raise ValueError("Thời điểm kết thúc phải sau thời điểm bắt đầu")

    equipment = fetch_one(
        "SELECT ma_tb FROM thiet_bi WHERE ma_tb = ?",
        (ma_tb,),
    )
    if not equipment:
        raise ValueError(f"Không tìm thấy thiết bị {ma_tb}")

    reason = fetch_one(
        "SELECT ma_nguyen_nhan FROM nguyen_nhan_dung WHERE ma_nguyen_nhan = ?",
        (ma_nguyen_nhan,),
    )
    if not reason:
        raise ValueError(f"Không tìm thấy nguyên nhân {ma_nguyen_nhan}")

    if ma_lsx:
        order = fetch_one(
            "SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?",
            (ma_lsx,),
        )
        if not order:
            raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    return execute(
        """
        INSERT INTO dung_may
            (ma_tb, ma_lsx, thoi_diem_bat_dau,
             thoi_diem_ket_thuc, ma_nguyen_nhan, ghi_chu)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            ma_tb,
            ma_lsx,
            str(bat_dau),
            str(ket_thuc),
            ma_nguyen_nhan,
            ghi_chu,
        ),
    )


def downtime_summary():
    """Tổng hợp số lần và số phút dừng theo trạm, nguyên nhân."""
    df = query_df(
        """
        SELECT
            tb.ma_tram,
            tr.ten_tram,
            d.ma_nguyen_nhan,
            n.ten AS ten_nguyen_nhan,
            n.nhom,
            n.anh_huong_oee,
            COUNT(d.id) AS so_lan_dung,
            SUM(
                (julianday(d.thoi_diem_ket_thuc)
                 - julianday(d.thoi_diem_bat_dau)) * 1440
            ) AS tong_phut_dung
        FROM dung_may d
        JOIN thiet_bi tb ON tb.ma_tb = d.ma_tb
        JOIN tram tr ON tr.ma_tram = tb.ma_tram
        JOIN nguyen_nhan_dung n
            ON n.ma_nguyen_nhan = d.ma_nguyen_nhan
        GROUP BY
            tb.ma_tram, tr.ten_tram,
            d.ma_nguyen_nhan, n.ten,
            n.nhom, n.anh_huong_oee
        ORDER BY tong_phut_dung DESC
        """
    )

    if not df.empty:
        df["tong_phut_dung"] = df["tong_phut_dung"].fillna(0).round(2)

    return df


def _overlap(a0, a1, b0, b1):
    """Số phút giao nhau giữa hai khoảng thời gian."""
    s = max(to_dt(a0), to_dt(b0))
    e = min(to_dt(a1), to_dt(b1))
    return max(0.0, (e - s).total_seconds() / 60)


def _is_planned(group):
    """Nhận diện nguyên nhân dừng có kế hoạch."""
    value = str(group or "").strip().lower()
    return value in ("kế hoạch", "ke hoach", "planned", "plan")


def _affects_availability(value):
    """Nhận diện nguyên nhân dừng ảnh hưởng đến Availability."""
    value = str(value or "").strip().lower()

    if value in ("", "không", "khong", "no", "false", "0"):
        return False

    if "không ảnh hưởng" in value or "khong anh huong" in value:
        return False

    return (
        value in ("có", "co", "yes", "true", "1", "khả dụng")
        or "khả dụng" in value
        or "kha dung" in value
    )


def calc_oee(ma_tram, tu, den):
    """
    OEE = Availability x Performance x Quality.

    Thời gian kế hoạch = thời gian khoảng đo - dừng có kế hoạch.
    Availability = thời gian chạy / thời gian kế hoạch.
    Performance = thời gian chuẩn / thời gian chạy.
    Quality = số đạt / (số đạt + số lỗi).
    """
    start = to_dt(tu)
    end = to_dt(den)

    if end <= start:
        raise ValueError("Thời điểm kết thúc phải sau thời điểm bắt đầu")

    station = fetch_one(
        "SELECT ma_tram, ten_tram FROM tram WHERE ma_tram = ?",
        (ma_tram,),
    )
    if not station:
        raise ValueError(f"Không tìm thấy trạm {ma_tram}")

    total_minutes = (end - start).total_seconds() / 60

    # Lấy các lần dừng máy có giao với khoảng tính OEE.
    stops = query_df(
        """
        SELECT
            d.thoi_diem_bat_dau,
            d.thoi_diem_ket_thuc,
            n.nhom,
            n.anh_huong_oee
        FROM dung_may d
        JOIN thiet_bi tb ON tb.ma_tb = d.ma_tb
        JOIN nguyen_nhan_dung n
            ON n.ma_nguyen_nhan = d.ma_nguyen_nhan
        WHERE tb.ma_tram = ?
          AND d.thoi_diem_bat_dau < ?
          AND d.thoi_diem_ket_thuc > ?
        """,
        (ma_tram, str(den), str(tu)),
    )

    planned_stop = 0.0
    availability_stop = 0.0

    for _, row in stops.iterrows():
        overlap = _overlap(
            row["thoi_diem_bat_dau"],
            row["thoi_diem_ket_thuc"],
            tu,
            den,
        )

        if _is_planned(row["nhom"]):
            planned_stop += overlap
        elif _affects_availability(row["anh_huong_oee"]):
            availability_stop += overlap

    planned_time = max(0.0, total_minutes - planned_stop)
    run_time = max(0.0, planned_time - availability_stop)

    # Nhật ký công đoạn kết thúc trong khoảng tính OEE.
    operations = query_df(
        """
        SELECT
            n.so_luong_dat,
            n.so_luong_loi,
            q.thoi_gian_chuan_phut,
            l.ma_san_pham
        FROM nhat_ky_cong_doan n
        JOIN lenh_san_xuat l ON l.ma_lsx = n.ma_lsx
        JOIN quy_trinh q
            ON q.ma_san_pham = l.ma_san_pham
           AND q.ma_tram = n.ma_tram
        WHERE n.ma_tram = ?
          AND n.thoi_diem_ket_thuc IS NOT NULL
          AND n.thoi_diem_bat_dau < ?
          AND n.thoi_diem_ket_thuc > ?
        """,
        (ma_tram, str(den), str(tu)),
    )

    good = 0.0
    bad = 0.0
    ideal_time = 0.0

    for _, row in operations.iterrows():
        qty_good = float(row["so_luong_dat"] or 0)
        qty_bad = float(row["so_luong_loi"] or 0)
        qty_total = qty_good + qty_bad

        good += qty_good
        bad += qty_bad
        ideal_time += qty_total * float(row["thoi_gian_chuan_phut"])

    total_output = good + bad

    availability = (
        run_time / planned_time if planned_time > 0 else 0.0
    )
    performance = (
        ideal_time / run_time if run_time > 0 else 0.0
    )
    quality = (
        good / total_output if total_output > 0 else 0.0
    )

    oee = availability * performance * quality

    return {
        "ma_tram": ma_tram,
        "ten_tram": station["ten_tram"],
        "thoi_gian_ke_hoach_phut": round(planned_time, 2),
        "thoi_gian_dung_ke_hoach_phut": round(planned_stop, 2),
        "thoi_gian_dung_kha_dung_phut": round(availability_stop, 2),
        "thoi_gian_chay_phut": round(run_time, 2),
        "san_luong_dat": int(good),
        "san_luong_loi": int(bad),
        "A": round(availability, 4),
        "P": round(performance, 4),
        "Q": round(quality, 4),
        "OEE": round(oee, 4),
    }


def oee_all(tu, den):
    """Tính OEE cho toàn bộ trạm theo thứ tự dây chuyền."""
    stations = query_df(
        "SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
    )["ma_tram"].tolist()

    return pd.DataFrame([
        calc_oee(station, tu, den)
        for station in stations
    ])


def production_window():
    """Khoảng thời gian từ công đoạn đầu bắt đầu đến công đoạn cuối kết thúc."""
    r = query_df(
        """
        SELECT
            MIN(thoi_diem_bat_dau) AS a,
            MAX(thoi_diem_ket_thuc) AS b
        FROM nhat_ky_cong_doan
        WHERE thoi_diem_ket_thuc IS NOT NULL
        """
    )

    if r.empty or pd.isna(r.iloc[0]["a"]) or pd.isna(r.iloc[0]["b"]):
        return None, None

    return r.iloc[0]["a"], r.iloc[0]["b"]
