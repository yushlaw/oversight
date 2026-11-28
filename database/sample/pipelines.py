"""ETL/ELT processes and transformation jobs, with column-level mappings.

Each job writes one or more targets. A target carries the FROM / JOIN / WHERE
clauses and a list of column mappings:

    (target_column, sql_expression, [source "asset.COLUMN", ...], kind)

From these the seeder derives
  * table-level lineage edges (inputs -> job -> outputs),
  * column-level lineage rows,
  * the columns a job depends on through joins and filters, and
  * the SQL text shown in the UI,
so the SQL a user reads and the lineage they see can never disagree.
"""
from __future__ import annotations

D = dict


def m(target: str, expr: str, sources: list[str], kind: str) -> tuple:
    return (target, expr, sources, kind)


def dr(target: str, expr: str, source: str) -> tuple:
    """Direct, unmodified column move."""
    return (target, expr, [source], "Direct")


JOBS = [
    # =================================================================== ingestion (ETL / ELT)
    D(id="etl_customer", name="Customer_ETL", tech="etl_customer_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 01:30 UTC", domain="customer", owner="david.kim",
      duration=742, run_h=3,
      desc="Conforms core banking party records with CRM contact and segmentation attributes into the customer golden record.",
      targets=[D(asset="customer_master",
        frm="FROM CBS_PROD.CORE.CUSTOMER c\nLEFT JOIN CRM_PROD.SALES.CONTACT_PROFILE p\n       ON p.CBS_CUSTOMER_REF = c.CUST_ID",
        joins=["p.CBS_CUSTOMER_REF = c.CUST_ID"], where="c.STATUS_CD <> 'X'",
        refs=[("st_crm_contact.CBS_CUSTOMER_REF", "join"), ("st_cbs_customer.CUST_ID", "join"), ("st_cbs_customer.STATUS_CD", "filter")],
        maps=[
            m("CUSTOMER_ID", "CAST(c.CUST_ID AS VARCHAR(20))", ["st_cbs_customer.CUST_ID"], "Cast"),
            m("FULL_NAME", "INITCAP(TRIM(c.FIRST_NM) || ' ' || TRIM(c.LAST_NM))", ["st_cbs_customer.FIRST_NM", "st_cbs_customer.LAST_NM"], "Derivation"),
            m("DATE_OF_BIRTH", "TRY_TO_DATE(c.BIRTH_DT, 'YYYYMMDD')", ["st_cbs_customer.BIRTH_DT"], "Conversion"),
            m("NATIONAL_ID", "UPPER(TRIM(c.NATL_ID))", ["st_cbs_customer.NATL_ID"], "Derivation"),
            m("CUSTOMER_TYPE", "CASE c.CUST_TYPE_CD WHEN 'I' THEN 'INDIVIDUAL' WHEN 'C' THEN 'CORPORATE' ELSE 'UNKNOWN' END", ["st_cbs_customer.CUST_TYPE_CD"], "Conditional"),
            dr("COUNTRY_CODE", "c.CNTRY_CD", "st_cbs_customer.CNTRY_CD"),
            m("EMAIL", "LOWER(TRIM(p.EMAIL_ADDR))", ["st_crm_contact.EMAIL_ADDR"], "Derivation"),
            m("CUSTOMER_SEGMENT", "COALESCE(p.SEGMENT, 'UNSEGMENTED')", ["st_crm_contact.SEGMENT"], "Derivation"),
            dr("RELATIONSHIP_MANAGER_ID", "p.RM_EMPLOYEE_ID", "st_crm_contact.RM_EMPLOYEE_ID"),
            dr("ONBOARDING_DATE", "c.OPEN_DT", "st_cbs_customer.OPEN_DT"),
            m("CUSTOMER_STATUS", "CASE c.STATUS_CD WHEN 'A' THEN 'ACTIVE' WHEN 'D' THEN 'DORMANT' ELSE 'CLOSED' END", ["st_cbs_customer.STATUS_CD"], "Conditional"),
            m("LOAD_TS", "CURRENT_TIMESTAMP()", [], "System"),
        ])]),

    D(id="etl_account", name="Account_ETL", tech="etl_account_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 01:45 UTC", domain="retail", owner="oliver.bennett",
      duration=1118, run_h=4,
      desc="Loads deposit and current accounts from core banking with conformed status codes.",
      targets=[D(asset="account_master",
        frm="FROM CBS_PROD.CORE.ACCOUNT a", joins=[], where="a.OPEN_DT IS NOT NULL", refs=[("st_cbs_account.OPEN_DT", "filter")],
        maps=[
            m("ACCOUNT_ID", "TRIM(a.ACCT_NO)", ["st_cbs_account.ACCT_NO"], "Derivation"),
            m("CUSTOMER_ID", "CAST(a.CUST_ID AS VARCHAR(20))", ["st_cbs_account.CUST_ID"], "Cast"),
            dr("PRODUCT_CODE", "a.PROD_CD", "st_cbs_account.PROD_CD"),
            dr("BRANCH_CODE", "a.BRANCH_CD", "st_cbs_account.BRANCH_CD"),
            dr("CURRENCY_CODE", "a.CCY_CD", "st_cbs_account.CCY_CD"),
            dr("OPEN_DATE", "a.OPEN_DT", "st_cbs_account.OPEN_DT"),
            dr("CLOSE_DATE", "a.CLOSE_DT", "st_cbs_account.CLOSE_DT"),
            m("LEDGER_BALANCE", "ROUND(a.LEDGER_BAL, 2)", ["st_cbs_account.LEDGER_BAL"], "Derivation"),
            m("ACCOUNT_STATUS", "CASE a.ACCT_STATUS WHEN 'A' THEN 'ACTIVE' WHEN 'D' THEN 'DORMANT' ELSE 'CLOSED' END", ["st_cbs_account.ACCT_STATUS"], "Conditional"),
        ])]),

    D(id="etl_txn", name="Transaction_ETL", tech="etl_transaction_hourly", type="ETL Process",
      engine="Apache Spark", schedule="Hourly · :10", domain="retail", owner="oliver.bennett",
      duration=1960, run_h=1,
      desc="Unions core banking postings and card clearing records into one signed, typed transaction fact and resolves the owning customer.",
      targets=[D(asset="transaction_fact",
        joins=["am.ACCOUNT_ID = TRIM(t.ACCT_NO)", "am.ACCOUNT_ID = k.LINKED_ACCT_NO"],
        where="t.TXN_TS >= :watermark  /* and */  k.AUTH_TS >= :watermark",
        refs=[("account_master.ACCOUNT_ID", "join"), ("st_cbs_txn.ACCT_NO", "join"), ("st_cards_txn.LINKED_ACCT_NO", "join"),
              ("st_cbs_txn.TXN_TS", "filter"), ("st_cards_txn.AUTH_TS", "filter")],
        sql="""INSERT INTO EDW_PROD.CORE.TRANSACTION_FACT
SELECT
    'CBS-' || t.TXN_ID                                   AS TRANSACTION_ID,
    TRIM(t.ACCT_NO)                                      AS ACCOUNT_ID,
    am.CUSTOMER_ID                                       AS CUSTOMER_ID,
    t.TXN_TS                                             AS TRANSACTION_TS,
    CAST(t.TXN_TS AS DATE)                               AS TRANSACTION_DATE,
    CASE WHEN t.DR_CR_IND = 'D'
         THEN -ABS(t.TXN_AMT) ELSE ABS(t.TXN_AMT) END    AS AMOUNT,
    t.DR_CR_IND                                          AS DEBIT_CREDIT_FLAG,
    REF.DECODE_TXN_TYPE(t.TXN_TYPE_CD)                   AS TRANSACTION_TYPE,
    REF.DECODE_CHANNEL(t.CHANNEL_CD)                     AS CHANNEL,
    t.CCY_CD                                             AS CURRENCY_CODE,
    'CBS'                                                AS SOURCE_SYSTEM
FROM CBS_PROD.CORE.TXN_JOURNAL t
JOIN EDW_PROD.CORE.ACCOUNT_MASTER am
  ON am.ACCOUNT_ID = TRIM(t.ACCT_NO)
WHERE t.TXN_TS >= :watermark

UNION ALL

SELECT
    'CRD-' || k.CARD_TXN_ID, k.LINKED_ACCT_NO, am.CUSTOMER_ID,
    k.AUTH_TS, CAST(k.AUTH_TS AS DATE), -ABS(k.BILLING_AMT),
    'D', 'CARD PURCHASE', 'CARD', am.CURRENCY_CODE, 'CARDS'
FROM CARDS_PROD.CMS.CARD_TXN k
JOIN EDW_PROD.CORE.ACCOUNT_MASTER am
  ON am.ACCOUNT_ID = k.LINKED_ACCT_NO
WHERE k.AUTH_TS >= :watermark;""",
        maps=[
            m("TRANSACTION_ID", "'CBS-' || t.TXN_ID\nUNION ALL  'CRD-' || k.CARD_TXN_ID", ["st_cbs_txn.TXN_ID", "st_cards_txn.CARD_TXN_ID"], "Derivation"),
            m("ACCOUNT_ID", "TRIM(t.ACCT_NO)\nUNION ALL  k.LINKED_ACCT_NO", ["st_cbs_txn.ACCT_NO", "st_cards_txn.LINKED_ACCT_NO"], "Derivation"),
            m("CUSTOMER_ID", "am.CUSTOMER_ID", ["account_master.CUSTOMER_ID"], "Lookup"),
            m("TRANSACTION_TS", "t.TXN_TS\nUNION ALL  k.AUTH_TS", ["st_cbs_txn.TXN_TS", "st_cards_txn.AUTH_TS"], "Direct"),
            m("TRANSACTION_DATE", "CAST(t.TXN_TS AS DATE)\nUNION ALL  CAST(k.AUTH_TS AS DATE)", ["st_cbs_txn.TXN_TS", "st_cards_txn.AUTH_TS"], "Cast"),
            m("AMOUNT", "CASE WHEN t.DR_CR_IND = 'D' THEN -ABS(t.TXN_AMT) ELSE ABS(t.TXN_AMT) END\nUNION ALL  -ABS(k.BILLING_AMT)", ["st_cbs_txn.TXN_AMT", "st_cbs_txn.DR_CR_IND", "st_cards_txn.BILLING_AMT"], "Conditional"),
            dr("DEBIT_CREDIT_FLAG", "t.DR_CR_IND", "st_cbs_txn.DR_CR_IND"),
            m("TRANSACTION_TYPE", "REF.DECODE_TXN_TYPE(t.TXN_TYPE_CD)", ["st_cbs_txn.TXN_TYPE_CD"], "Lookup"),
            m("CHANNEL", "REF.DECODE_CHANNEL(t.CHANNEL_CD)", ["st_cbs_txn.CHANNEL_CD"], "Lookup"),
            m("CURRENCY_CODE", "t.CCY_CD\nUNION ALL  am.CURRENCY_CODE", ["st_cbs_txn.CCY_CD", "account_master.CURRENCY_CODE"], "Direct"),
            m("SOURCE_SYSTEM", "'CBS'  UNION ALL  'CARDS'", [], "System"),
        ])]),

    D(id="etl_loan_orig", name="Loan_Origination_ETL", tech="etl_loan_origination_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 02:10 UTC", domain="lending", owner="oliver.bennett",
      duration=388, run_h=6,
      desc="Loads loan applications and derives time-to-decision.",
      targets=[D(asset="loan_application",
        frm="FROM LOS_PROD.ORIG.APPLICATION a", joins=[], where="a.APP_STATUS <> 'DRAFT'", refs=[("st_los_app.APP_STATUS", "filter")],
        maps=[
            m("APPLICATION_ID", "'APP-' || LPAD(CAST(a.APP_ID AS VARCHAR), 10, '0')", ["st_los_app.APP_ID"], "Derivation"),
            m("CUSTOMER_ID", "CAST(a.APPLICANT_CUST_ID AS VARCHAR(20))", ["st_los_app.APPLICANT_CUST_ID"], "Cast"),
            dr("PRODUCT_CODE", "a.PRODUCT_CODE", "st_los_app.PRODUCT_CODE"),
            dr("REQUESTED_AMOUNT", "a.REQUESTED_AMT", "st_los_app.REQUESTED_AMT"),
            m("APPLICATION_STATUS", "UPPER(a.APP_STATUS)", ["st_los_app.APP_STATUS"], "Derivation"),
            m("SUBMITTED_DATE", "CAST(a.SUBMIT_DT AS DATE)", ["st_los_app.SUBMIT_DT"], "Cast"),
            m("DECISION_DATE", "CAST(a.DECISION_DT AS DATE)", ["st_los_app.DECISION_DT"], "Cast"),
            dr("CREDIT_SCORE", "a.CREDIT_SCORE", "st_los_app.CREDIT_SCORE"),
            dr("BRANCH_CODE", "a.BRANCH_CODE", "st_los_app.BRANCH_CODE"),
            m("TIME_TO_DECISION_DAYS", "DATEDIFF('day', a.SUBMIT_DT, a.DECISION_DT)", ["st_los_app.SUBMIT_DT", "st_los_app.DECISION_DT"], "Derivation"),
        ])]),

    D(id="etl_loan_serv", name="Loan_Servicing_ETL", tech="etl_loan_servicing_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 02:30 UTC", domain="lending", owner="oliver.bennett",
      duration=604, run_h=5,
      desc="Loads booked loan contracts and derives the delinquency bucket from days past due.",
      targets=[D(asset="loan_account",
        frm="FROM LMS_PROD.SERV.LOAN_CONTRACT l", joins=[], where="l.LOAN_STATUS <> 'CANCELLED'", refs=[("st_lms_loan.LOAN_STATUS", "filter")],
        maps=[
            dr("LOAN_ID", "l.LOAN_NO", "st_lms_loan.LOAN_NO"),
            m("CUSTOMER_ID", "CAST(l.CUST_ID AS VARCHAR(20))", ["st_lms_loan.CUST_ID"], "Cast"),
            m("APPLICATION_ID", "'APP-' || LPAD(CAST(l.ORIG_APP_ID AS VARCHAR), 10, '0')", ["st_lms_loan.ORIG_APP_ID"], "Derivation"),
            dr("PRINCIPAL_AMOUNT", "l.PRINCIPAL_AMT", "st_lms_loan.PRINCIPAL_AMT"),
            dr("OUTSTANDING_BALANCE", "l.OUTSTANDING_BAL", "st_lms_loan.OUTSTANDING_BAL"),
            m("INTEREST_RATE", "l.INT_RATE / 100", ["st_lms_loan.INT_RATE"], "Derivation"),
            dr("CURRENCY_CODE", "l.CCY_CD", "st_lms_loan.CCY_CD"),
            dr("DAYS_PAST_DUE", "l.DAYS_PAST_DUE", "st_lms_loan.DAYS_PAST_DUE"),
            m("DELINQUENCY_BUCKET", "CASE WHEN l.DAYS_PAST_DUE = 0 THEN 'CURRENT' WHEN l.DAYS_PAST_DUE <= 30 THEN '1-30' WHEN l.DAYS_PAST_DUE <= 90 THEN '31-90' ELSE '90+' END", ["st_lms_loan.DAYS_PAST_DUE"], "Conditional"),
            dr("MATURITY_DATE", "l.MATURITY_DT", "st_lms_loan.MATURITY_DT"),
            m("LOAN_STATUS", "UPPER(l.LOAN_STATUS)", ["st_lms_loan.LOAN_STATUS"], "Derivation"),
        ])]),

    D(id="etl_collateral", name="Collateral_ETL", tech="etl_collateral_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 02:40 UTC", domain="lending", owner="oliver.bennett",
      duration=41, run_h=2, status="Failed",
      failure="ORA-00904: \"C\".\"COLL_VALUE_AMT\": invalid identifier — the source column was renamed to COLLATERAL_VALUE in LMS release 24.3. Six consecutive runs have failed.",
      desc="Loads collateral items and valuations from loan servicing. Failing since the LMS 24.3 release renamed a source column.",
      targets=[D(asset="collateral_register",
        frm="FROM LMS_PROD.SERV.COLLATERAL c", joins=[], where="c.VALUATION_DT IS NOT NULL", refs=[("st_lms_collateral.VALUATION_DT", "filter")],
        maps=[
            dr("COLLATERAL_ID", "c.COLL_ID", "st_lms_collateral.COLL_ID"),
            dr("LOAN_ID", "c.LOAN_NO", "st_lms_collateral.LOAN_NO"),
            m("COLLATERAL_TYPE", "REF.DECODE_COLLATERAL_TYPE(c.COLL_TYPE_CD)", ["st_lms_collateral.COLL_TYPE_CD"], "Lookup"),
            m("COLLATERAL_VALUE", "c.COLL_VALUE_AMT   -- column no longer exists in the source", ["st_lms_collateral.COLLATERAL_VALUE"], "Direct"),
            dr("VALUATION_DATE", "c.VALUATION_DT", "st_lms_collateral.VALUATION_DT"),
            dr("CURRENCY_CODE", "c.CCY_CD", "st_lms_collateral.CCY_CD"),
        ])]),

    D(id="etl_payment", name="Payments_ELT", tech="elt_payments_hourly", type="ETL Process",
      engine="Fivetran + dbt", schedule="Hourly · :20", domain="payments", owner="david.kim",
      duration=526, run_h=1,
      desc="Replicates payment orders from the Payments Hub and flags cross-border payments.",
      targets=[D(asset="payment_transaction",
        frm="FROM PAYHUB_PROD.PAY.PAYMENT_ORDER p", joins=[], where="p.STATUS <> 'DRAFT'", refs=[("st_pay_order.STATUS", "filter")],
        maps=[
            m("PAYMENT_ID", "CAST(p.PAYMENT_ID AS VARCHAR(36))", ["st_pay_order.PAYMENT_ID"], "Cast"),
            dr("DEBTOR_ACCOUNT", "p.DEBTOR_ACCT", "st_pay_order.DEBTOR_ACCT"),
            dr("CREDITOR_ACCOUNT", "p.CREDITOR_ACCT", "st_pay_order.CREDITOR_ACCT"),
            dr("AMOUNT", "p.AMOUNT", "st_pay_order.AMOUNT"),
            dr("CURRENCY_CODE", "p.CURRENCY", "st_pay_order.CURRENCY"),
            dr("VALUE_DATE", "p.VALUE_DATE", "st_pay_order.VALUE_DATE"),
            dr("PAYMENT_SCHEME", "p.PAYMENT_SCHEME", "st_pay_order.PAYMENT_SCHEME"),
            m("PAYMENT_STATUS", "UPPER(p.STATUS)", ["st_pay_order.STATUS"], "Derivation"),
            dr("CREDITOR_COUNTRY", "p.CREDITOR_COUNTRY", "st_pay_order.CREDITOR_COUNTRY"),
            m("IS_CROSS_BORDER", "COALESCE(p.CREDITOR_COUNTRY, 'XX') NOT IN (SELECT COUNTRY_CODE FROM REF.HOME_MARKETS)", ["st_pay_order.CREDITOR_COUNTRY"], "Conditional"),
        ])]),

    D(id="etl_gl", name="GL_ETL", tech="etl_general_ledger_daily", type="ETL Process",
      engine="SAP Data Services", schedule="Daily · 03:00 UTC", domain="finance", owner="david.kim",
      duration=2240, run_h=7,
      desc="Extracts posted journal lines from the Finance ERP, derives fiscal period and net amount, and flags manual journals.",
      targets=[D(asset="general_ledger",
        frm="FROM ERP_FIN_PROD.GL.JOURNAL_LINE j", joins=[], where="j.POSTING_DT >= :extract_from", refs=[("st_erp_journal.POSTING_DT", "filter")],
        maps=[
            dr("JOURNAL_ID", "j.JOURNAL_ID", "st_erp_journal.JOURNAL_ID"),
            dr("JOURNAL_LINE_NO", "j.LINE_NO", "st_erp_journal.LINE_NO"),
            m("GL_ACCOUNT_CODE", "LPAD(j.GL_ACCOUNT, 10, '0')", ["st_erp_journal.GL_ACCOUNT"], "Derivation"),
            dr("COST_CENTRE", "j.COST_CENTRE", "st_erp_journal.COST_CENTRE"),
            dr("POSTING_DATE", "j.POSTING_DT", "st_erp_journal.POSTING_DT"),
            m("FISCAL_PERIOD", "TO_CHAR(j.POSTING_DT, 'YYYY-MM')", ["st_erp_journal.POSTING_DT"], "Derivation"),
            dr("DEBIT_AMOUNT", "j.DEBIT_AMT", "st_erp_journal.DEBIT_AMT"),
            dr("CREDIT_AMOUNT", "j.CREDIT_AMT", "st_erp_journal.CREDIT_AMT"),
            m("NET_AMOUNT", "COALESCE(j.DEBIT_AMT, 0) - COALESCE(j.CREDIT_AMT, 0)", ["st_erp_journal.DEBIT_AMT", "st_erp_journal.CREDIT_AMT"], "Derivation"),
            dr("CURRENCY_CODE", "j.CCY", "st_erp_journal.CCY"),
            dr("LEGAL_ENTITY", "j.ENTITY_CD", "st_erp_journal.ENTITY_CD"),
            dr("POSTED_BY", "j.POSTED_BY", "st_erp_journal.POSTED_BY"),
            m("IS_MANUAL_JOURNAL", "j.SOURCE_SYSTEM = 'MANUAL'", ["st_erp_journal.SOURCE_SYSTEM"], "Conditional"),
        ])]),

    D(id="etl_kyc", name="KYC_ELT", tech="elt_kyc_daily", type="ETL Process",
      engine="Fivetran + dbt", schedule="Daily · 03:20 UTC", domain="compliance", owner="ana.ferreira",
      duration=432, run_h=8,
      desc="Replicates due-diligence profiles and derives the review-overdue flag.",
      targets=[D(asset="kyc_customer",
        frm="FROM KYC_PROD.ONB.KYC_PROFILE k", joins=[], where=None, refs=[],
        maps=[
            m("KYC_ID", "CAST(k.KYC_ID AS VARCHAR(36))", ["st_kyc_profile.KYC_ID"], "Cast"),
            dr("CUSTOMER_ID", "k.CUSTOMER_REF", "st_kyc_profile.CUSTOMER_REF"),
            m("RISK_RATING", "UPPER(k.RISK_RATING)", ["st_kyc_profile.RISK_RATING"], "Derivation"),
            dr("PEP_FLAG", "k.PEP_FLAG", "st_kyc_profile.PEP_FLAG"),
            dr("SANCTIONS_HIT_FLAG", "k.SANCTIONS_HIT", "st_kyc_profile.SANCTIONS_HIT"),
            dr("ID_DOCUMENT_TYPE", "k.ID_DOC_TYPE", "st_kyc_profile.ID_DOC_TYPE"),
            dr("ID_DOCUMENT_NUMBER", "k.ID_DOC_NUMBER", "st_kyc_profile.ID_DOC_NUMBER"),
            dr("LAST_REVIEW_DATE", "k.LAST_REVIEW_DT", "st_kyc_profile.LAST_REVIEW_DT"),
            dr("NEXT_REVIEW_DATE", "k.NEXT_REVIEW_DT", "st_kyc_profile.NEXT_REVIEW_DT"),
            m("REVIEW_OVERDUE_FLAG", "k.NEXT_REVIEW_DT < CURRENT_DATE", ["st_kyc_profile.NEXT_REVIEW_DT"], "Conditional"),
        ])]),

    D(id="etl_aml", name="AML_Alerts_ELT", tech="elt_aml_alerts_hourly", type="ETL Process",
      engine="Fivetran + dbt", schedule="Hourly · :35", domain="compliance", owner="ana.ferreira",
      duration=188, run_h=2,
      desc="Replicates monitoring alerts and derives alert age.",
      targets=[D(asset="aml_alerts",
        frm="FROM AML_TM_PROD.TM.ALERT a", joins=[], where=None, refs=[],
        maps=[
            dr("ALERT_ID", "a.ALERT_ID", "st_aml_alert.ALERT_ID"),
            dr("CUSTOMER_ID", "a.CUSTOMER_REF", "st_aml_alert.CUSTOMER_REF"),
            dr("SCENARIO_CODE", "a.SCENARIO_CD", "st_aml_alert.SCENARIO_CD"),
            dr("ALERT_SCORE", "a.ALERT_SCORE", "st_aml_alert.ALERT_SCORE"),
            dr("CREATED_TS", "a.CREATED_TS", "st_aml_alert.CREATED_TS"),
            m("ALERT_STATUS", "UPPER(a.ALERT_STATUS)", ["st_aml_alert.ALERT_STATUS"], "Derivation"),
            dr("ASSIGNED_ANALYST", "a.ASSIGNED_ANALYST", "st_aml_alert.ASSIGNED_ANALYST"),
            m("SAR_FILED_FLAG", "a.SAR_FILED_FLG = 'Y'", ["st_aml_alert.SAR_FILED_FLG"], "Conditional"),
            m("AGE_DAYS", "DATEDIFF('day', a.CREATED_TS, CURRENT_TIMESTAMP())", ["st_aml_alert.CREATED_TS"], "Derivation"),
        ])]),

    D(id="etl_fx", name="FX_Rates_Load", tech="load_fx_rates_daily", type="ETL Process",
      engine="Kafka Connect + dbt", schedule="Daily · 06:30 UTC", domain="treasury", owner="david.kim",
      duration=96, run_h=9,
      desc="Collapses tick-level quotes from the primary feed to one end-of-day mid rate per currency pair.",
      targets=[D(asset="fx_rates",
        frm="FROM MKTDATA_FEED.RATES.FX_SPOT f", joins=[], where="f.SOURCE = 'PRIMARY'",
        tail="QUALIFY ROW_NUMBER() OVER (PARTITION BY f.CCY_PAIR, CAST(f.RATE_TS AS DATE) ORDER BY f.RATE_TS DESC) = 1",
        refs=[("st_mkt_fx.SOURCE", "filter")],
        maps=[
            dr("CURRENCY_PAIR", "f.CCY_PAIR", "st_mkt_fx.CCY_PAIR"),
            m("RATE_DATE", "CAST(f.RATE_TS AS DATE)", ["st_mkt_fx.RATE_TS"], "Cast"),
            m("BASE_CURRENCY", "SUBSTR(f.CCY_PAIR, 1, 3)", ["st_mkt_fx.CCY_PAIR"], "Derivation"),
            m("QUOTE_CURRENCY", "SUBSTR(f.CCY_PAIR, 4, 3)", ["st_mkt_fx.CCY_PAIR"], "Derivation"),
            dr("MID_RATE", "f.MID_RATE", "st_mkt_fx.MID_RATE"),
            dr("RATE_SOURCE", "f.SOURCE", "st_mkt_fx.SOURCE"),
        ])]),

    D(id="etl_reference", name="Reference_Data_Load", tech="load_reference_weekly", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Weekly · Sun 00:30 UTC", domain="retail", owner="oliver.bennett",
      duration=58, run_h=62,
      desc="Publishes mastered branch and product reference data to the warehouse.",
      targets=[
        D(asset="branch_master", frm="FROM RDM_PROD.REF.BRANCH b", joins=[], where=None, refs=[],
          maps=[
            dr("BRANCH_CODE", "b.BRANCH_CD", "st_rdm_branch.BRANCH_CD"),
            dr("BRANCH_NAME", "b.BRANCH_NM", "st_rdm_branch.BRANCH_NM"),
            dr("REGION", "b.REGION_CD", "st_rdm_branch.REGION_CD"),
            dr("COUNTRY_CODE", "b.COUNTRY_CD", "st_rdm_branch.COUNTRY_CD"),
            dr("OPEN_DATE", "b.OPEN_DT", "st_rdm_branch.OPEN_DT"),
            m("IS_ACTIVE", "b.IS_ACTIVE = 1", ["st_rdm_branch.IS_ACTIVE"], "Cast"),
          ]),
        D(asset="product_catalog", frm="FROM RDM_PROD.REF.PRODUCT p", joins=[], where=None, refs=[],
          maps=[
            dr("PRODUCT_CODE", "p.PROD_CD", "st_rdm_product.PROD_CD"),
            dr("PRODUCT_NAME", "p.PROD_NM", "st_rdm_product.PROD_NM"),
            dr("PRODUCT_FAMILY", "p.PROD_FAMILY", "st_rdm_product.PROD_FAMILY"),
            dr("PRODUCT_LINE", "p.PROD_LINE", "st_rdm_product.PROD_LINE"),
            dr("LAUNCH_DATE", "p.LAUNCH_DT", "st_rdm_product.LAUNCH_DT"),
            m("IS_ACTIVE", "p.IS_ACTIVE = 1", ["st_rdm_product.IS_ACTIVE"], "Cast"),
          ]),
      ]),

    D(id="etl_treasury", name="Treasury_Deals_ETL", tech="etl_treasury_deals_daily", type="ETL Process",
      engine="Informatica PowerCenter", schedule="Daily · 04:00 UTC", domain="treasury", owner="ana.ferreira",
      duration=143, run_h=10,
      desc="Loads open treasury deals with conformed currency and book codes.",
      targets=[D(asset="treasury_positions",
        frm="FROM TMS_PROD.TRD.DEAL_TICKET d", joins=[], where="d.MATURITY_DT >= CURRENT_DATE", refs=[("st_tms_deal.MATURITY_DT", "filter")],
        maps=[
            dr("DEAL_ID", "d.DEAL_ID", "st_tms_deal.DEAL_ID"),
            m("INSTRUMENT_TYPE", "UPPER(d.INSTRUMENT_TYPE)", ["st_tms_deal.INSTRUMENT_TYPE"], "Derivation"),
            dr("COUNTERPARTY_ID", "d.COUNTERPARTY_ID", "st_tms_deal.COUNTERPARTY_ID"),
            dr("NOTIONAL_AMOUNT", "d.NOTIONAL_AMT", "st_tms_deal.NOTIONAL_AMT"),
            dr("CURRENCY_CODE", "d.CCY", "st_tms_deal.CCY"),
            dr("TRADE_DATE", "d.TRADE_DT", "st_tms_deal.TRADE_DT"),
            dr("MATURITY_DATE", "d.MATURITY_DT", "st_tms_deal.MATURITY_DT"),
            dr("BOOK_CODE", "d.BOOK_CD", "st_tms_deal.BOOK_CD"),
        ])]),

    D(id="etl_marketing", name="Marketing_Events_ELT", tech="elt_marketing_events_daily", type="ETL Process",
      engine="Snowpipe + dbt", schedule="Daily · 05:00 UTC", domain="customer", owner="ana.ferreira",
      duration=1310, run_h=20,
      desc="Cleanses raw campaign events and resolves the customer reference where it matches the customer master.",
      targets=[D(asset="marketing_events",
        frm="FROM MKTG_RAW.EVENTS.CAMPAIGN_EVENT e", joins=[], where="e.EVENT_TYPE IS NOT NULL", refs=[("st_mktg_event.EVENT_TYPE", "filter")],
        maps=[
            dr("EVENT_ID", "e.EVENT_ID", "st_mktg_event.EVENT_ID"),
            m("CUSTOMER_ID", "NULLIF(TRIM(e.CUSTOMER_REF), '')", ["st_mktg_event.CUSTOMER_REF"], "Derivation"),
            dr("CAMPAIGN_ID", "e.CAMPAIGN_ID", "st_mktg_event.CAMPAIGN_ID"),
            m("EVENT_TYPE", "UPPER(e.EVENT_TYPE)", ["st_mktg_event.EVENT_TYPE"], "Derivation"),
            dr("EVENT_TS", "e.EVENT_TS", "st_mktg_event.EVENT_TS"),
            m("CHANNEL", "UPPER(e.CHANNEL)", ["st_mktg_event.CHANNEL"], "Derivation"),
        ])]),

    # =================================================================== transformations
    D(id="tf_sales", name="Sales_ETL", tech="etl_sales_daily", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 04:30 UTC", domain="finance", owner="ana.ferreira",
      duration=914, run_h=2,
      desc="Builds the sales fact: one row per product sale, attributed to customer, product family and the last campaign touched in the prior 30 days.",
      targets=[D(asset="fact_sales",
        frm=("FROM EDW_PROD.CORE.ACCOUNT_MASTER a\n"
             "JOIN EDW_PROD.CORE.CUSTOMER_MASTER c\n  ON c.CUSTOMER_ID = a.CUSTOMER_ID\n"
             "JOIN EDW_PROD.REFERENCE.PRODUCT_CATALOG p\n  ON p.PRODUCT_CODE = a.PRODUCT_CODE\n"
             "LEFT JOIN EDW_PROD.MARKETING.MARKETING_EVENTS m\n  ON m.CUSTOMER_ID = a.CUSTOMER_ID\n"
             " AND m.EVENT_TYPE IN ('CLICK', 'CONVERSION')\n"
             " AND m.EVENT_TS BETWEEN DATEADD('day', -30, a.OPEN_DATE) AND a.OPEN_DATE"),
        joins=["c.CUSTOMER_ID = a.CUSTOMER_ID", "p.PRODUCT_CODE = a.PRODUCT_CODE",
               "m.CUSTOMER_ID = a.CUSTOMER_ID AND m.EVENT_TS BETWEEN DATEADD('day', -30, a.OPEN_DATE) AND a.OPEN_DATE"],
        where="a.OPEN_DATE >= DATEADD('year', -5, CURRENT_DATE)\n  AND p.IS_ACTIVE",
        tail="QUALIFY ROW_NUMBER() OVER (PARTITION BY a.ACCOUNT_ID ORDER BY m.EVENT_TS DESC NULLS LAST) = 1",
        refs=[("customer_master.CUSTOMER_ID", "join"), ("account_master.CUSTOMER_ID", "join"), ("product_catalog.PRODUCT_CODE", "join"),
              ("account_master.PRODUCT_CODE", "join"), ("marketing_events.CUSTOMER_ID", "join"), ("marketing_events.EVENT_TS", "join"),
              ("marketing_events.EVENT_TYPE", "filter"), ("product_catalog.IS_ACTIVE", "filter"), ("account_master.OPEN_DATE", "filter")],
        maps=[
            m("SALE_ID", "MD5(a.ACCOUNT_ID || '|' || TO_CHAR(a.OPEN_DATE, 'YYYYMMDD'))", ["account_master.ACCOUNT_ID", "account_master.OPEN_DATE"], "Derivation"),
            m("CUSTOMER_ID", "CAST(c.CUSTOMER_ID AS VARCHAR)", ["customer_master.CUSTOMER_ID"], "Cast"),
            dr("ACCOUNT_ID", "a.ACCOUNT_ID", "account_master.ACCOUNT_ID"),
            dr("PRODUCT_CODE", "a.PRODUCT_CODE", "account_master.PRODUCT_CODE"),
            dr("BRANCH_CODE", "a.BRANCH_CODE", "account_master.BRANCH_CODE"),
            dr("SALE_DATE", "a.OPEN_DATE", "account_master.OPEN_DATE"),
            m("SALE_AMOUNT", "ROUND(a.LEDGER_BALANCE, 2)", ["account_master.LEDGER_BALANCE"], "Derivation"),
            dr("CURRENCY_CODE", "a.CURRENCY_CODE", "account_master.CURRENCY_CODE"),
            m("PRODUCT_FAMILY", "p.PRODUCT_FAMILY", ["product_catalog.PRODUCT_FAMILY"], "Lookup"),
            m("CUSTOMER_SEGMENT", "c.CUSTOMER_SEGMENT", ["customer_master.CUSTOMER_SEGMENT"], "Lookup"),
            m("CAMPAIGN_ID", "m.CAMPAIGN_ID", ["marketing_events.CAMPAIGN_ID"], "Lookup"),
            m("IS_CAMPAIGN_ATTRIBUTED", "m.CAMPAIGN_ID IS NOT NULL", ["marketing_events.CAMPAIGN_ID"], "Conditional"),
        ])]),

    D(id="tf_credit_risk", name="Credit_Risk_Transformation", tech="tf_credit_risk_exposure", type="Transformation Job",
      engine="Apache Spark", schedule="Daily · 05:15 UTC", domain="risk", owner="ana.ferreira",
      duration=1672, run_h=6,
      desc="Calculates facility-level EAD, PD, LGD, loan-to-value and IFRS 9 stage from the loan book, collateral and FX rates.",
      targets=[D(asset="credit_risk_exposure",
        frm=("FROM EDW_PROD.LENDING.LOAN_ACCOUNT l\n"
             "JOIN EDW_PROD.CORE.CUSTOMER_MASTER c\n  ON c.CUSTOMER_ID = l.CUSTOMER_ID\n"
             "LEFT JOIN (\n    SELECT LOAN_ID, SUM(COLLATERAL_VALUE) AS COLLATERAL_VALUE, MAX(COLLATERAL_TYPE) AS COLLATERAL_TYPE\n"
             "    FROM EDW_PROD.LENDING.COLLATERAL_REGISTER GROUP BY LOAN_ID\n) col\n  ON col.LOAN_ID = l.LOAN_ID\n"
             "JOIN EDW_PROD.TREASURY.FX_RATES fx\n  ON fx.BASE_CURRENCY = l.CURRENCY_CODE\n"
             " AND fx.QUOTE_CURRENCY = 'USD'\n AND fx.RATE_DATE = :reporting_date"),
        joins=["c.CUSTOMER_ID = l.CUSTOMER_ID", "col.LOAN_ID = l.LOAN_ID",
               "fx.BASE_CURRENCY = l.CURRENCY_CODE AND fx.QUOTE_CURRENCY = 'USD' AND fx.RATE_DATE = :reporting_date"],
        where="l.LOAN_STATUS <> 'CLOSED'",
        refs=[("customer_master.CUSTOMER_ID", "join"), ("loan_account.CUSTOMER_ID", "join"), ("collateral_register.LOAN_ID", "join"),
              ("fx_rates.BASE_CURRENCY", "join"), ("fx_rates.QUOTE_CURRENCY", "join"), ("fx_rates.RATE_DATE", "join"),
              ("loan_account.CURRENCY_CODE", "join"), ("loan_account.LOAN_STATUS", "filter")],
        maps=[
            m("EXPOSURE_ID", "MD5(l.LOAN_ID || '|' || :reporting_date)", ["loan_account.LOAN_ID"], "Derivation"),
            dr("LOAN_ID", "l.LOAN_ID", "loan_account.LOAN_ID"),
            dr("CUSTOMER_ID", "c.CUSTOMER_ID", "customer_master.CUSTOMER_ID"),
            m("REPORTING_DATE", ":reporting_date", [], "System"),
            m("EXPOSURE_AT_DEFAULT", "l.OUTSTANDING_BALANCE + 0.5 * GREATEST(l.PRINCIPAL_AMOUNT - l.OUTSTANDING_BALANCE, 0)", ["loan_account.OUTSTANDING_BALANCE", "loan_account.PRINCIPAL_AMOUNT"], "Derivation"),
            m("EXPOSURE_AT_DEFAULT_USD", "(l.OUTSTANDING_BALANCE + 0.5 * GREATEST(l.PRINCIPAL_AMOUNT - l.OUTSTANDING_BALANCE, 0)) * fx.MID_RATE", ["loan_account.OUTSTANDING_BALANCE", "loan_account.PRINCIPAL_AMOUNT", "fx_rates.MID_RATE"], "Conversion"),
            m("COLLATERAL_VALUE", "col.COLLATERAL_VALUE", ["collateral_register.COLLATERAL_VALUE"], "Aggregation"),
            m("LOAN_TO_VALUE", "l.OUTSTANDING_BALANCE / NULLIF(col.COLLATERAL_VALUE, 0)", ["loan_account.OUTSTANDING_BALANCE", "collateral_register.COLLATERAL_VALUE"], "Derivation"),
            m("PROBABILITY_OF_DEFAULT", "RISK.FN_PD_SCORE(l.DELINQUENCY_BUCKET, c.CUSTOMER_SEGMENT)", ["loan_account.DELINQUENCY_BUCKET", "customer_master.CUSTOMER_SEGMENT"], "Derivation"),
            m("LOSS_GIVEN_DEFAULT", "RISK.FN_LGD(col.COLLATERAL_TYPE, l.OUTSTANDING_BALANCE / NULLIF(col.COLLATERAL_VALUE, 0))", ["collateral_register.COLLATERAL_TYPE", "collateral_register.COLLATERAL_VALUE", "loan_account.OUTSTANDING_BALANCE"], "Derivation"),
            m("IFRS9_STAGE", "CASE WHEN l.DAYS_PAST_DUE > 90 THEN 3 WHEN l.DAYS_PAST_DUE > 30 THEN 2 ELSE 1 END", ["loan_account.DAYS_PAST_DUE"], "Conditional"),
            m("CUSTOMER_SEGMENT", "c.CUSTOMER_SEGMENT", ["customer_master.CUSTOMER_SEGMENT"], "Lookup"),
        ])]),

    D(id="tf_customer360", name="Customer_360_Build", tech="tf_customer_360", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 05:40 UTC", domain="customer", owner="ana.ferreira",
      duration=2105, run_h=5,
      desc="Assembles the single customer view from holdings, 90-day activity, lifetime sales and KYC risk rating.",
      targets=[D(asset="customer_360",
        frm=("FROM EDW_PROD.CORE.CUSTOMER_MASTER c\n"
             "LEFT JOIN EDW_PROD.CORE.ACCOUNT_MASTER a\n  ON a.CUSTOMER_ID = c.CUSTOMER_ID\n"
             "LEFT JOIN EDW_PROD.CORE.TRANSACTION_FACT t\n  ON t.CUSTOMER_ID = c.CUSTOMER_ID\n"
             " AND t.TRANSACTION_DATE >= DATEADD('day', -90, CURRENT_DATE)\n"
             "LEFT JOIN EDW_PROD.COMPLIANCE.KYC_CUSTOMER k\n  ON k.CUSTOMER_ID = c.CUSTOMER_ID\n"
             "LEFT JOIN EDW_PROD.SALES.FACT_SALES s\n  ON s.CUSTOMER_ID = c.CUSTOMER_ID"),
        joins=["a.CUSTOMER_ID = c.CUSTOMER_ID", "t.CUSTOMER_ID = c.CUSTOMER_ID AND t.TRANSACTION_DATE >= DATEADD('day', -90, CURRENT_DATE)",
               "k.CUSTOMER_ID = c.CUSTOMER_ID", "s.CUSTOMER_ID = c.CUSTOMER_ID"],
        where="c.CUSTOMER_STATUS <> 'CLOSED'", tail="GROUP BY c.CUSTOMER_ID, c.FULL_NAME, c.CUSTOMER_SEGMENT, k.RISK_RATING",
        refs=[("customer_master.CUSTOMER_ID", "join"), ("account_master.CUSTOMER_ID", "join"), ("transaction_fact.CUSTOMER_ID", "join"),
              ("kyc_customer.CUSTOMER_ID", "join"), ("fact_sales.CUSTOMER_ID", "join"), ("customer_master.CUSTOMER_STATUS", "filter")],
        maps=[
            dr("CUSTOMER_ID", "c.CUSTOMER_ID", "customer_master.CUSTOMER_ID"),
            dr("FULL_NAME", "c.FULL_NAME", "customer_master.FULL_NAME"),
            dr("CUSTOMER_SEGMENT", "c.CUSTOMER_SEGMENT", "customer_master.CUSTOMER_SEGMENT"),
            m("KYC_RISK_RATING", "COALESCE(k.RISK_RATING, 'NOT RATED')", ["kyc_customer.RISK_RATING"], "Lookup"),
            m("ACTIVE_ACCOUNT_COUNT", "COUNT(DISTINCT CASE WHEN a.ACCOUNT_STATUS = 'ACTIVE' THEN a.ACCOUNT_ID END)", ["account_master.ACCOUNT_ID", "account_master.ACCOUNT_STATUS"], "Aggregation"),
            m("TOTAL_BALANCE", "SUM(DISTINCT a.LEDGER_BALANCE)", ["account_master.LEDGER_BALANCE"], "Aggregation"),
            m("TXN_COUNT_90D", "COUNT(DISTINCT t.TRANSACTION_ID)", ["transaction_fact.TRANSACTION_ID"], "Aggregation"),
            m("TXN_VALUE_90D", "SUM(ABS(t.AMOUNT))", ["transaction_fact.AMOUNT"], "Aggregation"),
            m("LIFETIME_SALES_AMOUNT", "SUM(s.SALE_AMOUNT)", ["fact_sales.SALE_AMOUNT"], "Aggregation"),
            m("LAST_TRANSACTION_DATE", "MAX(t.TRANSACTION_DATE)", ["transaction_fact.TRANSACTION_DATE"], "Aggregation"),
            m("IS_ACTIVE_CUSTOMER", "MAX(t.TRANSACTION_DATE) >= DATEADD('day', -90, CURRENT_DATE)", ["transaction_fact.TRANSACTION_DATE"], "Conditional"),
        ])]),

    D(id="tf_risk_mart", name="Risk_Mart_Build", tech="tf_risk_exposure_mart", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 06:10 UTC", domain="risk", owner="ana.ferreira",
      duration=356, run_h=5,
      desc="Aggregates exposure, expected credit loss and concentration measures by segment and IFRS 9 stage.",
      targets=[D(asset="risk_exposure_mart",
        frm=("FROM EDW_PROD.RISK.CREDIT_RISK_EXPOSURE e\n"
             "LEFT JOIN (\n    SELECT SUM(RISK.FN_TO_USD(NOTIONAL_AMOUNT, CURRENCY_CODE, :reporting_date)) AS NOTIONAL_USD\n"
             "    FROM EDW_PROD.TREASURY.TREASURY_POSITIONS\n) tp ON TRUE\n"
             "LEFT JOIN (\n    SELECT CUSTOMER_SEGMENT, SUM(SALE_AMOUNT) AS NEW_VOLUME\n    FROM EDW_PROD.SALES.FACT_SALES\n"
             "    WHERE SALE_DATE >= DATEADD('day', -30, :reporting_date)\n    GROUP BY CUSTOMER_SEGMENT\n) s\n  ON s.CUSTOMER_SEGMENT = e.CUSTOMER_SEGMENT"),
        joins=["s.CUSTOMER_SEGMENT = e.CUSTOMER_SEGMENT"],
        where="e.REPORTING_DATE = :reporting_date", tail="GROUP BY e.REPORTING_DATE, e.CUSTOMER_SEGMENT, e.IFRS9_STAGE",
        refs=[("fact_sales.CUSTOMER_SEGMENT", "join"), ("fact_sales.SALE_DATE", "filter"), ("credit_risk_exposure.REPORTING_DATE", "filter")],
        maps=[
            dr("REPORTING_DATE", "e.REPORTING_DATE", "credit_risk_exposure.REPORTING_DATE"),
            dr("CUSTOMER_SEGMENT", "e.CUSTOMER_SEGMENT", "credit_risk_exposure.CUSTOMER_SEGMENT"),
            dr("IFRS9_STAGE", "e.IFRS9_STAGE", "credit_risk_exposure.IFRS9_STAGE"),
            m("TOTAL_EAD_USD", "SUM(e.EXPOSURE_AT_DEFAULT_USD)", ["credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD"], "Aggregation"),
            m("EXPECTED_CREDIT_LOSS_USD", "SUM(e.EXPOSURE_AT_DEFAULT_USD * e.PROBABILITY_OF_DEFAULT * e.LOSS_GIVEN_DEFAULT)", ["credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD", "credit_risk_exposure.PROBABILITY_OF_DEFAULT", "credit_risk_exposure.LOSS_GIVEN_DEFAULT"], "Aggregation"),
            m("AVG_PD", "SUM(e.PROBABILITY_OF_DEFAULT * e.EXPOSURE_AT_DEFAULT_USD) / NULLIF(SUM(e.EXPOSURE_AT_DEFAULT_USD), 0)", ["credit_risk_exposure.PROBABILITY_OF_DEFAULT", "credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD"], "Aggregation"),
            m("AVG_LTV", "SUM(e.LOAN_TO_VALUE * e.EXPOSURE_AT_DEFAULT_USD) / NULLIF(SUM(e.EXPOSURE_AT_DEFAULT_USD), 0)", ["credit_risk_exposure.LOAN_TO_VALUE", "credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD"], "Aggregation"),
            m("TREASURY_NOTIONAL_USD", "MAX(tp.NOTIONAL_USD)", ["treasury_positions.NOTIONAL_AMOUNT", "treasury_positions.CURRENCY_CODE"], "Aggregation"),
            m("NEW_BUSINESS_VOLUME", "MAX(s.NEW_VOLUME)", ["fact_sales.SALE_AMOUNT"], "Aggregation"),
        ])]),

    D(id="tf_finance_mart", name="Finance_Mart_Build", tech="tf_finance_reporting_mart", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 06:00 UTC", domain="finance", owner="david.kim",
      duration=1284, run_h=6,
      desc="Rolls journal lines up to period balances by entity, account and region, translates to USD and attributes sales revenue.",
      targets=[D(asset="finance_reporting_mart",
        frm=("FROM EDW_PROD.FINANCE.GENERAL_LEDGER g\n"
             "LEFT JOIN EDW_PROD.REFERENCE.BRANCH_MASTER b\n  ON b.BRANCH_CODE = SUBSTR(g.COST_CENTRE, 1, 6)\n"
             "JOIN EDW_PROD.TREASURY.FX_RATES fx\n  ON fx.BASE_CURRENCY = g.CURRENCY_CODE\n"
             " AND fx.QUOTE_CURRENCY = 'USD'\n AND fx.RATE_DATE = LAST_DAY(g.POSTING_DATE)\n"
             "LEFT JOIN (\n    SELECT TO_CHAR(SALE_DATE, 'YYYY-MM') AS FISCAL_PERIOD, BRANCH_CODE, SUM(SALE_AMOUNT) AS SALES\n"
             "    FROM EDW_PROD.SALES.FACT_SALES GROUP BY 1, 2\n) s\n  ON s.FISCAL_PERIOD = g.FISCAL_PERIOD AND s.BRANCH_CODE = b.BRANCH_CODE"),
        joins=["b.BRANCH_CODE = SUBSTR(g.COST_CENTRE, 1, 6)",
               "fx.BASE_CURRENCY = g.CURRENCY_CODE AND fx.QUOTE_CURRENCY = 'USD' AND fx.RATE_DATE = LAST_DAY(g.POSTING_DATE)",
               "s.FISCAL_PERIOD = g.FISCAL_PERIOD AND s.BRANCH_CODE = b.BRANCH_CODE"],
        where=None, tail="GROUP BY g.FISCAL_PERIOD, g.LEGAL_ENTITY, g.GL_ACCOUNT_CODE, b.REGION",
        refs=[("branch_master.BRANCH_CODE", "join"), ("general_ledger.COST_CENTRE", "join"), ("fx_rates.BASE_CURRENCY", "join"),
              ("fx_rates.QUOTE_CURRENCY", "join"), ("fx_rates.RATE_DATE", "join"), ("general_ledger.CURRENCY_CODE", "join"),
              ("general_ledger.POSTING_DATE", "join"), ("fact_sales.SALE_DATE", "join"), ("fact_sales.BRANCH_CODE", "join")],
        maps=[
            dr("FISCAL_PERIOD", "g.FISCAL_PERIOD", "general_ledger.FISCAL_PERIOD"),
            dr("LEGAL_ENTITY", "g.LEGAL_ENTITY", "general_ledger.LEGAL_ENTITY"),
            dr("GL_ACCOUNT_CODE", "g.GL_ACCOUNT_CODE", "general_ledger.GL_ACCOUNT_CODE"),
            m("REGION", "b.REGION", ["branch_master.REGION"], "Lookup"),
            m("BALANCE_LCY", "SUM(g.NET_AMOUNT)", ["general_ledger.NET_AMOUNT"], "Aggregation"),
            m("BALANCE_USD", "SUM(g.NET_AMOUNT * fx.MID_RATE)", ["general_ledger.NET_AMOUNT", "fx_rates.MID_RATE"], "Conversion"),
            m("SALES_REVENUE_USD", "MAX(s.SALES * fx.MID_RATE)", ["fact_sales.SALE_AMOUNT", "fx_rates.MID_RATE"], "Aggregation"),
            m("FX_RATE_USED", "MAX(fx.MID_RATE)", ["fx_rates.MID_RATE"], "Lookup"),
        ])]),

    D(id="tf_sales_mart", name="Sales_Mart_Build", tech="tf_sales_data_mart", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 05:30 UTC", domain="finance", owner="ana.ferreira",
      duration=298, run_h=4,
      desc="Aggregates the sales fact to month, branch and product family for performance reporting.",
      targets=[D(asset="sales_data_mart",
        frm=("FROM EDW_PROD.SALES.FACT_SALES s\n"
             "JOIN EDW_PROD.REFERENCE.BRANCH_MASTER b\n  ON b.BRANCH_CODE = s.BRANCH_CODE\n"
             "JOIN EDW_PROD.REFERENCE.PRODUCT_CATALOG p\n  ON p.PRODUCT_CODE = s.PRODUCT_CODE"),
        joins=["b.BRANCH_CODE = s.BRANCH_CODE", "p.PRODUCT_CODE = s.PRODUCT_CODE"],
        where=None, tail="GROUP BY DATE_TRUNC('month', s.SALE_DATE), s.BRANCH_CODE, s.PRODUCT_FAMILY, p.PRODUCT_LINE, b.REGION, b.BRANCH_NAME",
        refs=[("branch_master.BRANCH_CODE", "join"), ("fact_sales.BRANCH_CODE", "join"), ("product_catalog.PRODUCT_CODE", "join"), ("fact_sales.PRODUCT_CODE", "join")],
        maps=[
            m("SALE_MONTH", "DATE_TRUNC('month', s.SALE_DATE)", ["fact_sales.SALE_DATE"], "Derivation"),
            dr("BRANCH_CODE", "s.BRANCH_CODE", "fact_sales.BRANCH_CODE"),
            dr("PRODUCT_FAMILY", "s.PRODUCT_FAMILY", "fact_sales.PRODUCT_FAMILY"),
            m("PRODUCT_LINE", "p.PRODUCT_LINE", ["product_catalog.PRODUCT_LINE"], "Lookup"),
            m("REGION", "b.REGION", ["branch_master.REGION"], "Lookup"),
            m("BRANCH_NAME", "b.BRANCH_NAME", ["branch_master.BRANCH_NAME"], "Lookup"),
            m("TOTAL_SALES_AMOUNT", "SUM(s.SALE_AMOUNT)", ["fact_sales.SALE_AMOUNT"], "Aggregation"),
            m("SALES_COUNT", "COUNT(s.SALE_ID)", ["fact_sales.SALE_ID"], "Aggregation"),
            m("CAMPAIGN_ATTRIBUTED_SALES", "SUM(CASE WHEN s.IS_CAMPAIGN_ATTRIBUTED THEN s.SALE_AMOUNT ELSE 0 END)", ["fact_sales.SALE_AMOUNT", "fact_sales.IS_CAMPAIGN_ATTRIBUTED"], "Aggregation"),
        ])]),

    D(id="tf_regulatory", name="Regulatory_Reporting_Build", tech="tf_regulatory_reporting", type="Transformation Job",
      engine="Apache Spark", schedule="Monthly · BD3 02:00 UTC", domain="finance", owner="david.kim",
      duration=3120, run_h=30,
      desc="Populates regulatory templates with exposure values, risk-weighted assets and capital requirements, reconciled to the ledger.",
      targets=[D(asset="regulatory_reporting",
        frm=("FROM EDW_PROD.RISK.CREDIT_RISK_EXPOSURE e\n"
             "JOIN EDW_PROD.LENDING.LOAN_ACCOUNT l\n  ON l.LOAN_ID = e.LOAN_ID\n"
             "JOIN REG.TEMPLATE_MAPPING tm\n  ON tm.CUSTOMER_SEGMENT = e.CUSTOMER_SEGMENT\n"
             "LEFT JOIN (\n    SELECT LEGAL_ENTITY, SUM(NET_AMOUNT) AS GL_BALANCE\n    FROM EDW_PROD.FINANCE.GENERAL_LEDGER\n"
             "    WHERE FISCAL_PERIOD = TO_CHAR(:reporting_date, 'YYYY-MM')\n    GROUP BY LEGAL_ENTITY\n) g\n  ON g.LEGAL_ENTITY = tm.LEGAL_ENTITY\n"
             "LEFT JOIN (\n    SELECT SUM(NOTIONAL_AMOUNT) AS NOTIONAL FROM EDW_PROD.TREASURY.TREASURY_POSITIONS\n) tp ON TRUE"),
        joins=["l.LOAN_ID = e.LOAN_ID", "tm.CUSTOMER_SEGMENT = e.CUSTOMER_SEGMENT", "g.LEGAL_ENTITY = tm.LEGAL_ENTITY"],
        where="e.REPORTING_DATE = :reporting_date", tail="GROUP BY e.REPORTING_DATE, g.LEGAL_ENTITY, tm.TEMPLATE_CODE, tm.ROW_CODE",
        refs=[("loan_account.LOAN_ID", "join"), ("credit_risk_exposure.LOAN_ID", "join"), ("credit_risk_exposure.CUSTOMER_SEGMENT", "join"),
              ("general_ledger.FISCAL_PERIOD", "filter"), ("credit_risk_exposure.REPORTING_DATE", "filter")],
        maps=[
            dr("REPORTING_DATE", "e.REPORTING_DATE", "credit_risk_exposure.REPORTING_DATE"),
            dr("LEGAL_ENTITY", "g.LEGAL_ENTITY", "general_ledger.LEGAL_ENTITY"),
            m("TEMPLATE_CODE", "tm.TEMPLATE_CODE", [], "System"),
            m("ROW_CODE", "tm.ROW_CODE", [], "System"),
            m("EXPOSURE_VALUE", "SUM(e.EXPOSURE_AT_DEFAULT_USD)", ["credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD"], "Aggregation"),
            m("RISK_WEIGHTED_ASSETS", "SUM(e.EXPOSURE_AT_DEFAULT_USD * REG.FN_RISK_WEIGHT(e.PROBABILITY_OF_DEFAULT, e.LOSS_GIVEN_DEFAULT))", ["credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD", "credit_risk_exposure.PROBABILITY_OF_DEFAULT", "credit_risk_exposure.LOSS_GIVEN_DEFAULT"], "Aggregation"),
            m("CAPITAL_REQUIREMENT", "0.08 * SUM(e.EXPOSURE_AT_DEFAULT_USD * REG.FN_RISK_WEIGHT(e.PROBABILITY_OF_DEFAULT, e.LOSS_GIVEN_DEFAULT))", ["credit_risk_exposure.EXPOSURE_AT_DEFAULT_USD", "credit_risk_exposure.PROBABILITY_OF_DEFAULT", "credit_risk_exposure.LOSS_GIVEN_DEFAULT"], "Aggregation"),
            m("NON_PERFORMING_EXPOSURE", "SUM(CASE WHEN l.DAYS_PAST_DUE > 90 THEN l.OUTSTANDING_BALANCE ELSE 0 END)", ["loan_account.OUTSTANDING_BALANCE", "loan_account.DAYS_PAST_DUE"], "Aggregation"),
            m("TREASURY_EXPOSURE", "MAX(tp.NOTIONAL)", ["treasury_positions.NOTIONAL_AMOUNT"], "Aggregation"),
            m("GL_BALANCE", "MAX(g.GL_BALANCE)", ["general_ledger.NET_AMOUNT"], "Aggregation"),
        ])]),

    D(id="tf_aml", name="AML_Analytics_Build", tech="tf_aml_analytics_mart", type="Transformation Job",
      engine="Apache Spark", schedule="Daily · 06:20 UTC", domain="compliance", owner="ana.ferreira",
      duration=1890, run_h=7,
      desc="Builds the customer-level financial-crime profile from alerts, due-diligence data, payments and cash activity.",
      targets=[D(asset="aml_analytics_mart",
        frm=("FROM EDW_PROD.CORE.CUSTOMER_MASTER c\n"
             "LEFT JOIN EDW_PROD.COMPLIANCE.KYC_CUSTOMER k\n  ON k.CUSTOMER_ID = c.CUSTOMER_ID\n"
             "LEFT JOIN EDW_PROD.COMPLIANCE.AML_ALERTS al\n  ON al.CUSTOMER_ID = c.CUSTOMER_ID\n"
             "LEFT JOIN EDW_PROD.CORE.TRANSACTION_FACT t\n  ON t.CUSTOMER_ID = c.CUSTOMER_ID\n"
             " AND t.TRANSACTION_DATE >= DATEADD('day', -90, CURRENT_DATE)\n"
             "LEFT JOIN EDW_PROD.PAYMENTS.PAYMENT_TRANSACTION pt\n  ON pt.DEBTOR_ACCOUNT = t.ACCOUNT_ID\n"
             " AND pt.VALUE_DATE >= DATEADD('day', -90, CURRENT_DATE)"),
        joins=["k.CUSTOMER_ID = c.CUSTOMER_ID", "al.CUSTOMER_ID = c.CUSTOMER_ID",
               "t.CUSTOMER_ID = c.CUSTOMER_ID AND t.TRANSACTION_DATE >= DATEADD('day', -90, CURRENT_DATE)",
               "pt.DEBTOR_ACCOUNT = t.ACCOUNT_ID AND pt.VALUE_DATE >= DATEADD('day', -90, CURRENT_DATE)"],
        where="c.CUSTOMER_STATUS <> 'CLOSED'", tail="GROUP BY c.CUSTOMER_ID, k.RISK_RATING, k.PEP_FLAG",
        refs=[("customer_master.CUSTOMER_ID", "join"), ("kyc_customer.CUSTOMER_ID", "join"), ("aml_alerts.CUSTOMER_ID", "join"),
              ("transaction_fact.CUSTOMER_ID", "join"), ("transaction_fact.TRANSACTION_DATE", "join"), ("transaction_fact.ACCOUNT_ID", "join"),
              ("payment_transaction.DEBTOR_ACCOUNT", "join"), ("payment_transaction.VALUE_DATE", "join"), ("customer_master.CUSTOMER_STATUS", "filter")],
        maps=[
            dr("CUSTOMER_ID", "c.CUSTOMER_ID", "customer_master.CUSTOMER_ID"),
            m("KYC_RISK_RATING", "COALESCE(k.RISK_RATING, 'NOT RATED')", ["kyc_customer.RISK_RATING"], "Lookup"),
            m("PEP_FLAG", "COALESCE(k.PEP_FLAG, FALSE)", ["kyc_customer.PEP_FLAG"], "Lookup"),
            m("OPEN_ALERT_COUNT", "COUNT(DISTINCT CASE WHEN al.ALERT_STATUS IN ('OPEN', 'UNDER REVIEW') THEN al.ALERT_ID END)", ["aml_alerts.ALERT_ID", "aml_alerts.ALERT_STATUS"], "Aggregation"),
            m("ALERTS_12M", "COUNT(DISTINCT CASE WHEN al.CREATED_TS >= DATEADD('month', -12, CURRENT_DATE) THEN al.ALERT_ID END)", ["aml_alerts.ALERT_ID", "aml_alerts.CREATED_TS"], "Aggregation"),
            m("SAR_COUNT_12M", "COUNT(DISTINCT CASE WHEN al.SAR_FILED_FLAG THEN al.ALERT_ID END)", ["aml_alerts.SAR_FILED_FLAG", "aml_alerts.ALERT_ID"], "Aggregation"),
            m("CROSS_BORDER_VALUE_90D", "SUM(CASE WHEN pt.IS_CROSS_BORDER THEN pt.AMOUNT ELSE 0 END)", ["payment_transaction.AMOUNT", "payment_transaction.IS_CROSS_BORDER"], "Aggregation"),
            m("CASH_TXN_VALUE_90D", "SUM(CASE WHEN t.TRANSACTION_TYPE = 'CASH' THEN ABS(t.AMOUNT) ELSE 0 END)", ["transaction_fact.AMOUNT", "transaction_fact.TRANSACTION_TYPE"], "Aggregation"),
            m("CUSTOMER_RISK_SCORE", "COMPLIANCE.FN_CUSTOMER_RISK(k.RISK_RATING, k.PEP_FLAG, MAX(al.ALERT_SCORE))", ["kyc_customer.RISK_RATING", "kyc_customer.PEP_FLAG", "aml_alerts.ALERT_SCORE"], "Derivation"),
        ])]),

    D(id="tf_liquidity", name="Liquidity_Build", tech="tf_liquidity_mart", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 06:45 UTC", domain="treasury", owner="ana.ferreira",
      duration=264, run_h=9,
      desc="Derives daily HQLA, stressed net cash outflows and the liquidity coverage ratio by currency.",
      targets=[D(asset="liquidity_mart",
        frm=("FROM EDW_PROD.TREASURY.TREASURY_POSITIONS tp\n"
             "JOIN EDW_PROD.TREASURY.FX_RATES fx\n  ON fx.BASE_CURRENCY = tp.CURRENCY_CODE\n"
             " AND fx.QUOTE_CURRENCY = 'USD'\n AND fx.RATE_DATE = :reporting_date\n"
             "LEFT JOIN (\n    SELECT CURRENCY_CODE,\n           SUM(LEDGER_BALANCE) AS DEPOSITS,\n"
             "           SUM(LEDGER_BALANCE * REF.RUNOFF_RATE(PRODUCT_CODE)) AS OUTFLOW\n"
             "    FROM EDW_PROD.CORE.ACCOUNT_MASTER\n    WHERE ACCOUNT_STATUS = 'ACTIVE'\n    GROUP BY CURRENCY_CODE\n) a\n  ON a.CURRENCY_CODE = tp.CURRENCY_CODE"),
        joins=["fx.BASE_CURRENCY = tp.CURRENCY_CODE AND fx.QUOTE_CURRENCY = 'USD' AND fx.RATE_DATE = :reporting_date",
               "a.CURRENCY_CODE = tp.CURRENCY_CODE"],
        where="tp.MATURITY_DATE >= :reporting_date", tail="GROUP BY tp.CURRENCY_CODE",
        refs=[("fx_rates.BASE_CURRENCY", "join"), ("fx_rates.QUOTE_CURRENCY", "join"), ("fx_rates.RATE_DATE", "join"),
              ("account_master.CURRENCY_CODE", "join"), ("account_master.ACCOUNT_STATUS", "filter"), ("treasury_positions.MATURITY_DATE", "filter")],
        maps=[
            m("REPORTING_DATE", ":reporting_date", [], "System"),
            dr("CURRENCY_CODE", "tp.CURRENCY_CODE", "treasury_positions.CURRENCY_CODE"),
            m("HQLA_AMOUNT_USD", "SUM(CASE WHEN REF.IS_HQLA(tp.INSTRUMENT_TYPE) THEN tp.NOTIONAL_AMOUNT * fx.MID_RATE ELSE 0 END)", ["treasury_positions.NOTIONAL_AMOUNT", "treasury_positions.INSTRUMENT_TYPE", "fx_rates.MID_RATE"], "Aggregation"),
            m("NET_CASH_OUTFLOW_USD", "MAX(a.OUTFLOW * fx.MID_RATE)", ["account_master.LEDGER_BALANCE", "account_master.PRODUCT_CODE", "fx_rates.MID_RATE"], "Aggregation"),
            m("DEPOSIT_BALANCE_USD", "MAX(a.DEPOSITS * fx.MID_RATE)", ["account_master.LEDGER_BALANCE", "fx_rates.MID_RATE"], "Conversion"),
            m("LCR_RATIO", "SUM(CASE WHEN REF.IS_HQLA(tp.INSTRUMENT_TYPE) THEN tp.NOTIONAL_AMOUNT * fx.MID_RATE ELSE 0 END) / NULLIF(MAX(a.OUTFLOW * fx.MID_RATE), 0)", ["treasury_positions.NOTIONAL_AMOUNT", "account_master.LEDGER_BALANCE"], "Derivation"),
        ])]),

    D(id="tf_lending", name="Lending_Mart_Build", tech="tf_lending_performance_mart", type="Transformation Job",
      engine="dbt Core", schedule="Daily · 06:30 UTC", domain="lending", owner="oliver.bennett",
      duration=402, run_h=8,
      desc="Aggregates the origination funnel and portfolio quality by month, branch and product.",
      targets=[D(asset="lending_performance_mart",
        frm=("FROM EDW_PROD.LENDING.LOAN_APPLICATION ap\n"
             "JOIN EDW_PROD.CORE.CUSTOMER_MASTER c\n  ON c.CUSTOMER_ID = ap.CUSTOMER_ID\n"
             "JOIN EDW_PROD.REFERENCE.BRANCH_MASTER b\n  ON b.BRANCH_CODE = ap.BRANCH_CODE\n"
             "LEFT JOIN EDW_PROD.LENDING.LOAN_ACCOUNT l\n  ON l.APPLICATION_ID = ap.APPLICATION_ID"),
        joins=["c.CUSTOMER_ID = ap.CUSTOMER_ID", "b.BRANCH_CODE = ap.BRANCH_CODE", "l.APPLICATION_ID = ap.APPLICATION_ID"],
        where="c.CUSTOMER_STATUS <> 'CLOSED'", tail="GROUP BY DATE_TRUNC('month', ap.SUBMITTED_DATE), ap.BRANCH_CODE, ap.PRODUCT_CODE, b.REGION",
        refs=[("customer_master.CUSTOMER_ID", "join"), ("loan_application.CUSTOMER_ID", "join"), ("branch_master.BRANCH_CODE", "join"),
              ("loan_account.APPLICATION_ID", "join"), ("loan_application.APPLICATION_ID", "join"), ("customer_master.CUSTOMER_STATUS", "filter")],
        maps=[
            m("REPORTING_MONTH", "DATE_TRUNC('month', ap.SUBMITTED_DATE)", ["loan_application.SUBMITTED_DATE"], "Derivation"),
            dr("BRANCH_CODE", "ap.BRANCH_CODE", "loan_application.BRANCH_CODE"),
            dr("PRODUCT_CODE", "ap.PRODUCT_CODE", "loan_application.PRODUCT_CODE"),
            m("REGION", "b.REGION", ["branch_master.REGION"], "Lookup"),
            m("APPLICATION_COUNT", "COUNT(DISTINCT ap.APPLICATION_ID)", ["loan_application.APPLICATION_ID"], "Aggregation"),
            m("APPROVAL_RATE", "COUNT_IF(ap.APPLICATION_STATUS = 'APPROVED') / NULLIF(COUNT_IF(ap.DECISION_DATE IS NOT NULL), 0)", ["loan_application.APPLICATION_STATUS", "loan_application.DECISION_DATE"], "Aggregation"),
            m("AVG_TIME_TO_DECISION_DAYS", "AVG(ap.TIME_TO_DECISION_DAYS)", ["loan_application.TIME_TO_DECISION_DAYS"], "Aggregation"),
            m("OUTSTANDING_BALANCE", "SUM(l.OUTSTANDING_BALANCE)", ["loan_account.OUTSTANDING_BALANCE"], "Aggregation"),
            m("NPL_BALANCE", "SUM(CASE WHEN l.DAYS_PAST_DUE > 90 THEN l.OUTSTANDING_BALANCE ELSE 0 END)", ["loan_account.OUTSTANDING_BALANCE", "loan_account.DAYS_PAST_DUE"], "Aggregation"),
            m("NPL_RATIO", "SUM(CASE WHEN l.DAYS_PAST_DUE > 90 THEN l.OUTSTANDING_BALANCE ELSE 0 END) / NULLIF(SUM(l.OUTSTANDING_BALANCE), 0)", ["loan_account.OUTSTANDING_BALANCE", "loan_account.DAYS_PAST_DUE"], "Aggregation"),
        ])]),

    D(id="tf_audit_pop", name="Audit_Population_Extract", tech="audit_population_extract", type="Transformation Job",
      engine="Python · Airflow", schedule="On demand", domain="risk", owner="alex.morgan",
      duration=1540, run_h=26, lineage="Incomplete",
      desc="Internal Audit's extract of transactions, loans and journals into stratified populations for sample selection. Parts of the logic live in analyst notebooks and are not yet documented here.",
      targets=[D(asset="audit_sampling_population",
        joins=[], where="t.TRANSACTION_DATE BETWEEN :period_start AND :period_end",
        refs=[("transaction_fact.TRANSACTION_DATE", "filter"), ("general_ledger.POSTING_DATE", "filter")],
        sql="""-- Audit_Population_Extract · run on demand per engagement
INSERT INTO AUDIT_ANALYTICS.WORK.AUDIT_SAMPLING_POPULATION
WITH population AS (
    SELECT 'TRANSACTION_FACT' AS SOURCE_DATASET, t.TRANSACTION_ID AS RECORD_KEY,
           t.CUSTOMER_ID, t.AMOUNT, t.TRANSACTION_DATE AS RECORD_DATE
    FROM EDW_PROD.CORE.TRANSACTION_FACT t
    WHERE t.TRANSACTION_DATE BETWEEN :period_start AND :period_end
    UNION ALL
    SELECT 'LOAN_ACCOUNT', l.LOAN_ID, l.CUSTOMER_ID, l.OUTSTANDING_BALANCE, :period_end
    FROM EDW_PROD.LENDING.LOAN_ACCOUNT l
    UNION ALL
    SELECT 'GENERAL_LEDGER', g.JOURNAL_ID || '-' || g.JOURNAL_LINE_NO, NULL, g.NET_AMOUNT, g.POSTING_DATE
    FROM EDW_PROD.FINANCE.GENERAL_LEDGER g
    WHERE g.POSTING_DATE BETWEEN :period_start AND :period_end
)
SELECT
    MD5(SOURCE_DATASET || '|' || RECORD_KEY)                              AS POPULATION_ID,
    SOURCE_DATASET, RECORD_KEY, CUSTOMER_ID, AMOUNT, RECORD_DATE,
    NTILE(5) OVER (PARTITION BY SOURCE_DATASET ORDER BY ABS(AMOUNT))      AS RISK_STRATUM,
    CURRENT_TIMESTAMP()                                                   AS EXTRACT_TS
FROM population;""",
        maps=[
            m("POPULATION_ID", "MD5(SOURCE_DATASET || '|' || RECORD_KEY)", ["transaction_fact.TRANSACTION_ID", "loan_account.LOAN_ID", "general_ledger.JOURNAL_ID"], "Derivation"),
            m("SOURCE_DATASET", "'TRANSACTION_FACT' | 'LOAN_ACCOUNT' | 'GENERAL_LEDGER'", [], "System"),
            m("RECORD_KEY", "t.TRANSACTION_ID\nUNION ALL  l.LOAN_ID\nUNION ALL  g.JOURNAL_ID || '-' || g.JOURNAL_LINE_NO", ["transaction_fact.TRANSACTION_ID", "loan_account.LOAN_ID", "general_ledger.JOURNAL_ID", "general_ledger.JOURNAL_LINE_NO"], "Derivation"),
            m("CUSTOMER_ID", "t.CUSTOMER_ID\nUNION ALL  l.CUSTOMER_ID", ["transaction_fact.CUSTOMER_ID", "loan_account.CUSTOMER_ID"], "Direct"),
            m("AMOUNT", "t.AMOUNT\nUNION ALL  l.OUTSTANDING_BALANCE\nUNION ALL  g.NET_AMOUNT", ["transaction_fact.AMOUNT", "loan_account.OUTSTANDING_BALANCE", "general_ledger.NET_AMOUNT"], "Direct"),
            m("RECORD_DATE", "t.TRANSACTION_DATE\nUNION ALL  g.POSTING_DATE", ["transaction_fact.TRANSACTION_DATE", "general_ledger.POSTING_DATE"], "Direct"),
            m("RISK_STRATUM", "NTILE(5) OVER (PARTITION BY SOURCE_DATASET ORDER BY ABS(AMOUNT))", ["transaction_fact.AMOUNT", "loan_account.OUTSTANDING_BALANCE", "general_ledger.NET_AMOUNT"], "Derivation"),
            m("EXTRACT_TS", "CURRENT_TIMESTAMP()", [], "System"),
        ])]),

    D(id="tf_legacy_seg", name="Legacy_Segmentation_Job", tech="job_customer_segment_legacy", type="Transformation Job",
      engine="SAS 9.4", schedule="Disabled", domain="customer", owner="oliver.bennett",
      duration=0, run_h=4580, status="Disabled", lineage="Missing",
      failure="Job disabled when the scoring model was retired. Its output table is still present and has no documented owner.",
      desc="Retired SAS job that scored customers into legacy segments. Disabled; the transformation logic was never documented.",
      targets=[D(asset="customer_segment_legacy", partial=True,   # logic was never fully documented
        frm="FROM EDW_PROD.CORE.CUSTOMER_MASTER c", joins=[], where=None, refs=[],
        maps=[
            dr("CUSTOMER_ID", "c.CUSTOMER_ID", "customer_master.CUSTOMER_ID"),
            m("SEGMENT_CODE", "/* undocumented SAS scoring macro */ %SEGMENT(c.CUSTOMER_SEGMENT)", ["customer_master.CUSTOMER_SEGMENT"], "Derivation"),
        ])]),
]

# Table-level edges whose dependency is not healthy: (source, target) -> (status, note)
EDGE_STATUS = {
    ("st_lms_collateral", "etl_collateral"): ("broken", "Source column COLL_VALUE_AMT was renamed to COLLATERAL_VALUE in LMS release 24.3; the mapping no longer resolves."),
    ("etl_collateral", "collateral_register"): ("broken", "No successful load for 6 days — Collateral_ETL is failing."),
    ("collateral_register", "tf_credit_risk"): ("stale", "Credit_Risk_Transformation is reading collateral valuations that are 6 days old."),
    ("customer_master", "tf_legacy_seg"): ("broken", "Legacy_Segmentation_Job is disabled; this dependency is no longer exercised."),
    ("tf_legacy_seg", "customer_segment_legacy"): ("broken", "Output has not been refreshed since the job was disabled."),
}
