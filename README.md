# AWS Serverless Data Lake — ETL to Warehouse

![Architecture](architecture/diagram.png)

## Description

This project demonstrates a compact and simplified architecture pattern combining serverless data lake ingestion with an RDS-based warehouse. It’s designed as a reminder and reference for working with modern **data lake architectures** using AWS-native tools.

At a high level:

- **Amazon S3** is used as the lake (with `raw/` and `curated/` zones)
- **AWS Lambda (Python + Pandas)** performs ETL processing
- **Amazon RDS (PostgreSQL)** acts as a lightweight warehouse
- **Secrets Manager** and **CloudWatch** handle credentials and observability

## Goal

To showcase an event-driven data lake/ETL pipeline that is:

- Modular and secure
- Fully serverless (low-maintenance)
- Easily extendable (e.g., toward Snowflake or Glue)

## Example Use Case

This pattern is ideal for teams receiving frequent CSV exports (e.g., orders, CRM data, sales reports) and looking to automate ingestion into a queryable warehouse:

> _Vendor uploads CSV → Lambda ETL triggered → Cleaned data stored and inserted into RDS → Ready for analysis_

This setup minimizes operational overhead while providing strong observability and security.

## Next Steps

- **Swap RDS for Snowflake**

  - Use Snowflake's Python connector for scalable ingestion

- **Swap Lambda for AWS Glue**
  - Replace Lambda by Glue
  - Replace Pandas with PySpark
