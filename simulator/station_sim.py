"""Mô phỏng các lệnh đã phát qua quy trình công nghệ trong SQLite MES."""
import random
from datetime import timedelta

from db.database import fetch_one, query_df
from services import equipment as E, execution as X, planning as P, quality as Qy
from services.common import to_dt, to_str

DEFECT_PROB = {"T1": 0.01, "T2": 0.03, "T3": 0.02, "T4": 0.02, "T5": 0.01}
BREAKDOWN_PROB = 0.25
STOP_CAUSES = ["D-01", "D-02", "D-03", "D-04"]


def station_free_at(ma_tram):
    row = fetch_one(
        "SELECT MAX(thoi_diem_ket_thuc) AS t FROM nhat_ky_cong_doan WHERE ma_tram = ?",
        (ma_tram,),
    )
    return to_dt(row["t"]) if row and row["t"] else None


def simulate_order(ma_lsx, start_ts, seed=None):
    """Chạy một lệnh qua các trạm theo quy trình đã khai báo."""
    rnd = random.Random(seed)
    order = fetch_one("SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if order is None:
        raise ValueError(f"Không tìm thấy lệnh {ma_lsx}.")
    if order["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(f"Lệnh {ma_lsx} chưa được phát lệnh.")

    route_df = P.get_routing(order["ma_san_pham"])
    if route_df.empty:
        raise ValueError(f"Sản phẩm {order['ma_san_pham']} chưa có quy trình.")
    route = route_df.set_index("ma_tram")
    current_time = to_dt(start_ts)
    events = []

    while True:
        station = X.next_station(ma_lsx)
        if station is None:
            break
        if station not in route.index:
            raise ValueError(f"Trạm {station} không có thời gian chuẩn trong quy trình.")

        free = station_free_at(station)
        start = max(current_time, free) if free else current_time
        quantity = X.input_quantity(ma_lsx, station)
        if quantity <= 0:
            raise ValueError(f"Lệnh {ma_lsx} không có sản lượng đầu vào tại trạm {station}.")

        log_id = X.start_operation(ma_lsx, station, to_str(start))

        standard = float(route.loc[station, "thoi_gian_chuan_phut"])
        setup = float(route.loc[station, "thoi_gian_chuan_bi_phut"] or 0)
        duration = setup + quantity * standard * rnd.uniform(1.0, 1.12)

        # Chỉ ghi dừng máy khi có cả thiết bị và nguyên nhân hợp lệ trong CSDL.
        if rnd.random() < BREAKDOWN_PROB:
            equipment = fetch_one(
                "SELECT ma_tb FROM thiet_bi WHERE ma_tram = ? ORDER BY ma_tb LIMIT 1",
                (station,),
            )
            valid_causes = query_df(
                "SELECT ma_nguyen_nhan FROM nguyen_nhan_dung WHERE ma_nguyen_nhan IN (?, ?, ?, ?)",
                tuple(STOP_CAUSES),
            )
            if equipment and not valid_causes.empty:
                stop_minutes = rnd.randint(10, 40)
                stop_start = start + timedelta(minutes=rnd.uniform(0, duration))
                stop_end = stop_start + timedelta(minutes=stop_minutes)
                cause = rnd.choice(valid_causes["ma_nguyen_nhan"].tolist())
                E.record_downtime(
                    equipment["ma_tb"], to_str(stop_start), to_str(stop_end),
                    cause, ma_lsx,
                )
                duration += stop_minutes
                events.append({
                    "ma_tram": station, "su_kien": "Dừng máy",
                    "so_phut_dung": stop_minutes,
                })

        defect_probability = DEFECT_PROB.get(station, 0.01)
        bad = sum(1 for _ in range(quantity) if rnd.random() < defect_probability)
        good = quantity - bad
        end = (start + timedelta(minutes=duration)).replace(microsecond=0)
        X.finish_operation(log_id, good, bad, to_str(end))

        if bad > 0:
            codes = query_df(
                "SELECT ma_loi FROM ma_loi WHERE ma_tram_phat_sinh = ? ORDER BY ma_loi",
                (station,),
            )
            if not codes.empty:
                Qy.record_inspection(
                    ma_lsx, station, quantity, good,
                    str(rnd.choice(codes["ma_loi"].tolist())),
                    bad, ts=to_str(end),
                )
            else:
                events.append({
                    "ma_tram": station,
                    "su_kien": "Không ghi QC",
                    "ghi_chu": "Chưa khai báo mã lỗi cho trạm này trong bảng ma_loi.",
                })

        events.append({
            "ma_tram": station, "su_kien": "Hoàn tất công đoạn",
            "so_luong_vao": quantity, "so_dat": good, "so_loi": bad,
            "bat_dau": to_str(start), "ket_thuc": to_str(end),
        })
        current_time = end

    return events


def simulate_released(start_ts, seed=None):
    """Mô phỏng tất cả lệnh Đã phát lệnh theo thứ tự ưu tiên."""
    orders = query_df(
        """
        SELECT ma_lsx FROM lenh_san_xuat
        WHERE trang_thai = ?
        ORDER BY COALESCE(uu_tien, 999999), ma_lsx
        """,
        (P.DA_PHAT_LENH,),
    )["ma_lsx"].tolist()

    results = {}
    for index, ma_lsx in enumerate(orders):
        results[ma_lsx] = simulate_order(
            ma_lsx, start_ts,
            None if seed is None else int(seed) + index,
        )
    return results
