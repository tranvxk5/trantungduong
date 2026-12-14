"""M6 - Quản lý thiết bị, dừng máy và hiệu suất OEE."""

from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from db.database import query_df
from services import equipment as E
from ui import require_role, show_error


# ============================================================
# 1. CẤU HÌNH TRANG
# ============================================================

st.set_page_config(
    page_title="Thiết bị và OEE",
    page_icon="⚙️",
    layout="wide",
)

require_role("Tổ trưởng ca")

st.title("M6 - Quản lý thiết bị, dừng máy và OEE")
st.caption(
    "Theo dõi tình trạng thiết bị, thời gian dừng máy "
    "và hiệu suất tổng thể của dây chuyền sản xuất."
)


# ============================================================
# 2. HÀM HỖ TRỢ
# ============================================================

def get_column(df, candidates):
    """Tìm tên cột phù hợp trong DataFrame."""
    for col in candidates:
        if col in df.columns:
            return col
    return None


def load_dataframe(sql):
    """Đọc dữ liệu từ SQLite, trả về DataFrame."""
    try:
        result = query_df(sql)
        if isinstance(result, pd.DataFrame):
            return result
        return pd.DataFrame(result)
    except Exception as exc:
        st.error(f"Không thể đọc dữ liệu: {exc}")
        return pd.DataFrame()


def format_datetime(value):
    """Chuyển datetime thành chuỗi SQLite."""
    return value.strftime("%Y-%m-%d %H:%M:%S")


def parse_datetime(value):
    """Chuyển dữ liệu ngày giờ từ cơ sở dữ liệu."""
    try:
        return pd.to_datetime(value).to_pydatetime()
    except (ValueError, TypeError):
        return None


def percent(value):
    """Định dạng tỷ lệ thành phần trăm."""
    try:
        return f"{float(value) * 100:.2f}%"
    except (ValueError, TypeError):
        return "0.00%"


# ============================================================
# 3. LẤY DANH SÁCH THIẾT BỊ, NGUYÊN NHÂN VÀ LỆNH SẢN XUẤT
# ============================================================

equipment_df = load_dataframe(
    """
    SELECT *
    FROM thiet_bi
    ORDER BY ma_tb
    """
)

reason_df = load_dataframe(
    """
    SELECT *
    FROM nguyen_nhan_dung
    ORDER BY ma_nguyen_nhan
    """
)

order_df = load_dataframe(
    """
    SELECT ma_lsx, ma_san_pham, trang_thai
    FROM lenh_san_xuat
    ORDER BY ma_lsx
    """
)

equipment_col = get_column(
    equipment_df,
    ["ma_tb"],
)

equipment_name_col = get_column(
    equipment_df,
    ["ten_tb", "ten_thiet_bi", "ten", "mo_ta"],
)

reason_col = get_column(
    reason_df,
    ["ma_nguyen_nhan"],
)

reason_name_col = get_column(
    reason_df,
    ["ten", "ten_nguyen_nhan", "mo_ta"],
)


# ============================================================
# 4. FORM GHI NHẬN DỪNG MÁY
# ============================================================

st.header("1. Ghi nhận thời gian dừng máy")

if equipment_df.empty or equipment_col is None:
    st.warning(
        "Chưa có danh sách thiết bị. "
        "Vui lòng kiểm tra dữ liệu bảng thiet_bi."
    )

elif reason_df.empty or reason_col is None:
    st.warning(
        "Chưa có danh sách nguyên nhân dừng máy. "
        "Vui lòng kiểm tra bảng nguyen_nhan_dung."
    )

