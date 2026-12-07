

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services import quality as Q
from ui import require_role, show_error


# =========================================================
# CẤU HÌNH TRANG
# =========================================================
st.set_page_config(
    page_title="Quản lý chất lượng",
    page_icon="🔍",
    layout="wide",
)

require_role("Nhân viên QC")

st.title("M5 - QUẢN LÝ CHẤT LƯỢNG")
st.caption("Ghi nhận kết quả kiểm tra, phân tích lỗi và theo dõi chất lượng sản xuất.")


# =========================================================
# HÀM HỖ TRỢ
# =========================================================
def to_dataframe(data):
    """Chuyển dữ liệu về DataFrame."""
    if isinstance(data, pd.DataFrame):
        return data.copy()

    if isinstance(data, list):
        return pd.DataFrame(data)

    if isinstance(data, dict):
        return pd.DataFrame([data])

    return pd.DataFrame()


def get_column(df, candidates):
    """Tìm tên cột phù hợp trong DataFrame."""
    for col in candidates:
        if col in df.columns:
            return col
    return None


def get_current_qc():
    """Lấy mã nhân viên QC từ session."""
    user = (
        st.session_state.get("user")
        or st.session_state.get("username")
        or st.session_state.get("current_user")
    )

    if isinstance(user, dict):
        # Ưu tiên mã nhân viên vì đây là khóa ngoại trong CSDL.
        return user.get("ma_nv")

    if isinstance(user, str):
        return user

    return None


# =========================================================
# 1. LẤY DỮ LIỆU CHẤT LƯỢNG
# =========================================================
st.subheader("1. Tổng quan dữ liệu chất lượng")

rate_raw = show_error(Q.defect_rate_by_station)
rate_df = to_dataframe(rate_raw)

pareto_raw = show_error(Q.pareto_defects)
pareto_df = to_dataframe(pareto_raw)

alerts_raw = show_error(Q.quality_alerts)


# =========================================================
# 2. DANH SÁCH TRẠM KIỂM TRA
# =========================================================
station_col = get_column(
    rate_df,
    ["ma_tram", "station", "station_id", "tram"],
)

stations = []

if station_col:
    stations = (
        rate_df[station_col]
        .dropna()
        .astype(str)
        .unique()
        .tolist()
    )

