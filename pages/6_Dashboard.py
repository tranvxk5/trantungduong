"""M7 - Dashboard KPI và báo cáo sản xuất."""

import os
import tempfile
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from ui import require_role, show_error
from services import kpi as K
from services import equipment as E


st.set_page_config(page_title="Dashboard KPI", layout="wide")
require_role("Quản đốc")

st.title("M7 - Dashboard KPI")
st.caption("Tổng quan kết quả sản xuất, giao hàng và hiệu suất thiết bị")


# =========================================================
# 1. TỔNG HỢP KPI
# =========================================================

summary = show_error(K.kpi_summary)

if summary is None:
    st.warning("Chưa thể tải dữ liệu KPI. Vui lòng kiểm tra dữ liệu và thử lại.")
    st.stop()

good = summary.get("thanh_pham_dat", 0)
bad = summary.get("san_pham_loi", 0)
defect_rate = summary.get("ty_le_loi", 0)
on_time_rate = summary.get("ty_le_giao_dung_han", 0)
on_time_count = summary.get("giao_dung_han", 0)
completed_count = summary.get("tong_lenh_hoan_thanh", 0)
lead_time = summary.get("lead_time_tb_phut", 0)

st.subheader("Tổng quan sản xuất")

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "Thành phẩm đạt",
    f"{good:,.0f}",
    help="Tổng số sản phẩm đạt của tất cả lệnh sản xuất."
)

c2.metric(
    "Tỷ lệ lỗi",
    f"{defect_rate:.2%}",
    help=f"Tổng sản phẩm lỗi: {bad:,.0f}."
)

c3.metric(
    "Giao hàng đúng hạn",
    f"{on_time_rate:.2%}",
    help=f"{on_time_count}/{completed_count} lệnh hoàn thành được giao đúng hạn."
)

c4.metric(
    "Lead time trung bình",
    f"{lead_time:,.1f} phút",
    help="Thời gian từ khi bắt đầu đến khi kết thúc sản xuất."
)


# =========================================================
# 2. BIỂU ĐỒ SỐ LỆNH THEO TRẠNG THÁI
# =========================================================

st.divider()
st.subheader("Tình trạng lệnh sản xuất")

status_dict = summary.get("lenh_theo_trang_thai", {})

if status_dict:
    status_df = pd.DataFrame(
        list(status_dict.items()),
        columns=["Trạng thái", "Số lượng"]
    )

    col_chart, col_info = st.columns([2, 1])

    with col_chart:
        fig_status = px.bar(
            status_df,
            x="Trạng thái",
            y="Số lượng",
            text="Số lượng",
            title="Số lượng lệnh theo trạng thái",
        )
        fig_status.update_traces(textposition="outside")
        fig_status.update_layout(
            xaxis_title="Trạng thái lệnh",
            yaxis_title="Số lượng lệnh",
            showlegend=False,
        )
        st.plotly_chart(fig_status, use_container_width=True)

    with col_info:
        st.markdown("**Thống kê trạng thái**")
        st.dataframe(
            status_df,
            hide_index=True,
            use_container_width=True,
        )
        st.metric("Tổng số lệnh", int(status_df["Số lượng"].sum()))
else:
    st.info("Chưa có dữ liệu lệnh sản xuất để thống kê.")


# =========================================================
# 3. OEE THEO TRẠM
# =========================================================

st.divider()
st.subheader("Hiệu suất thiết bị theo trạm (OEE)")

default_end = date.today()
default_start = default_end - timedelta(days=7)

with st.expander("Chọn khoảng thời gian tính OEE", expanded=False):
    date_col1, date_col2 = st.columns(2)

    with date_col1:
        oee_start = st.date_input(
            "Từ ngày",
            value=default_start,
            key="dashboard_oee_start",
        )

    with date_col2:
        oee_end = st.date_input(
            "Đến ngày",
            value=default_end,
            key="dashboard_oee_end",
        )

if oee_start > oee_end:
    st.error("Ngày bắt đầu không được lớn hơn ngày kết thúc.")