else:
    equipment_codes = (
        equipment_df[equipment_col]
        .dropna()
        .astype(str)
        .tolist()
    )

    reason_codes = (
        reason_df[reason_col]
        .dropna()
        .astype(str)
        .tolist()
    )

    equipment_names = {}
    for _, row in equipment_df.iterrows():
        code = str(row[equipment_col])
        name = (
            str(row[equipment_name_col])
            if equipment_name_col and pd.notna(row[equipment_name_col])
            else code
        )
        equipment_names[code] = f"{code} - {name}"

    reason_names = {}
    for _, row in reason_df.iterrows():
        code = str(row[reason_col])
        name = (
            str(row[reason_name_col])
            if reason_name_col and pd.notna(row[reason_name_col])
            else code
        )
        reason_names[code] = f"{code} - {name}"

    order_codes = (
        order_df["ma_lsx"]
        .dropna()
        .astype(str)
        .tolist()
        if not order_df.empty
        else []
    )

    now = datetime.now().replace(second=0, microsecond=0)

    with st.form("form_record_downtime"):
        c1, c2 = st.columns(2)

        with c1:
            selected_equipment = st.selectbox(
                "Thiết bị",
                options=equipment_codes,
                format_func=lambda x: equipment_names.get(x, x),
            )

            selected_reason = st.selectbox(
                "Nguyên nhân dừng máy",
                options=reason_codes,
                format_func=lambda x: reason_names.get(x, x),
            )

            selected_order = st.selectbox(
                "Lệnh sản xuất liên quan (không bắt buộc)",
                options=[""] + order_codes,
                format_func=lambda x: x if x else "Không chọn",
            )

        with c2:
            start_date = st.date_input(
                "Ngày bắt đầu",
                value=now.date(),
                key="downtime_start_date",
            )

            start_time = st.time_input(
                "Giờ bắt đầu",
                value=(now - timedelta(hours=1)).time(),
                key="downtime_start_time",
            )

            end_date = st.date_input(
                "Ngày kết thúc",
                value=now.date(),
                key="downtime_end_date",
            )

            end_time = st.time_input(
                "Giờ kết thúc",
                value=now.time(),
                key="downtime_end_time",
            )

        note = st.text_area(
            "Ghi chú",
            placeholder="Nhập mô tả tình trạng dừng máy...",
        )

        submitted = st.form_submit_button(
            "Lưu thông tin dừng máy",
            type="primary",
            use_container_width=True,
        )

        if submitted:
            start_dt = datetime.combine(start_date, start_time)
            end_dt = datetime.combine(end_date, end_time)

            if end_dt <= start_dt:
                st.error(
                    "Thời điểm kết thúc phải sau thời điểm bắt đầu."
                )
            else:
                result = show_error(
                    E.record_downtime,
                    ma_tb=selected_equipment,
                    bat_dau=format_datetime(start_dt),
                    ket_thuc=format_datetime(end_dt),
                    ma_nguyen_nhan=selected_reason,
                    ma_lsx=selected_order or None,
                    ghi_chu=note.strip() or None,
                )

                if result is not None:
                    st.success("Đã ghi nhận thời gian dừng máy.")
                    st.rerun()


st.divider()


# ============================================================
# 5. CHỌN KHOẢNG THỜI GIAN TÍNH OEE
# ============================================================

st.header("2. Phân tích hiệu suất thiết bị (OEE)")

default_window = show_error(E.production_window)

default_start = None
default_end = None

if (
    isinstance(default_window, (tuple, list))
    and len(default_window) == 2
):
    default_start = parse_datetime(default_window[0])
    default_end = parse_datetime(default_window[1])

now = datetime.now().replace(second=0, microsecond=0)

if default_start is None or default_end is None:
    default_end = now
    default_start = now - timedelta(days=7)

if default_end <= default_start:
    default_end = now
    default_start = now - timedelta(days=7)

with st.container(border=True):
    st.markdown("**Chọn khoảng thời gian thống kê**")

    c1, c2 = st.columns(2)

    with c1:
        oee_start_date = st.date_input(
            "Từ ngày",
            value=default_start.date(),
            key="oee_start_date",
        )

        oee_start_time = st.time_input(
            "Từ giờ",
            value=default_start.time(),
            key="oee_start_time",
        )

    with c2:
        oee_end_date = st.date_input(
            "Đến ngày",
            value=default_end.date(),
            key="oee_end_date",
        )

        oee_end_time = st.time_input(
            "Đến giờ",
            value=default_end.time(),
            key="oee_end_time",
        )

    calculate_oee = st.button(
        "Tính toán OEE",
        type="primary",
        use_container_width=True,
    )