# Nếu bảng tỷ lệ lỗi chưa có dữ liệu, thử lấy danh sách trạm từ service.
if not stations and hasattr(Q, "get_stations"):
    station_raw = show_error(Q.get_stations)
    station_df = to_dataframe(station_raw)

    station_col_2 = get_column(
        station_df,
        ["ma_tram", "station", "station_id", "tram"],
    )

    if station_col_2:
        stations = (
            station_df[station_col_2]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

stations = sorted(stations)


# =========================================================
# 3. GHI NHẬN KẾT QUẢ KIỂM TRA
# =========================================================
st.divider()
st.subheader("2. Ghi nhận kết quả kiểm tra")

if not stations:
    st.warning(
        "Chưa tìm thấy danh sách trạm sản xuất. "
        "Vui lòng kiểm tra dữ liệu bảng tram và quy trình sản xuất."
    )
else:
    with st.form("record_inspection_form"):
        col1, col2 = st.columns(2)

        with col1:
            ma_lsx = st.text_input(
                "Mã lệnh sản xuất",
                placeholder="Nhập mã lệnh sản xuất",
            )

            selected_station = st.selectbox(
                "Trạm kiểm tra",
                options=stations,
            )

            so_mau = st.number_input(
                "Số mẫu kiểm tra",
                min_value=1,
                step=1,
                value=10,
            )

        with col2:
            so_dat = st.number_input(
                "Số lượng đạt",
                min_value=0,
                step=1,
                value=10,
            )

            so_luong_loi = st.number_input(
                "Số lượng lỗi",
                min_value=0,
                step=1,
                value=0,
            )

        # Lọc mã lỗi theo trạm được chọn.
        defect_codes = []

        code_col = get_column(
            pareto_df,
            ["ma_loi", "defect_code", "code"],
        )

        pareto_station_col = get_column(
            pareto_df,
            ["ma_tram", "station", "station_id", "tram"],
        )

        if code_col:
            filtered_df = pareto_df.copy()

            if pareto_station_col:
                filtered_df = filtered_df[
                    filtered_df[pareto_station_col].astype(str)
                    == str(selected_station)
                ]

            defect_codes = (
                filtered_df[code_col]
                .dropna()
                .astype(str)
                .unique()
                .tolist()
            )

        defect_codes = sorted(defect_codes)

        if defect_codes:
            defect_options = ["Không có lỗi"] + defect_codes
        else:
            defect_options = ["Không có lỗi"]

        ma_loi_chon = st.selectbox(
            "Mã lỗi",
            options=defect_options,
        )

        submitted = st.form_submit_button(
            "Lưu kết quả kiểm tra",
            type="primary",
            use_container_width=True,
        )

        if submitted:
            ma_lsx_val = ma_lsx.strip()

            if not ma_lsx_val:
                st.error("Vui lòng nhập mã lệnh sản xuất.")

            elif so_dat > so_mau:
                st.error("Số lượng đạt không được lớn hơn số mẫu.")

            elif so_luong_loi > 0 and ma_loi_chon == "Không có lỗi":
                st.error(
                    "Bạn đã nhập số lượng lỗi. "
                    "Vui lòng chọn mã lỗi tương ứng."
                )

            elif so_luong_loi == 0 and so_dat < so_mau:
                st.error(
                    "Số mẫu chưa được phân loại đầy đủ. "
                    "Vui lòng kiểm tra số lượng đạt và số lượng lỗi."
                )

            else:
                ma_loi_val = (
                    None
                    if ma_loi_chon == "Không có lỗi"
                    else ma_loi_chon
                )

                current_user = get_current_qc()

                result = show_error(
                    Q.record_inspection,
                    ma_lsx=ma_lsx_val,
                    ma_tram=selected_station,
                    so_mau=int(so_mau),
                    so_dat=int(so_dat),
                    ma_loi=ma_loi_val,
                    so_luong_loi=int(so_luong_loi),
                    ma_nv_qc=current_user,
                    ts=Q.now_str(),
                )

                if result is not None:
                    st.success(
                        "Đã ghi nhận kết quả kiểm tra chất lượng thành công."
                    )
                    st.rerun()


# =========================================================
# 4. TỶ LỆ LỖI THEO TRẠM
# =========================================================
st.divider()
st.subheader("3. Tỷ lệ lỗi theo trạm")

if rate_df.empty:
    st.info("Chưa có dữ liệu để thống kê tỷ lệ lỗi.")
else:
    st.dataframe(
        rate_df,
        use_container_width=True,
        hide_index=True,
    )


# =========================================================
# 5. BIỂU ĐỒ PARETO
# =========================================================
st.divider()
st.subheader("4. Biểu đồ Pareto lỗi chất lượng")

if pareto_df.empty:
    st.info("Chưa có dữ liệu lỗi để xây dựng biểu đồ Pareto.")

else:
    code_col = get_column(
        pareto_df,
        ["ma_loi", "defect_code", "code", "label"],
    )

    count_col = get_column(
        pareto_df,
        [
            "so_luong_loi",
            "defect_qty",
            "so_loi",
            "count",
            "quantity",
        ],
    )

    if code_col is None:
        st.warning("Không tìm thấy cột mã lỗi trong dữ liệu Pareto.")

    elif count_col is None:
        st.warning("Không tìm thấy cột số lượng lỗi trong dữ liệu Pareto.")

    else:
        chart_df = pareto_df[[code_col, count_col]].copy()

        chart_df[count_col] = pd.to_numeric(
            chart_df[count_col],
            errors="coerce",
        ).fillna(0)

        chart_df = (
            chart_df.groupby(code_col, as_index=False)[count_col]
            .sum()
            .sort_values(count_col, ascending=False)
        )

        total_defects = chart_df[count_col].sum()

        if total_defects <= 0:
            st.info("Tổng số lỗi bằng 0, chưa thể vẽ biểu đồ Pareto.")

        else:
            chart_df["ty_le_tich_luy"] = (
                chart_df[count_col].cumsum()
                / total_defects
                * 100
            )

            fig = go.Figure()

            fig.add_trace(
                go.Bar(
                    x=chart_df[code_col],
                    y=chart_df[count_col],
                    name="Số lượng lỗi",
                )
            )

            fig.add_trace(
                go.Scatter(
                    x=chart_df[code_col],
                    y=chart_df["ty_le_tich_luy"],
                    name="Tỷ lệ tích lũy",
                    yaxis="y2",
                    mode="lines+markers",
                )
            )

            fig.update_layout(
                xaxis_title="Mã lỗi",
                yaxis=dict(
                    title="Số lượng lỗi",
                    rangemode="tozero",
                ),
                yaxis2=dict(
                    title="Tỷ lệ tích lũy (%)",
                    overlaying="y",
                    side="right",
                    range=[0, 105],
                ),
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right",
                    x=1,
                ),
                margin=dict(t=50, b=50),
            )

            st.plotly_chart(
                fig,
                use_container_width=True,
            )

            st.caption(
                "Biểu đồ sắp xếp mã lỗi theo số lượng giảm dần "
                "và thể hiện tỷ lệ tích lũy."
            )


# =========================================================
# 6. CẢNH BÁO CHẤT LƯỢNG
# =========================================================
st.divider()
st.subheader("5. Cảnh báo chất lượng")

alerts_df = to_dataframe(alerts_raw)

if alerts_df.empty:
    st.success("Không có cảnh báo chất lượng bất thường.")

else:
    for _, row in alerts_df.iterrows():
        message = (
            row.get("message")
            or row.get("alert")
            or row.get("detail")
            or row.to_dict()
        )

        st.error(str(message))


# =========================================================
# 7. TẢI DỮ LIỆU
# =========================================================
st.divider()
st.subheader("6. Xuất dữ liệu chất lượng")

if not rate_df.empty:
    csv_data = rate_df.to_csv(
        index=False,
        encoding="utf-8-sig",
    )

    st.download_button(
        label="Tải bảng tỷ lệ lỗi theo trạm (CSV)",
        data=csv_data,
        file_name="ty_le_loi_theo_tram.csv",
        mime="text/csv",
    )

if not pareto_df.empty:
    pareto_csv = pareto_df.to_csv(
        index=False,
        encoding="utf-8-sig",
    )

    st.download_button(
        label="Tải dữ liệu Pareto (CSV)",
        data=pareto_csv,
        file_name="pareto_chat_luong.csv",
        mime="text/csv",
    )
