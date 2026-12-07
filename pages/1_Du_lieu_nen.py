
import streamlit as st
import pandas as pd

from db import database as db
from services import master_data as M
from ui import require_role, show_error


# ==============================
# CẤU HÌNH TRANG
# ==============================
st.set_page_config(
    page_title="Dữ liệu nền",
    layout="wide"
)

require_role("Quản trị hệ thống")

st.title("M1 - Dữ liệu nền")


# ==============================
# CHỌN BẢNG DỮ LIỆU
# ==============================
table = st.selectbox(
    "Bảng dữ liệu",
    db.MASTER_TABLES
)

df = db.list_rows(table)

st.dataframe(
    df,
    width="stretch",
    hide_index=True
)

st.caption(f"Tổng số dòng: {len(df)}")


# ==============================
# XÁC ĐỊNH CỘT BẮT BUỘC
# ==============================
schema_df = db.query_df(
    f"PRAGMA table_info({table})"
)

required_cols = set(
    schema_df[
        (schema_df["notnull"] == 1) |
        (schema_df["pk"] > 0)
    ]["name"]
)


# ==============================
# THÊM DỮ LIỆU
# ==============================
with st.expander("➕ Thêm một dòng"):

    with st.form("them"):

        values = {
            c: st.text_input(
                f"{c} :red[*]" if c in required_cols else c
            )
            for c in df.columns
        }

        submitted = st.form_submit_button("Lưu")

        if submitted:

            data = {
                k: (v if v.strip() != "" else None)
                for k, v in values.items()
            }

            missing = [
                c for c in required_cols
                if data.get(c) is None
            ]

            if missing:
                st.warning(
                    "Vui lòng nhập các trường bắt buộc: "
                    + ", ".join(missing)
                )

            elif show_error(
                db.insert_row,
                table,
                data
            ) is not None:

                st.success("Đã thêm dữ liệu thành công!")
                st.rerun()


# ==============================
# SỬA DỮ LIỆU
# ==============================
with st.expander("✏️ Sửa một dòng"):

    if df.empty:

        st.info("Bảng hiện chưa có dữ liệu để sửa.")

    else:

        key_col = df.columns[0]

        key = st.selectbox(
            f"Chọn {key_col} cần sửa",
            df[key_col].astype(str).tolist(),
            key="edit_key_select"
        )

        old_row = df[
            df[key_col].astype(str) == key
        ].iloc[0]

        with st.form(f"sua_{table}_{key}"):

            edit_values = {}

            for c in df.columns:

                raw_val = old_row[c]

                old_str = (
                    "" if pd.isna(raw_val)
                    else str(raw_val)
                )

                label = (
                    f"{c} :red[*]"
                    if c in required_cols
                    else c
                )

                if c == key_col:

                    st.text_input(
                        label,
                        value=old_str,
                        disabled=True
                    )

                else:

                    edit_values[c] = st.text_input(
                        label,
                        value=old_str
                    )

            submitted = st.form_submit_button("Cập nhật")

            if submitted:

                data = {
                    k: (v if v.strip() != "" else None)
                    for k, v in edit_values.items()
                }

                missing = [
                    c for c in required_cols
                    if c != key_col and data.get(c) is None
                ]

                if missing:

                    st.warning(
                        "Vui lòng nhập các trường bắt buộc: "
                        + ", ".join(missing)
                    )

                elif show_error(
                    db.update_row,
                    table,
                    key_col,
                    key,
                    data
                ) is not None:

                    st.success("Đã cập nhật dữ liệu!")
                    st.rerun()


# ==============================
# XÓA DỮ LIỆU
# ==============================
with st.expander("🗑️ Xóa một dòng"):

    if df.empty:

        st.info("Không có dữ liệu để xóa.")

    else:

        key_col = df.columns[0]

        key = st.selectbox(
            f"Chọn {key_col} cần xóa",
            df[key_col].astype(str).tolist(),
            key="delete_key_select"
        )

        if st.button("Xóa dữ liệu", type="primary"):

            if show_error(
                db.delete_row,
                table,
                key_col,
                key
            ) is not None:

                st.success("Đã xóa dữ liệu!")
                st.rerun()


# ==============================
# KIỂM TRA DỮ LIỆU NỀN
# ==============================
st.divider()

st.subheader("Kiểm tra dữ liệu nền")

try:

    issues = M.validate_master_data()

    if issues.empty:

        st.success("Không phát hiện vấn đề.")

    else:

        st.warning("Phát hiện vấn đề trong dữ liệu nền.")

        st.dataframe(
            issues,
            width="stretch",
            hide_index=True
        )

except NotImplementedError:

    st.info(
        "Chưa triển khai validate_master_data "
        "trong services/master_data.py"
    )

except Exception as e:

    st.error(f"Lỗi kiểm tra dữ liệu: {e}")


# ==============================
# TỒN KHO VẬT TƯ
# ==============================
st.subheader("Tồn kho vật tư")

try:

    stock = M.get_stock()

    st.dataframe(
        stock,
        width="stretch",
        hide_index=True
    )

except NotImplementedError:

    st.info(
        "Chưa triển khai get_stock "
        "trong services/master_data.py"
    )

except Exception as e:

    st.error(f"Lỗi lấy dữ liệu tồn kho: {e}")