oee_start = datetime.combine(
    oee_start_date,
    oee_start_time,
)

oee_end = datetime.combine(
    oee_end_date,
    oee_end_time,
)

if oee_end <= oee_start:
    st.error("Khoảng thời gian tính OEE không hợp lệ.")
    oee_df = pd.DataFrame()

else:
    oee_df = show_error(
        E.oee_all,
        format_datetime(oee_start),
        format_datetime(oee_end),
    )

    if not isinstance(oee_df, pd.DataFrame):
        oee_df = pd.DataFrame()

    if calculate_oee:
        st.session_state["m6_oee_calculated"] = True

    st.caption(
        f"Khoảng thống kê: {oee_start:%d/%m/%Y %H:%M} "
        f"đến {oee_end:%d/%m/%Y %H:%M}"
    )


# ============================================================
# 6. CÁC CHỈ SỐ OEE TỔNG QUAN
# ============================================================

if not oee_df.empty:
    required_columns = ["A", "P", "Q", "OEE"]

    if all(col in oee_df.columns for col in required_columns):
        avg_a = oee_df["A"].mean()
        avg_p = oee_df["P"].mean()
        avg_q = oee_df["Q"].mean()
        avg_oee = oee_df["OEE"].mean()

        st.markdown("**Chỉ số trung bình các trạm**")

        c1, c2, c3, c4 = st.columns(4)

        c1.metric("Availability (A)", percent(avg_a))
        c2.metric("Performance (P)", percent(avg_p))
        c3.metric("Quality (Q)", percent(avg_q))
        c4.metric("OEE trung bình", percent(avg_oee))

    st.markdown("**Biểu đồ so sánh A, P, Q và OEE theo trạm**")

    if "ten_tram" in oee_df.columns:
        station_labels = oee_df["ten_tram"].astype(str)
    else:
        station_labels = oee_df["ma_tram"].astype(str)

    fig = go.Figure()

    chart_columns = [
        ("A", "Availability (A)"),
        ("P", "Performance (P)"),
        ("Q", "Quality (Q)"),
        ("OEE", "Overall Equipment Effectiveness"),
    ]

    for col, label in chart_columns:
        if col in oee_df.columns:
            fig.add_trace(
                go.Bar(
                    x=station_labels,
                    y=oee_df[col] * 100,
                    name=label,
                    text=[
                        f"{value * 100:.1f}%"
                        for value in oee_df[col]
                    ],
                    textposition="outside",
                )
            )

    fig.update_layout(
        barmode="group",
        xaxis_title="Trạm sản xuất",
        yaxis_title="Tỷ lệ (%)",
        yaxis_ticksuffix="%",
        legend_title="Chỉ số",
        height=480,
        margin=dict(t=40, b=40),
        hovermode="x unified",
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
    )

    st.markdown("**Bảng chi tiết OEE theo trạm**")

    display_columns = [
        "ma_tram",
        "ten_tram",
        "thoi_gian_ke_hoach_phut",
        "thoi_gian_dung_ke_hoach_phut",
        "thoi_gian_dung_kha_dung_phut",
        "thoi_gian_chay_phut",
        "san_luong_dat",
        "san_luong_loi",
        "A",
        "P",
        "Q",
        "OEE",
    ]

    display_columns = [
        col for col in display_columns
        if col in oee_df.columns
    ]

    display_df = oee_df[display_columns].copy()

    for col in ["A", "P", "Q", "OEE"]:
        if col in display_df.columns:
            display_df[col] = display_df[col].apply(percent)

    st.dataframe(
        display_df,
        use_container_width=True,
        hide_index=True,
    )

    csv_oee = oee_df.to_csv(
        index=False,
        encoding="utf-8-sig",
    )

    st.download_button(
        "Tải báo cáo OEE (CSV)",
        data=csv_oee,
        file_name="bao_cao_OEE.csv",
        mime="text/csv",
    )

else:
    st.info(
        "Chưa có dữ liệu OEE để hiển thị. "
        "Hãy kiểm tra nhật ký công đoạn và khoảng thời gian thống kê."
    )


