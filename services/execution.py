"""M3 Thực thi, WIP và truy xuất nguồn gốc - sử dụng SQLite của MES."""
from __future__ import annotations

from typing import Any, Optional

import pandas as pd

from db.database import fetch_one, query_df, transaction
from services import planning as P
from services.common import now_str


def _order(ma_lsx: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?", (str(ma_lsx).strip(),))
    if row is None:
        raise ValueError(f"Không tìm thấy lệnh sản xuất: {ma_lsx}")
    return row


def stations_in_order(ma_lsx: str) -> list[str]:
    order = _order(ma_lsx)
    rows = query_df(
        "SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
        (order["ma_san_pham"],),
    )
    if rows.empty:
        raise ValueError(f"Sản phẩm {order['ma_san_pham']} chưa khai báo quy trình sản xuất.")
    return rows["ma_tram"].astype(str).tolist()


def _operation_rows(ma_lsx: str) -> pd.DataFrame:
    return query_df(
        """
        SELECT id, ma_tram, thoi_diem_bat_dau, thoi_diem_ket_thuc,
               so_luong_dat, so_luong_loi
        FROM nhat_ky_cong_doan
        WHERE ma_lsx = ?
        ORDER BY id
        """,
        (str(ma_lsx).strip(),),
    )


def next_station(ma_lsx: str) -> Optional[str]:
    """Trả về trạm đầu tiên chưa hoàn tất; trả None khi lệnh đã xong."""
    order = _order(ma_lsx)
    if order["trang_thai"] in (P.HOAN_THANH, P.DA_DONG, P.DA_HUY):
        return None

    route = stations_in_order(ma_lsx)
    logs = _operation_rows(ma_lsx)

    # Nếu có công đoạn đang mở, trả lại đúng trạm đó để người dùng tiếp tục.
    if not logs.empty:
        active = logs[logs["thoi_diem_ket_thuc"].isna()]
        if not active.empty:
            return str(active.iloc[-1]["ma_tram"])

    completed = set(
        logs.loc[logs["thoi_diem_ket_thuc"].notna(), "ma_tram"].astype(str).tolist()
    )
    for station in route:
        if station not in completed:
            return station
    return None


def input_quantity(ma_lsx: str, ma_tram: Optional[str] = None) -> int:
    """Số lượng vào trạm: kế hoạch ở trạm đầu, số đạt ở trạm trước ở các trạm sau."""
    order = _order(ma_lsx)
    route = stations_in_order(ma_lsx)
    station = ma_tram or next_station(ma_lsx)
    if station is None:
        return 0
    if station not in route:
        raise ValueError(f"Trạm {station} không thuộc quy trình của lệnh {ma_lsx}.")

    idx = route.index(station)
    if idx == 0:
        return int(order["so_luong_ke_hoach"])

    previous = route[idx - 1]
    row = fetch_one(
        """
        SELECT so_luong_dat
        FROM nhat_ky_cong_doan
        WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NOT NULL
        ORDER BY id DESC LIMIT 1
        """,
        (str(ma_lsx).strip(), previous),
    )
    return int((row or {}).get("so_luong_dat") or 0)


def active_operation(ma_lsx: str) -> Optional[dict[str, Any]]:
    """Lấy công đoạn đang mở của lệnh, nếu có."""
    return fetch_one(
        """
        SELECT id, ma_lsx, ma_tram, ma_nv, ma_lo_vat_tu,
               thoi_diem_bat_dau, thoi_diem_ket_thuc
        FROM nhat_ky_cong_doan
        WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NULL
        ORDER BY id DESC LIMIT 1
        """,
        (str(ma_lsx).strip(),),
    )


def _issue_materials(conn, order: dict[str, Any], quantity: int, ts: str) -> Optional[str]:
    """Xuất vật tư theo FIFO tại công đoạn đầu; trả về mã lô đầu tiên đã xuất."""
    bom_rows = conn.execute(
        """
        SELECT ma_vat_tu, dinh_muc, COALESCE(ty_le_hao_hut_pct, 0) AS hao_hut
        FROM bom WHERE ma_san_pham = ?
        """,
        (order["ma_san_pham"],),
    ).fetchall()

    first_lot = None
    for bom in bom_rows:
        required = float(bom["dinh_muc"]) * (1 + float(bom["hao_hut"]) / 100.0) * quantity
        lots = conn.execute(
            """
            SELECT ma_lo, so_luong_con
            FROM lo_vat_tu
            WHERE ma_vat_tu = ? AND so_luong_con > 0
            ORDER BY ngay_nhap, ma_lo
            """,
            (bom["ma_vat_tu"],),
        ).fetchall()
        available = sum(float(lot["so_luong_con"]) for lot in lots)
        if available + 1e-9 < required:
            raise ValueError(
                f"Không đủ vật tư {bom['ma_vat_tu']}: cần {required:.3f}, tồn {available:.3f}."
            )

        remaining = required
        for lot in lots:
            if remaining <= 1e-9:
                break
            take = min(remaining, float(lot["so_luong_con"]))
            conn.execute(
                "UPDATE lo_vat_tu SET so_luong_con = so_luong_con - ? WHERE ma_lo = ?",
                (take, lot["ma_lo"]),
            )
            conn.execute(
                """
                INSERT INTO giao_dich_kho (ma_lo, loai, so_luong, ma_lsx, thoi_diem)
                VALUES (?, 'xuất', ?, ?, ?)
                """,
                (lot["ma_lo"], take, order["ma_lsx"], ts),
            )
            if first_lot is None:
                first_lot = str(lot["ma_lo"])
            remaining -= take
    return first_lot


def start_operation(
    ma_lsx: str,
    ma_tram: Optional[str] = None,
    ts: Optional[str] = None,
    ma_nv: Optional[str] = None,
) -> int:
    """Bắt đầu công đoạn và trả về id nhật ký; tương thích với bộ mô phỏng."""
    oid = str(ma_lsx).strip()
    timestamp = ts or now_str()

    with transaction() as conn:
        row = conn.execute("SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?", (oid,)).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy lệnh sản xuất: {oid}")
        order = dict(row)

        if order["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
            raise ValueError(
                f"Lệnh {oid} phải ở trạng thái '{P.DA_PHAT_LENH}' hoặc '{P.DANG_SX}' mới được bắt đầu."
            )

        route_rows = conn.execute(
            "SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
            (order["ma_san_pham"],),
        ).fetchall()
        route = [str(r["ma_tram"]) for r in route_rows]
        if not route:
            raise ValueError(f"Sản phẩm {order['ma_san_pham']} chưa khai báo quy trình.")

        active = conn.execute(
            "SELECT id FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NULL",
            (oid,),
        ).fetchone()
        if active:
            raise ValueError(f"Lệnh {oid} đang có công đoạn chưa kết thúc (nhật ký #{active['id']}).")

        completed_rows = conn.execute(
            """
            SELECT ma_tram FROM nhat_ky_cong_doan
            WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NOT NULL
            """,
            (oid,),
        ).fetchall()
        completed = {str(r["ma_tram"]) for r in completed_rows}
        expected = next((s for s in route if s not in completed), None)
        if expected is None:
            raise ValueError(f"Lệnh {oid} đã hoàn thành tất cả công đoạn.")
        station = str(ma_tram or expected)
        if station != expected:
            raise ValueError(f"Lệnh {oid} phải thực hiện trạm {expected}, không phải {station}.")

        quantity = int(order["so_luong_ke_hoach"])
        previous_idx = route.index(station)
        if previous_idx > 0:
            previous = route[previous_idx - 1]
            prev = conn.execute(
                """
                SELECT so_luong_dat FROM nhat_ky_cong_doan
                WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (oid, previous),
            ).fetchone()
            quantity = int((prev["so_luong_dat"] if prev else 0) or 0)
        if quantity <= 0:
            raise ValueError(f"Lệnh {oid} không còn sản phẩm đạt để chuyển vào trạm {station}.")

        if ma_nv is None:
            assignment = conn.execute(
                "SELECT ma_nv FROM phan_cong WHERE ma_lsx = ? AND ma_tram = ?",
                (oid, station),
            ).fetchone()
            ma_nv = assignment["ma_nv"] if assignment else None

        lot_id = None
        if previous_idx == 0 and not completed:
            lot_id = _issue_materials(conn, order, quantity, timestamp)

        cur = conn.execute(
            """
            INSERT INTO nhat_ky_cong_doan
                (ma_lsx, ma_tram, ma_nv, ma_lo_vat_tu, thoi_diem_bat_dau)
            VALUES (?, ?, ?, ?, ?)
            """,
            (oid, station, ma_nv, lot_id, timestamp),
        )
        log_id = int(cur.lastrowid)

        if order["trang_thai"] == P.DA_PHAT_LENH:
            P.change_status(oid, P.DANG_SX, timestamp, conn=conn)

    return log_id


def finish_operation(
    log_id: int,
    so_dat: int,
    so_loi: int,
    ts: Optional[str] = None,
) -> dict[str, Any]:
    """Kết thúc nhật ký công đoạn; cập nhật sản lượng và trạng thái lệnh."""
    timestamp = ts or now_str()
    good = int(so_dat)
    bad = int(so_loi)
    if good < 0 or bad < 0:
        raise ValueError("Số đạt và số lỗi không được âm.")

    with transaction() as conn:
        log = conn.execute(
            "SELECT * FROM nhat_ky_cong_doan WHERE id = ?",
            (int(log_id),),
        ).fetchone()
        if log is None:
            raise ValueError(f"Không tìm thấy nhật ký công đoạn #{log_id}.")
        if log["thoi_diem_ket_thuc"] is not None:
            raise ValueError(f"Nhật ký công đoạn #{log_id} đã được kết thúc.")

        order_row = conn.execute(
            "SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?",
            (log["ma_lsx"],),
        ).fetchone()
        if order_row is None:
            raise ValueError(f"Không tìm thấy lệnh {log['ma_lsx']}.")
        order = dict(order_row)

        route_rows = conn.execute(
            "SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
            (order["ma_san_pham"],),
        ).fetchall()
        route = [str(r["ma_tram"]) for r in route_rows]
        station = str(log["ma_tram"])
        if station not in route:
            raise ValueError(f"Trạm {station} không còn thuộc quy trình của sản phẩm.")

        idx = route.index(station)
        if idx == 0:
            input_qty = int(order["so_luong_ke_hoach"])
        else:
            prev = conn.execute(
                """
                SELECT so_luong_dat FROM nhat_ky_cong_doan
                WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (log["ma_lsx"], route[idx - 1]),
            ).fetchone()
            input_qty = int((prev["so_luong_dat"] if prev else 0) or 0)

        if good + bad > input_qty:
            raise ValueError(
                f"Số đạt + số lỗi ({good + bad}) vượt số lượng đầu vào ({input_qty})."
            )
        if good + bad == 0 and input_qty > 0:
            raise ValueError("Vui lòng nhập số đạt hoặc số lỗi lớn hơn 0.")

        conn.execute(
            """
            UPDATE nhat_ky_cong_doan
            SET thoi_diem_ket_thuc = ?, so_luong_dat = ?, so_luong_loi = ?
            WHERE id = ?
            """,
            (timestamp, good, bad, int(log_id)),
        )

        total_scrap = int(order["so_luong_loi"] or 0) + bad
        is_final = idx == len(route) - 1 or good == 0
        if is_final:
            conn.execute(
                "UPDATE lenh_san_xuat SET so_luong_dat = ?, so_luong_loi = ? WHERE ma_lsx = ?",
                (good if idx == len(route) - 1 else 0, total_scrap, log["ma_lsx"]),
            )
            if order["trang_thai"] == P.DANG_SX:
                P.change_status(log["ma_lsx"], P.HOAN_THANH, timestamp, conn=conn)
        else:
            conn.execute(
                "UPDATE lenh_san_xuat SET so_luong_loi = ? WHERE ma_lsx = ?",
                (total_scrap, log["ma_lsx"]),
            )

    return {
        "id": int(log_id),
        "ma_lsx": str(log["ma_lsx"]),
        "ma_tram": station,
        "so_dat": good,
        "so_loi": bad,
        "thoi_diem_ket_thuc": timestamp,
    }


def wip_status() -> pd.DataFrame:
    """Danh sách lệnh đã phát/đang sản xuất và công đoạn kế tiếp."""
    orders = query_df(
        """
        SELECT ma_lsx, ma_san_pham, so_luong_ke_hoach, so_luong_dat,
               so_luong_loi, trang_thai, uu_tien
        FROM lenh_san_xuat
        WHERE trang_thai IN (?, ?)
        ORDER BY COALESCE(uu_tien, 999999), ma_lsx
        """,
        (P.DA_PHAT_LENH, P.DANG_SX),
    )
    if orders.empty:
        return pd.DataFrame(
            columns=["ma_lsx", "ma_san_pham", "ma_tram", "so_luong_wip", "trang_thai", "so_luong_ke_hoach"]
        )

    rows = []
    for row in orders.to_dict("records"):
        station = next_station(row["ma_lsx"])
        if station is None:
            continue
        active = active_operation(row["ma_lsx"])
        qty = input_quantity(row["ma_lsx"], station)
        rows.append({
            "ma_lsx": row["ma_lsx"],
            "ma_san_pham": row["ma_san_pham"],
            "ma_tram": station,
            "so_luong_wip": qty,
            "trang_thai": "Đang thực hiện" if active else row["trang_thai"],
            "so_luong_ke_hoach": row["so_luong_ke_hoach"],
            "so_luong_dat": row["so_luong_dat"],
            "so_luong_loi": row["so_luong_loi"],
        })
    return pd.DataFrame(rows)


def trace_order(ma_lsx: str) -> pd.DataFrame:
    oid = str(ma_lsx).strip()
    if not oid:
        raise ValueError("Vui lòng nhập mã lệnh sản xuất.")
    if fetch_one("SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?", (oid,)) is None:
        raise ValueError(f"Không tìm thấy lệnh {oid}.")
    return query_df(
        """
        SELECT n.id, n.ma_lsx, n.ma_tram, t.ten_tram,
               n.ma_nv, nv.ho_ten,
               n.ma_lo_vat_tu, n.thoi_diem_bat_dau, n.thoi_diem_ket_thuc,
               n.so_luong_dat, n.so_luong_loi
        FROM nhat_ky_cong_doan n
        JOIN tram t ON t.ma_tram = n.ma_tram
        LEFT JOIN nhan_vien nv ON nv.ma_nv = n.ma_nv
        WHERE n.ma_lsx = ?
        ORDER BY n.id
        """,
        (oid,),
    )


def trace_lot(ma_lo: str) -> pd.DataFrame:
    lot = str(ma_lo).strip()
    if not lot:
        raise ValueError("Vui lòng nhập mã lô vật tư.")
    exists = fetch_one("SELECT ma_lo FROM lo_vat_tu WHERE ma_lo = ?", (lot,))
    if exists is None:
        raise ValueError(f"Không tìm thấy lô vật tư {lot}.")
    return query_df(
        """
        SELECT 'Kho' AS nguon, g.ma_lo, g.ma_lsx, NULL AS ma_tram,
               g.loai AS hanh_dong, g.so_luong, g.thoi_diem
        FROM giao_dich_kho g
        WHERE g.ma_lo = ?
        UNION ALL
        SELECT 'Sản xuất' AS nguon, n.ma_lo_vat_tu AS ma_lo, n.ma_lsx,
               n.ma_tram, 'Công đoạn' AS hanh_dong,
               COALESCE(n.so_luong_dat, 0) + COALESCE(n.so_luong_loi, 0) AS so_luong,
               COALESCE(n.thoi_diem_ket_thuc, n.thoi_diem_bat_dau) AS thoi_diem
        FROM nhat_ky_cong_doan n
        WHERE n.ma_lo_vat_tu = ?
        ORDER BY thoi_diem
        """,
        (lot, lot),
    )