else:
    start_str = f"{oee_start:%Y-%m-%d} 00:00:00"
    end_str = f"{oee_end:%Y-%m-%d} 23:59:59"

    oee_df = show_error(E.oee_all, start_str, end_str)

    if oee_df is not None and not oee_df.empty:
        required_cols = {"ten_tram", "OEE"}

        if required_cols.issubset(oee_df.columns):
            chart_df = oee_df.copy()
            chart_df["OEE (%)"] = pd.to_numeric(
                chart_df["OEE"], errors="coerce"
            ) * 100

            fig_oee = px.bar(
                chart_df,
                x="ten_tram",
                y="OEE (%)",
                text="OEE (%)",
                title="OEE theo từng trạm",
            )
            fig_oee.update_traces(
                texttemplate="%{text:.1f}%",
                textposition="outside",
            )
            fig_oee.update_layout(
                xaxis_title="Trạm sản xuất",
                yaxis_title="OEE (%)",
                yaxis_ticksuffix="%",
                showlegend=False,
            )
            st.plotly_chart(fig_oee, use_container_width=True)

            display_oee = oee_df.copy()
            for col in ["A", "P", "Q", "OEE"]:
                if col in display_oee.columns:
                    display_oee[col] = pd.to_numeric(
                        display_oee[col], errors="coerce"
                    ) * 100

            st.markdown("**Bảng chi tiết OEE**")
            st.dataframe(
                display_oee,
                hide_index=True,
                use_container_width=True,
            )

            st.download_button(
                "Tải báo cáo OEE (CSV)",
                data=display_oee.to_csv(
                    index=False
                ).encode("utf-8-sig"),
                file_name="bao_cao_OEE.csv",
                mime="text/csv",
            )
        else:
            st.warning(
                "Dữ liệu OEE không có đủ cột ten_tram và OEE."
            )
    elif oee_df is not None:
        st.info("Chưa có dữ liệu OEE trong khoảng thời gian đã chọn.")


# =========================================================
# 4. KẾT QUẢ TỪNG LỆNH SẢN XUẤT
# =========================================================

st.divider()
st.subheader("Kết quả thực hiện lệnh sản xuất")

results = show_error(K.order_results)

if results is not None and not results.empty:
    display_results = results.copy()

    rename_columns = {
        "ma_lsx": "Mã lệnh",
        "ma_dh": "Mã đơn hàng",
        "ma_san_pham": "Mã sản phẩm",
        "ten_san_pham": "Tên sản phẩm",
        "so_luong_ke_hoach": "Số lượng kế hoạch",
        "so_luong_dat": "Số lượng đạt",
        "so_luong_loi": "Số lượng lỗi",
        "trang_thai": "Trạng thái",
        "ngay_dat": "Ngày đặt",
        "ngay_giao": "Ngày giao",
        "thoi_diem_bat_dau": "Bắt đầu sản xuất",
        "thoi_diem_ket_thuc": "Kết thúc sản xuất",
        "lead_time_phut": "Lead time (phút)",
        "ket_qua_giao_hang": "Kết quả giao hàng",
    }

    display_results = display_results.rename(
        columns=rename_columns
    )

    st.dataframe(
        display_results,
        hide_index=True,
        use_container_width=True,
    )

    st.download_button(
        "Tải kết quả lệnh sản xuất (CSV)",
        data=display_results.to_csv(
            index=False
        ).encode("utf-8-sig"),
        file_name="ket_qua_lenh_san_xuat.csv",
        mime="text/csv",
    )
else:
    st.info("Chưa có lệnh sản xuất hoàn thành hoặc đã đóng.")


# =========================================================
# 5. XUẤT BÁO CÁO VỀ ERP
# =========================================================

st.divider()
st.subheader("Xuất báo cáo về ERP")

st.write(
    "Báo cáo bao gồm thông tin lệnh sản xuất, kết quả sản xuất "
    "và giao dịch xuất vật tư."
)

if st.button("Tạo báo cáo xuất ERP", type="primary"):
    file_descriptor, report_path = tempfile.mkstemp(
        suffix=".csv",
        prefix="MES_ERP_",
    )
    os.close(file_descriptor)
    os.remove(report_path)

    exported_path = show_error(K.export_erp_report, report_path)

    if os.path.isfile(report_path) and os.path.getsize(report_path) > 0:
        st.session_state["erp_report_path"] = report_path
        st.success("Đã tạo báo cáo ERP thành công.")
    else:
        st.warning(
            "Chưa tạo được file báo cáo. "
            "Vui lòng kiểm tra thông báo lỗi phía trên."
        )

saved_path = st.session_state.get("erp_report_path")

if saved_path and os.path.isfile(saved_path):
    with open(saved_path, "rb") as report_file:
        report_data = report_file.read()

    st.download_button(
        "Tải báo cáo ERP về máy",
        data=report_data,
        file_name="bao_cao_san_xuat_ERP.csv",
        mime="text/csv",
    )


# =========================================================
# 6. GIẢI THÍCH KPI
# =========================================================

with st.expander("Giải thích các chỉ số KPI"):
    st.markdown(
        """
        - **Thành phẩm đạt:** Tổng số sản phẩm đạt chất lượng.
        - **Tỷ lệ lỗi:** Số lượng lỗi / (số lượng đạt + số lượng lỗi).
        - **Giao hàng đúng hạn:** Tỷ lệ lệnh hoàn thành có ngày kết thúc
          sản xuất không muộn hơn ngày giao hàng.
        - **Lead time:** Thời gian từ khi bắt đầu công đoạn đầu tiên
          đến khi kết thúc công đoạn cuối cùng.
        - **OEE:** Hiệu suất thiết bị tổng thể, được tính từ ba thành phần:
          Availability (A), Performance (P) và Quality (Q).
        """
    )
