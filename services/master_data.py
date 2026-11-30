
"""M1 - Du lieu nen: kiem tra tinh hop le va ton kho."""

import pandas as pd
from db.database import query_df


def get_stock():
    """Lay ton kho hien tai cua tung vat tu."""

    sql = """
        SELECT
            v.ma_vat_tu,
            v.ten_vat_tu,
            v.don_vi,
            v.ton_toi_thieu,
            COALESCE(SUM(l.so_luong_con), 0) AS ton_hien_tai
        FROM vat_tu v
        LEFT JOIN lo_vat_tu l
            ON v.ma_vat_tu = l.ma_vat_tu
        GROUP BY
            v.ma_vat_tu,
            v.ten_vat_tu,
            v.don_vi,
            v.ton_toi_thieu
        ORDER BY v.ma_vat_tu
    """

    df = query_df(sql)

    df["duoi_muc_toi_thieu"] = (
        df["ton_hien_tai"] < df["ton_toi_thieu"]
    )

    return df


def validate_master_data():
    """Kiem tra du lieu nen va logic nghiep vu."""

    issues = []

    # 1. Kiem tra so tram trong day chuyen
    sql_tram = """
        SELECT COUNT(*) AS n
        FROM tram
    """

    n_tram = query_df(sql_tram)["n"].iloc[0]

    # 2. Kiem tra quy trinh san xuat
    sql_quy_trinh = """
        SELECT
            s.ma_san_pham,
            COUNT(q.thu_tu) AS n
        FROM san_pham s
        LEFT JOIN quy_trinh q
            ON q.ma_san_pham = s.ma_san_pham
        GROUP BY s.ma_san_pham
    """

    df_quy_trinh = query_df(sql_quy_trinh)

    for r in df_quy_trinh.itertuples(index=False):

        if r.n == 0:
            issues.append((
                "Quy trinh",
                r.ma_san_pham,
                "San pham chua co quy trinh cong nghe"
            ))

        elif r.n != n_tram:
            issues.append((
                "Quy trinh",
                r.ma_san_pham,
                f"Quy trinh co {r.n} cong doan, "
                f"day chuyen co {n_tram} tram"
            ))

    # 3. Kiem tra BOM
    sql_bom = """
        SELECT s.ma_san_pham
        FROM san_pham s
        WHERE NOT EXISTS (
            SELECT 1
            FROM bom b
            WHERE b.ma_san_pham = s.ma_san_pham
        )
    """

    df_bom = query_df(sql_bom)

    for r in df_bom.itertuples(index=False):
        issues.append((
            "BOM",
            r.ma_san_pham,
            "San pham chua co dinh muc vat tu"
        ))

    # 4. Kiem tra nhan luc
    sql_nhan_luc = """
        SELECT t.ma_tram
        FROM tram t
        WHERE NOT EXISTS (
            SELECT 1
            FROM ky_nang k
            WHERE k.ma_tram = t.ma_tram
            AND k.muc_thanh_thao >= 2
        )
    """

    df_nhan_luc = query_df(sql_nhan_luc)

    for r in df_nhan_luc.itertuples(index=False):
        issues.append((
            "Nhan luc",
            r.ma_tram,
            "Khong co cong nhan thanh thao muc 2 tro len"
        ))

    # 5. Kiem tra ton kho
    df_stock = get_stock()

    for r in df_stock.itertuples(index=False):

        if r.duoi_muc_toi_thieu:
            issues.append((
                "Ton kho",
                r.ma_vat_tu,
                f"Ton {r.ton_hien_tai:g} "
                f"duoi muc toi thieu {r.ton_toi_thieu:g}"
            ))

    # 6. Tra ve ket qua
    return pd.DataFrame(
        issues,
        columns=[
            "nhom",
            "doi_tuong",
            "van_de"
        ]
    )