st.divider()


# ============================================================
# 7. TỔNG HỢP THỜI GIAN DỪNG MÁY
# ============================================================

st.header("3. Thống kê thời gian dừng máy")

downtime_df = show_error(E.downtime_summary)

if isinstance(downtime_df, pd.DataFrame) and not downtime_df.empty:
    downtime_df = downtime_df.copy()

    c1, c2, c3 = st.columns(3)

    total_events = (
        downtime_df["so_lan_dung"].sum()
        if "so_lan_dung" in downtime_df.columns
        else 0
    )

    total_minutes = (
        downtime_df["tong_phut_dung"].sum()
        if "tong_phut_dung" in downtime_df.columns
        else 0
    )

    total_hours = float(total_minutes) / 60

    c1.metric(
        "Tổng số lần dừng",
        f"{int(total_events):,}",
    )

    c2.metric(
        "Tổng thời gian dừng",
        f"{float(total_minutes):,.2f} phút",
    )

    c3.metric(
        "Tổng số giờ dừng",
        f"{total_hours:,.2f} giờ",
    )

    st.markdown("**Bảng thống kê theo trạm và nguyên nhân**")

    summary_columns = [
        "ma_tram",
        "ten_tram",
        "ma_nguyen_nhan",
        "ten_nguyen_nhan",
        "nhom",
        "anh_huong_oee",
        "so_lan_dung",
        "tong_phut_dung",
    ]

    summary_columns = [
        col for col in summary_columns
        if col in downtime_df.columns
    ]

    st.dataframe(
        downtime_df[summary_columns],
        use_container_width=True,
        hide_index=True,
    )

    csv_downtime = downtime_df.to_csv(
        index=False,
        encoding="utf-8-sig",
    )

    st.download_button(
        "Tải báo cáo dừng máy (CSV)",
        data=csv_downtime,
        file_name="bao_cao_dung_may.csv",
        mime="text/csv",
    )

    if (
        "ten_nguyen_nhan" in downtime_df.columns
        and "tong_phut_dung" in downtime_df.columns
    ):
        reason_chart = (
            downtime_df.groupby("ten_nguyen_nhan", as_index=False)
            ["tong_phut_dung"]
            .sum()
            .sort_values("tong_phut_dung", ascending=True)
        )

        fig_reason = go.Figure(
            go.Bar(
                x=reason_chart["tong_phut_dung"],
                y=reason_chart["ten_nguyen_nhan"],
                orientation="h",
                text=reason_chart["tong_phut_dung"].round(2),
                textposition="outside",
            )
        )

        fig_reason.update_layout(
            title="Thời gian dừng máy theo nguyên nhân",
            xaxis_title="Thời gian (phút)",
            yaxis_title="Nguyên nhân",
            height=max(350, len(reason_chart) * 45),
        )

        st.plotly_chart(
            fig_reason,
            use_container_width=True,
        )

else:
    st.info(
        "Chưa có dữ liệu dừng máy. "
        "Khi có dữ liệu, bảng thống kê sẽ xuất hiện tại đây."
    )


# ============================================================
# 8. THÔNG TIN VÀ GIẢI THÍCH OEE
# ============================================================

with st.expander("Giải thích các chỉ số OEE"):
    st.markdown(
        """
        **OEE (Overall Equipment Effectiveness)** là hiệu suất
        thiết bị tổng thể, được tính bằng:

        - **Availability (A) - Tỷ lệ khả dụng:**
          Thời gian chạy máy / Thời gian sản xuất kế hoạch.

        - **Performance (P) - Hiệu suất vận hành:**
          Thời gian sản xuất lý tưởng / Thời gian chạy máy.

        - **Quality (Q) - Tỷ lệ chất lượng:**
          Sản lượng đạt / Tổng sản lượng.

        - **OEE:**

          `OEE = A × P × Q`

        Các chỉ số được tính từ dữ liệu dừng máy và nhật ký
        công đoạn trong cơ sở dữ liệu MES.
        """
    )
