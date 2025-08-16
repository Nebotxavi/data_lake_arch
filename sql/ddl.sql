CREATE OR REPLACE FUNCTION sales_create_table()
RETURNS void
LANGUAGE plpgsql
AS $$
BEGIN
  CREATE TABLE IF NOT EXISTS sales (
    customer_name  TEXT,
    state          TEXT,
    product        TEXT,
    units_sold     NUMERIC,
    unit_price     NUMERIC,
    total_sale     NUMERIC,
    sale_date      DATE,
    sales_channel  TEXT,
    order_id       UUID PRIMARY KEY,
    processed      BOOLEAN,
    row_number     INTEGER
  );
END;
$$;

COMMENT ON FUNCTION sales_create_table() IS 'Creates the sales table if it does not exist.';


-- 2) DROP TABLE (idempotent)
CREATE OR REPLACE FUNCTION sales_drop_table()
RETURNS void
LANGUAGE plpgsql
AS $$
BEGIN
  DROP TABLE IF EXISTS sales;
END;
$$;

COMMENT ON FUNCTION sales_drop_table() IS 'Drops the sales table if it exists.';


-- 3) CLEAR DATA (returns number of deleted rows)
CREATE OR REPLACE FUNCTION sales_clear_table()
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
  deleted_rows integer;
BEGIN
  DELETE FROM sales;
  GET DIAGNOSTICS deleted_rows = ROW_COUNT;
  RETURN deleted_rows;
END;
$$;

COMMENT ON FUNCTION sales_clear_table() IS 'Deletes all rows from sales and returns the count.';

