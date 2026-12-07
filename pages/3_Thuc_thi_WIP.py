"""M3 Theo dõi WIP, thực thi công đoạn và truy xuất; M4 mô phỏng trạm."""
from datetime import datetime

import pandas as pd
import streamlit as st

from services import execution as X
from simulator import station_sim as S
from ui import require_role

st.set_page_config(page_title="Thực thi, WIP", layout="wide")
require_role("Tổ trưởng ca", "Công nhân vận hành")
st.title("M3 Theo dõi WIP, truy xuất và M4 Thu thập dữ liệu")


def call_service(fn, *args, **kwargs):
    """Gọi hàm nghiệp vụ nhưng giữ nguyên giá trị None nếu đó là kết quả hợp lệ."""
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        st.error(str(exc))
    except Exception as exc:
        st.error(f"Lỗi xử lý: {exc}")
    return None


# M4 - Mô phỏng các lệnh đã phát từ M2.
with st.expander("Mô phỏng trạm sản xuất (M4)", expanded=True):
    col_time, col_seed, col_button = st.columns([2, 1, 1])
    with col_time:
        start_time = st.text_input(
            "Thời điểm bắt đầu",
            value=datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S"),
            help="Định dạng YYYY-MM-DD HH:MM:SS",
        )
    with col_seed:
        seed = st.number_input("Hạt giống (seed)", min_value=0, step=1, value=42)
    with col_button:
        st.write("")
        st.write("")
        run_simulation = st.button("Chạy mô phỏng", use_container_width=True)

    if run_simulation:
        try:
            datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
            result = call_service(S.simulate_released, start_time, int(seed))
            if result is not None:
                if not result:
                    st.warning("Không có lệnh ở trạng thái 'Đã phát lệnh'. Hãy kiểm tra và phát lệnh tại trang M2.")
                else:
                    st.success(f"Đã mô phỏng {len(result)} lệnh sản xuất.")
                    event_rows = []
                    for ma_lsx, events in result.items():
                        for event in events:
                            event_rows.append({"ma_lsx": ma_lsx, **event})
                    if event_rows:
                        st.dataframe(pd.DataFrame(event_rows), use_container_width=True, hide_index=True)
                    st.rerun()
        except ValueError as exc:
            st.error(f"Thời điểm không hợp lệ: {exc}")

st.divider()

# M3 - WIP hiện tại lấy trực tiếp từ SQLite.
st.subheader("Trạng thái WIP hiện tại")
wip_data = call_service(X.wip_status)

if wip_data is None:
    wip_data = pd.DataFrame()

if isinstance(wip_data, list):
    wip_df = pd.DataFrame(wip_data)
elif isinstance(wip_data, pd.DataFrame):
    wip_df = wip_data
else:
    wip_df = pd.DataFrame()

if wip_df.empty:
    st.info("Hiện chưa có lệnh đã phát hoặc đang sản xuất trong WIP.")
    order_ids = []
else:
    st.dataframe(wip_df, use_container_width=True, hide_index=True)
    order_ids = wip_df["ma_lsx"].dropna().astype(str).tolist() if "ma_lsx" in wip_df.columns else []

if order_ids:
    selected_order = st.selectbox("Chọn lệnh sản xuất", order_ids)
    next_station = call_service(X.next_station, selected_order)
    input_qty = call_service(X.input_quantity, selected_order, next_station) if next_station else 0

    metric1, metric2 = st.columns(2)
    with metric1:
        st.metric("Trạm kế tiếp", next_station if next_station else "Hoàn tất")
    with metric2:
        st.metric("Số lượng đầu vào", input_qty if input_qty is not None else 0)

    active = call_service(X.active_operation, selected_order)
    st.subheader("Thao tác công đoạn")

    if active is None:
        if next_station is None:
            st.success("Lệnh đã hoàn thành toàn bộ quy trình.")
        elif st.button("Bắt đầu công đoạn", type="primary", use_container_width=True):
            log_id = call_service(X.start_operation, selected_order, next_station)
            if log_id is not None:
                st.success(f"Đã bắt đầu công đoạn {next_station}. Mã nhật ký: {log_id}")
                st.rerun()
    else:
        st.info(
            f"Đang thực hiện {active['ma_tram']} - Nhật ký #{active['id']} "
            f"(bắt đầu: {active['thoi_diem_bat_dau']})."
        )
        with st.form("finish_operation_form"):
            col_good, col_bad = st.columns(2)
            with col_good:
                good_qty = st.number_input("Số lượng đạt", min_value=0, step=1, value=0)
            with col_bad:
                scrap_qty = st.number_input("Số lượng lỗi", min_value=0, step=1, value=0)
            finish = st.form_submit_button("Kết thúc công đoạn", use_container_width=True)
            if finish:
                result = call_service(
                    X.finish_operation,
                    int(active["id"]),
                    int(good_qty),
                    int(scrap_qty),
                )
                if result is not None:
                    st.success("Đã ghi nhận kết quả công đoạn.")
                    st.rerun()

st.divider()

# Truy xuất nguồn gốc.
st.subheader("Truy xuất nguồn gốc")
tab_order, tab_lot = st.tabs(["Truy xuất theo lệnh", "Truy xuất theo lô vật tư"])

with tab_order:
    default_order = order_ids[0] if order_ids else ""
    order_query = st.text_input("Mã lệnh sản xuất", value=default_order, key="trace_order_input")
    if st.button("Tra cứu theo lệnh", key="btn_trace_order"):
        result = call_service(X.trace_order, order_query)
        if result is not None:
            if result.empty:
                st.info("Lệnh chưa có nhật ký công đoạn.")
            else:
                st.dataframe(result, use_container_width=True, hide_index=True)

with tab_lot:
    lot_query = st.text_input("Mã lô vật tư", key="trace_lot_input")
    if st.button("Tra cứu theo lô vật tư", key="btn_trace_lot"):
        result = call_service(X.trace_lot, lot_query)
        if result is not None:
            if result.empty:
                st.info("Lô vật tư chưa có giao dịch hoặc nhật ký sử dụng.")
            else:
                st.dataframe(result, use_container_width=True, hide_index=True)
