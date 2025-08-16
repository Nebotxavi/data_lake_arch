import os
import json
import uuid
import re
import boto3
import pandas as pd
import numpy as np
from io import BytesIO
import psycopg2
from psycopg2.extras import execute_values

# ---- AWS clients ----
s3 = boto3.client("s3")
secrets = boto3.client("secretsmanager")

# ---- helpers ----


def get_db_credentials(secret_arn: str) -> dict:
    return json.loads(secrets.get_secret_value(SecretId=secret_arn)["SecretString"])


def coerce_numeric(series: pd.Series) -> pd.Series:
    # strip currency symbols, thousands separators, spaces; keep real NaN
    s = (
        series.astype(str)
        .str.replace(r"[,$€]", "", regex=True)
        .str.replace(r"\s+", "", regex=True)
        .replace({"": np.nan, "nan": np.nan, "NaN": np.nan})
    )
    return pd.to_numeric(s, errors="coerce")


def normalize_spaces(s: pd.Series) -> pd.Series:
    # only touch strings; leave NaN as NaN
    return s.apply(lambda v: re.sub(r"\s+", " ", v.strip()) if isinstance(v, str) else v)


def to_py(val):
    # convert pandas/numpy scalars to native Python or None
    if pd.isna(val):
        return None
    if isinstance(val, (np.integer, np.floating, np.bool_)):
        return val.item()
    return val


def is_valid_uuid_str(v) -> bool:
    try:
        if pd.isna(v):
            return False
    except Exception:
        pass
    try:
        uuid.UUID(str(v).strip())
        return True
    except Exception:
        return False


def ensure_uuid_str(val) -> str:
    # treat None/NaN/''/'nan'/'none'/'null' as missing; validate others
    if pd.isna(val):
        return str(uuid.uuid4())
    s = str(val).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(s))  # normalize canonical form
    except Exception:
        return str(uuid.uuid4())

# ---- main ----


def lambda_handler(event, context):
    try:
        # 1) Event → bucket/key
        record = event["Records"][0]
        bucket = record["s3"]["bucket"]["name"]
        key = record["s3"]["object"]["key"]
        print(f"Bucket={bucket} Key={key}")

        # 2) Read CSV
        obj = s3.get_object(Bucket=bucket, Key=key)
        body = obj["Body"].read()
        df = pd.read_csv(BytesIO(body))
        rows_in = len(df)
        print(f"Loaded {rows_in} rows, {len(df.columns)} cols")

        # 3) Standardize headers
        df.columns = [re.sub(r"\s+", " ", c.strip()) for c in df.columns]

        # Ensure required columns exist
        required = [
            "Customer Name", "State", "Product", "Units Sold", "Unit Price",
            "Total Sale", "Sale Date", "Sales Channel", "Order ID"
        ]
        for col in required:
            if col not in df.columns:
                df[col] = np.nan

        # 4) Trim/normalize string columns
        for col in ["Customer Name", "State", "Product", "Sales Channel", "Order ID"]:
            df[col] = normalize_spaces(df[col])

        # Product/State casing; Sales Channel default
        df["Product"] = df["Product"].str.title()
        df["State"] = df["State"].str.title()
        df["Sales Channel"] = df["Sales Channel"].apply(
            lambda x: "unknown" if (pd.isna(x) or str(
                x).strip() == "") else str(x).strip()
        )

        # 5) Numeric coercion + rules
        df["Unit Price"] = coerce_numeric(df["Unit Price"])
        df["Units Sold"] = coerce_numeric(df["Units Sold"])
        df["Total Sale"] = coerce_numeric(df["Total Sale"])

        # Drop rows with no Unit Price
        before_drop = len(df)
        df = df[~df["Unit Price"].isna()].copy()
        dropped_no_price = before_drop - len(df)

        # Fill missing Units Sold with 1
        filled_units = int(df["Units Sold"].isna().sum())
        df.loc[df["Units Sold"].isna(), "Units Sold"] = 1

        # Compute Total Sale where missing
        need_total = df["Total Sale"].isna()
        computed_total = int(need_total.sum())
        df.loc[need_total, "Total Sale"] = df.loc[need_total,
                                                  "Units Sold"] * df.loc[need_total, "Unit Price"]

        # 6) Dates
        df["Sale Date"] = pd.to_datetime(
            # DATE column supports NULL
            df["Sale Date"], errors="coerce").dt.date

        # 7) Order ID: normalize/repair, then de-dup by Order ID
        before_valid_mask = df["Order ID"].apply(is_valid_uuid_str)
        df["Order ID"] = df["Order ID"].apply(ensure_uuid_str)
        gen_ids = int((~before_valid_mask).sum())

        before = len(df)
        df = (
            df.sort_values("Sale Date", na_position="last")
              .drop_duplicates(subset=["Order ID"], keep="last")
              .reset_index(drop=True)
        )
        removed_dups = before - len(df)
        print(
            f"Generated/Repaired {gen_ids} Order IDs; removed {removed_dups} duplicate IDs")

        # 8) Flags
        df["processed"] = True
        df["row_number"] = range(1, len(df) + 1)

        # 9) Write cleaned CSV
        out_key = "curated/" + \
            key.split("/")[-1].replace(".csv", "_cleaned.csv")
        out_buf = BytesIO()
        df.to_csv(out_buf, index=False)
        s3.put_object(Bucket=bucket, Key=out_key, Body=out_buf.getvalue())
        print(f"Wrote cleaned CSV → s3://{bucket}/{out_key}")

        # 10) Insert into Postgres (bulk)
        secret_arn = os.environ["SECRET_ARN"]
        creds = get_db_credentials(secret_arn)
        conn = psycopg2.connect(
            host=creds["host"],
            dbname=creds["dbname"],
            user=creds["username"],
            password=creds["password"],
            port=int(creds["port"])
        )
        cur = conn.cursor()

        # Prepare rows
        records = []
        for _, r in df.iterrows():
            rec = (
                to_py(r["Customer Name"]),
                to_py(r["State"]),
                to_py(r["Product"]),
                to_py(r["Units Sold"]),
                to_py(r["Unit Price"]),
                to_py(r["Total Sale"]),
                r["Sale Date"],  # already Python date or None
                to_py(r["Sales Channel"]),
                to_py(r["Order ID"]),  # guaranteed valid UUID string
                True,
                int(r["row_number"]),
            )
            records.append(rec)

        sql = """
            INSERT INTO sales (
                customer_name, state, product, units_sold, unit_price, total_sale,
                sale_date, sales_channel, order_id, processed, row_number
            ) VALUES %s
            ON CONFLICT (order_id) DO NOTHING
        """
        if records:
            execute_values(cur, sql, records, page_size=1000)
        conn.commit()
        cur.close()
        conn.close()

        inserted = len(records)
        summary = {
            "rows_in": rows_in,
            "dropped_no_price": dropped_no_price,
            "filled_units": filled_units,
            "computed_total": computed_total,
            "generated_order_ids": gen_ids,
            "removed_duplicate_ids": removed_dups,
            "cleaned_csv_key": out_key,
            "insert_attempted": inserted
        }
        print(summary)

        return {
            "statusCode": 200,
            "summary": summary
        }

    except Exception as e:
        print("ERROR during Lambda execution:", str(e))
        raise
