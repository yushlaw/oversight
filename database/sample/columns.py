"""Column definitions for every source table and dataset.

Format per line:  NAME | DATA_TYPE | flags | description
flags: pk = primary key, pii = personal data, null = nullable (space separated).
A blank description is derived from the column name by the seeder.
"""
from __future__ import annotations

COLUMNS: dict[str, str] = {
    # ------------------------------------------------------------ source tables
    "st_cbs_customer": """
        CUST_ID        | NUMBER(12)    | pk   | Core banking customer number
        FIRST_NM       | VARCHAR2(60)  | pii  | Given name as captured at onboarding
        LAST_NM        | VARCHAR2(60)  | pii  | Family name or registered company name
        BIRTH_DT       | CHAR(8)       | pii null | Date of birth in YYYYMMDD text format
        NATL_ID        | VARCHAR2(30)  | pii null | National identity or company registration number
        CUST_TYPE_CD   | CHAR(1)       |      | I = individual, C = corporate
        CNTRY_CD       | CHAR(2)       |      | ISO 3166 country of residence or incorporation
        OPEN_DT        | DATE          |      | Date the customer relationship was opened
        STATUS_CD      | CHAR(1)       |      | A = active, D = dormant, C = closed, X = test record
    """,
    "st_crm_contact": """
        CONTACT_ID        | VARCHAR(18)  | pk   | CRM contact identifier
        CBS_CUSTOMER_REF  | NUMBER(12)   |      | Core banking customer number this contact belongs to
        EMAIL_ADDR        | VARCHAR(120) | pii null | Primary e-mail address
        MOBILE_NO         | VARCHAR(20)  | pii null | Primary mobile number
        SEGMENT           | VARCHAR(30)  | null | Commercial segment assigned by the relationship team
        RM_EMPLOYEE_ID    | VARCHAR(10)  | null | Employee number of the relationship manager
        MARKETING_CONSENT | BOOLEAN      |      | Whether the customer has opted in to marketing
    """,
    "st_cbs_account": """
        ACCT_NO      | VARCHAR2(20)  | pk   | Account number
        CUST_ID      | NUMBER(12)    |      | Owning customer number
        PROD_CD      | VARCHAR2(8)   |      | Product code
        BRANCH_CD    | VARCHAR2(6)   |      | Servicing branch code
        CCY_CD       | CHAR(3)       |      | ISO 4217 account currency
        OPEN_DT      | DATE          |      | Account opening date
        CLOSE_DT     | DATE          | null | Account closure date
        LEDGER_BAL   | NUMBER(18,2)  |      | End-of-day ledger balance in account currency
        ACCT_STATUS  | CHAR(1)       |      | A = active, D = dormant, C = closed
    """,
    "st_cbs_txn": """
        TXN_ID       | NUMBER(18)    | pk   | Posting identifier
        ACCT_NO      | VARCHAR2(20)  |      | Account the posting was applied to
        TXN_TS       | TIMESTAMP     |      | Posting timestamp
        TXN_AMT      | NUMBER(18,2)  |      | Unsigned posting amount
        DR_CR_IND    | CHAR(1)       |      | D = debit, C = credit
        TXN_TYPE_CD  | VARCHAR2(6)   |      | Core banking transaction type code
        CHANNEL_CD   | VARCHAR2(4)   |      | Originating channel code
        CCY_CD       | CHAR(3)       |      | ISO 4217 transaction currency
    """,
    "st_cards_txn": """
        CARD_TXN_ID     | VARCHAR(24)   | pk   | Card transaction identifier
        CARD_NO_TOKEN   | VARCHAR(32)   | pii  | Tokenised primary account number
        LINKED_ACCT_NO  | VARCHAR(20)   |      | Settlement account linked to the card
        AUTH_TS         | TIMESTAMP     |      | Authorisation timestamp
        BILLING_AMT     | DECIMAL(18,2) |      | Amount billed in card currency
        MCC             | CHAR(4)       |      | Merchant category code
    """,
    "st_los_app": """
        APP_ID             | BIGINT        | pk   | Application sequence number
        APPLICANT_CUST_ID  | BIGINT        |      | Customer number of the primary applicant
        PRODUCT_CODE       | VARCHAR(8)    |      | Lending product applied for
        REQUESTED_AMT      | DECIMAL(18,2) |      | Amount requested
        APP_STATUS         | VARCHAR(20)   |      | Submitted, approved, declined or withdrawn
        SUBMIT_DT          | DATETIME      |      | Submission timestamp
        DECISION_DT        | DATETIME      | null | Credit decision timestamp
        CREDIT_SCORE       | INT           | null | Bureau score at application
        BRANCH_CODE        | VARCHAR(6)    |      | Originating branch
    """,
    "st_lms_loan": """
        LOAN_NO          | VARCHAR2(20)  | pk   | Loan contract number
        CUST_ID          | NUMBER(12)    |      | Borrowing customer number
        ORIG_APP_ID      | NUMBER(18)    | null | Originating application number
        PRINCIPAL_AMT    | NUMBER(18,2)  |      | Original principal
        OUTSTANDING_BAL  | NUMBER(18,2)  |      | Current outstanding balance
        INT_RATE         | NUMBER(7,4)   |      | Nominal interest rate in percent
        CCY_CD           | CHAR(3)       |      | ISO 4217 loan currency
        DAYS_PAST_DUE    | NUMBER(5)     |      | Days past due on the oldest unpaid instalment
        MATURITY_DT      | DATE          |      | Contractual maturity date
        LOAN_STATUS      | VARCHAR2(12)  |      | Performing, arrears, default, closed
    """,
    "st_lms_collateral": """
        COLL_ID           | VARCHAR2(20)  | pk   | Collateral item identifier
        LOAN_NO           | VARCHAR2(20)  |      | Loan contract secured by the item
        COLL_TYPE_CD      | VARCHAR2(6)   |      | Collateral type code
        COLLATERAL_VALUE  | NUMBER(18,2)  |      | Latest valuation. Renamed from COLL_VALUE_AMT in LMS release 24.3
        VALUATION_DT      | DATE          |      | Date of the latest valuation
        CCY_CD            | CHAR(3)       |      | ISO 4217 valuation currency
    """,
    "st_pay_order": """
        PAYMENT_ID        | UUID          | pk   | Payment order identifier
        DEBTOR_ACCT       | VARCHAR(34)   | pii  | Debtor account (IBAN or local format)
        CREDITOR_ACCT     | VARCHAR(34)   | pii  | Creditor account (IBAN or local format)
        AMOUNT            | NUMERIC(18,2) |      | Instructed amount
        CURRENCY          | CHAR(3)       |      | ISO 4217 instructed currency
        VALUE_DATE        | DATE          |      | Settlement value date
        PAYMENT_SCHEME    | VARCHAR(12)   |      | SEPA, SWIFT, FPS or INTERNAL
        STATUS            | VARCHAR(16)   |      | Lifecycle status of the order
        CREDITOR_COUNTRY  | CHAR(2)       | null | ISO 3166 country of the creditor bank
    """,
    "st_tms_deal": """
        DEAL_ID          | VARCHAR(20)   | pk   | Deal ticket number
        INSTRUMENT_TYPE  | VARCHAR(20)   |      | Deposit, repo, FX swap, bond …
        COUNTERPARTY_ID  | VARCHAR(20)   |      | Counterparty identifier
        NOTIONAL_AMT     | DECIMAL(20,2) |      | Deal notional in deal currency
        CCY              | CHAR(3)       |      | ISO 4217 deal currency
        TRADE_DT         | DATE          |      | Trade date
        MATURITY_DT      | DATE          |      | Maturity date
        BOOK_CD          | VARCHAR(10)   |      | Treasury book
    """,
    "st_erp_journal": """
        JOURNAL_ID     | VARCHAR(20)   | pk   | Journal document number
        LINE_NO        | INT           | pk   | Line number within the journal
        GL_ACCOUNT     | VARCHAR(10)   |      | General ledger account
        COST_CENTRE    | VARCHAR(10)   |      | Cost centre
        POSTING_DT     | DATE          |      | Posting date
        DEBIT_AMT      | DECIMAL(20,2) | null | Debit amount in ledger currency
        CREDIT_AMT     | DECIMAL(20,2) | null | Credit amount in ledger currency
        CCY            | CHAR(3)       |      | ISO 4217 ledger currency
        ENTITY_CD      | VARCHAR(6)    |      | Legal entity code
        POSTED_BY      | VARCHAR(12)   |      | User or interface that posted the journal
        SOURCE_SYSTEM  | VARCHAR(12)   |      | Feeding sub-ledger, or MANUAL
    """,
    "st_kyc_profile": """
        KYC_ID          | UUID         | pk   | Due-diligence profile identifier
        CUSTOMER_REF    | VARCHAR(20)  |      | Core banking customer number
        RISK_RATING     | VARCHAR(10)  | null | Low, medium, high or prohibited
        PEP_FLAG        | BOOLEAN      |      | Politically exposed person
        SANCTIONS_HIT   | BOOLEAN      |      | Confirmed sanctions screening match
        ID_DOC_TYPE     | VARCHAR(20)  | pii  | Type of identity document verified
        ID_DOC_NUMBER   | VARCHAR(40)  | pii  | Identity document number
        LAST_REVIEW_DT  | DATE         |      | Date of the last periodic review
        NEXT_REVIEW_DT  | DATE         |      | Date the next periodic review falls due
    """,
    "st_aml_alert": """
        ALERT_ID          | VARCHAR2(20) | pk   | Alert identifier
        CUSTOMER_REF      | VARCHAR2(20) |      | Customer the alert was raised against
        SCENARIO_CD       | VARCHAR2(12) |      | Monitoring scenario that fired
        ALERT_SCORE       | NUMBER(5,2)  |      | Scenario risk score, 0-100
        CREATED_TS        | TIMESTAMP    |      | When the alert was raised
        ALERT_STATUS      | VARCHAR2(16) |      | Open, under review, escalated, closed
        ASSIGNED_ANALYST  | VARCHAR2(12) | null | Investigating analyst
        SAR_FILED_FLG     | CHAR(1)      |      | Y when a suspicious activity report was filed
    """,
    "st_mkt_fx": """
        CCY_PAIR  | CHAR(6)       | pk   | Currency pair, base then quote
        RATE_TS   | TIMESTAMP     | pk   | Quote timestamp
        MID_RATE  | DECIMAL(18,8) |      | Mid-market rate
        BID_RATE  | DECIMAL(18,8) |      | Bid rate
        ASK_RATE  | DECIMAL(18,8) |      | Ask rate
        SOURCE    | VARCHAR(12)   |      | PRIMARY or BACKUP vendor feed
    """,
    "st_rdm_branch": """
        BRANCH_CD   | VARCHAR(6)  | pk | Branch code
        BRANCH_NM   | VARCHAR(80) |    | Branch name
        REGION_CD   | VARCHAR(4)  |    | Sales region code
        COUNTRY_CD  | CHAR(2)     |    | ISO 3166 country
        OPEN_DT     | DATE        |    | Branch opening date
        IS_ACTIVE   | BIT         |    | 1 while the branch is trading
    """,
    "st_rdm_product": """
        PROD_CD      | VARCHAR(8)  | pk | Product code
        PROD_NM      | VARCHAR(80) |    | Product name
        PROD_FAMILY  | VARCHAR(30) |    | Product family
        PROD_LINE    | VARCHAR(30) |    | Line of business
        LAUNCH_DT    | DATE        |    | Product launch date
        IS_ACTIVE    | BIT         |    | 1 while the product is on sale
    """,
    "st_mktg_event": """
        EVENT_ID      | STRING    | pk   | Event identifier
        CUSTOMER_REF  | STRING    | null | Customer reference supplied by the campaign tool
        CAMPAIGN_ID   | STRING    |      | Campaign identifier
        EVENT_TYPE    | STRING    |      | send, open, click or conversion
        EVENT_TS      | TIMESTAMP |      | Event timestamp
        CHANNEL       | STRING    |      | email, push, sms or web
    """,

    # ------------------------------------------------------------ warehouse core
    "customer_master": """
        CUSTOMER_ID              | VARCHAR(20)   | pk   | Unique, persistent identifier of the customer across the group
        FULL_NAME                | VARCHAR(120)  | pii  | Customer display name
        DATE_OF_BIRTH            | DATE          | pii null | Date of birth for individuals
        NATIONAL_ID              | VARCHAR(30)   | pii null | National identity or company registration number
        CUSTOMER_TYPE            | VARCHAR(12)   |      | INDIVIDUAL or CORPORATE
        COUNTRY_CODE             | CHAR(2)       |      | ISO 3166 country of residence or incorporation
        EMAIL                    | VARCHAR(120)  | pii null | Primary e-mail address, lower-cased
        CUSTOMER_SEGMENT         | VARCHAR(30)   |      | Commercial segment; UNSEGMENTED when not assigned
        RELATIONSHIP_MANAGER_ID  | VARCHAR(10)   | null | Employee number of the relationship manager
        ONBOARDING_DATE          | DATE          |      | Date the relationship was opened
        CUSTOMER_STATUS          | VARCHAR(10)   |      | ACTIVE, DORMANT or CLOSED
        LOAD_TS                  | TIMESTAMP_NTZ |      | Warehouse load timestamp
    """,
    "account_master": """
        ACCOUNT_ID      | VARCHAR(20)  | pk   | Account identifier
        CUSTOMER_ID     | VARCHAR(20)  |      | Owning customer
        PRODUCT_CODE    | VARCHAR(8)   |      | Product held
        BRANCH_CODE     | VARCHAR(6)   |      | Servicing branch
        CURRENCY_CODE   | CHAR(3)      |      | ISO 4217 account currency
        OPEN_DATE       | DATE         |      | Account opening date
        CLOSE_DATE      | DATE         | null | Account closure date
        LEDGER_BALANCE  | NUMBER(18,2) |      | End-of-day ledger balance in account currency
        ACCOUNT_STATUS  | VARCHAR(10)  |      | ACTIVE, DORMANT or CLOSED
    """,
    "transaction_fact": """
        TRANSACTION_ID     | VARCHAR(24)   | pk | Transaction identifier, prefixed by source platform
        ACCOUNT_ID         | VARCHAR(20)   |    | Account the transaction was posted to
        CUSTOMER_ID        | VARCHAR(20)   |    | Owning customer at posting time
        TRANSACTION_TS     | TIMESTAMP_NTZ |    | Posting or authorisation timestamp
        TRANSACTION_DATE   | DATE          |    | Posting date
        AMOUNT             | NUMBER(18,2)  |    | Signed amount; debits are negative
        DEBIT_CREDIT_FLAG  | CHAR(1)       |    | D = debit, C = credit
        TRANSACTION_TYPE   | VARCHAR(20)   |    | Conformed transaction type
        CHANNEL            | VARCHAR(12)   |    | Conformed originating channel
        CURRENCY_CODE      | CHAR(3)       |    | ISO 4217 transaction currency
        SOURCE_SYSTEM      | VARCHAR(8)    |    | CBS or CARDS
    """,
    "loan_application": """
        APPLICATION_ID         | VARCHAR(20)  | pk   | Application identifier
        CUSTOMER_ID            | VARCHAR(20)  |      | Primary applicant
        PRODUCT_CODE           | VARCHAR(8)   |      | Lending product applied for
        REQUESTED_AMOUNT       | NUMBER(18,2) |      | Amount requested
        APPLICATION_STATUS     | VARCHAR(20)  |      | SUBMITTED, APPROVED, DECLINED or WITHDRAWN
        SUBMITTED_DATE         | DATE         |      | Submission date
        DECISION_DATE          | DATE         | null | Credit decision date
        CREDIT_SCORE           | NUMBER(4)    | null | Bureau score at application
        BRANCH_CODE            | VARCHAR(6)   |      | Originating branch
        TIME_TO_DECISION_DAYS  | NUMBER(5)    | null | Days from submission to decision
    """,
    "loan_account": """
        LOAN_ID              | VARCHAR(20)  | pk   | Loan identifier
        CUSTOMER_ID          | VARCHAR(20)  |      | Borrower
        APPLICATION_ID       | VARCHAR(20)  | null | Originating application
        PRINCIPAL_AMOUNT     | NUMBER(18,2) |      | Original principal
        OUTSTANDING_BALANCE  | NUMBER(18,2) |      | Current outstanding balance
        INTEREST_RATE        | NUMBER(7,4)  |      | Nominal interest rate as a decimal fraction
        CURRENCY_CODE        | CHAR(3)      |      | ISO 4217 loan currency
        DAYS_PAST_DUE        | NUMBER(5)    |      | Days past due on the oldest unpaid instalment
        DELINQUENCY_BUCKET   | VARCHAR(10)  |      | CURRENT, 1-30, 31-90 or 90+
        MATURITY_DATE        | DATE         |      | Contractual maturity date
        LOAN_STATUS          | VARCHAR(12)  |      | PERFORMING, ARREARS, DEFAULT or CLOSED
    """,
    "collateral_register": """
        COLLATERAL_ID     | VARCHAR(20)  | pk | Collateral item identifier
        LOAN_ID           | VARCHAR(20)  |    | Loan secured by the item
        COLLATERAL_TYPE   | VARCHAR(30)  |    | Property, cash, securities, guarantee …
        COLLATERAL_VALUE  | NUMBER(18,2) |    | Latest valuation in valuation currency
        VALUATION_DATE    | DATE         |    | Date of the latest valuation
        CURRENCY_CODE     | CHAR(3)      |    | ISO 4217 valuation currency
    """,
    "payment_transaction": """
        PAYMENT_ID         | VARCHAR(36)  | pk   | Payment order identifier
        DEBTOR_ACCOUNT     | VARCHAR(34)  | pii  | Debtor account
        CREDITOR_ACCOUNT   | VARCHAR(34)  | pii  | Creditor account
        AMOUNT             | NUMBER(18,2) |      | Instructed amount
        CURRENCY_CODE      | CHAR(3)      |      | ISO 4217 instructed currency
        VALUE_DATE         | DATE         |      | Settlement value date
        PAYMENT_SCHEME     | VARCHAR(12)  |      | SEPA, SWIFT, FPS or INTERNAL
        PAYMENT_STATUS     | VARCHAR(16)  |      | Lifecycle status of the order
        CREDITOR_COUNTRY   | CHAR(2)      | null | ISO 3166 country of the creditor bank
        IS_CROSS_BORDER    | BOOLEAN      |      | True when the creditor bank is outside the home market
    """,
    "general_ledger": """
        JOURNAL_ID         | VARCHAR(20)  | pk | Journal document number
        JOURNAL_LINE_NO    | NUMBER(6)    | pk | Line number within the journal
        GL_ACCOUNT_CODE    | VARCHAR(10)  |    | General ledger account, zero-padded to ten characters
        COST_CENTRE        | VARCHAR(10)  |    | Cost centre
        POSTING_DATE       | DATE         |    | Posting date
        FISCAL_PERIOD      | CHAR(7)      |    | Fiscal period in YYYY-MM format
        DEBIT_AMOUNT       | NUMBER(20,2) | null | Debit amount in ledger currency
        CREDIT_AMOUNT      | NUMBER(20,2) | null | Credit amount in ledger currency
        NET_AMOUNT         | NUMBER(20,2) |    | Debit minus credit
        CURRENCY_CODE      | CHAR(3)      |    | ISO 4217 ledger currency
        LEGAL_ENTITY       | VARCHAR(6)   |    | Legal entity code
        POSTED_BY          | VARCHAR(12)  |    | User or interface that posted the journal
        IS_MANUAL_JOURNAL  | BOOLEAN      |    | True for journals keyed manually rather than fed by a sub-ledger
    """,
    "kyc_customer": """
        KYC_ID               | VARCHAR(36) | pk   | Due-diligence profile identifier
        CUSTOMER_ID          | VARCHAR(20) |      | Customer the profile belongs to
        RISK_RATING          | VARCHAR(10) | null | LOW, MEDIUM, HIGH or PROHIBITED
        PEP_FLAG             | BOOLEAN     |      | Politically exposed person
        SANCTIONS_HIT_FLAG   | BOOLEAN     |      | Confirmed sanctions screening match
        ID_DOCUMENT_TYPE     | VARCHAR(20) | pii  | Type of identity document verified
        ID_DOCUMENT_NUMBER   | VARCHAR(40) | pii  | Identity document number
        LAST_REVIEW_DATE     | DATE        |      | Date of the last periodic review
        NEXT_REVIEW_DATE     | DATE        |      | Date the next periodic review falls due
        REVIEW_OVERDUE_FLAG  | BOOLEAN     |      | True when the next review date has passed
    """,
    "aml_alerts": """
        ALERT_ID          | VARCHAR(20)   | pk   | Alert identifier
        CUSTOMER_ID       | VARCHAR(20)   |      | Customer the alert was raised against
        SCENARIO_CODE     | VARCHAR(12)   |      | Monitoring scenario that fired
        ALERT_SCORE       | NUMBER(5,2)   |      | Scenario risk score, 0-100
        CREATED_TS        | TIMESTAMP_NTZ |      | When the alert was raised
        ALERT_STATUS      | VARCHAR(16)   |      | OPEN, UNDER REVIEW, ESCALATED or CLOSED
        ASSIGNED_ANALYST  | VARCHAR(12)   | null | Investigating analyst
        SAR_FILED_FLAG    | BOOLEAN       |      | True when a suspicious activity report was filed
        AGE_DAYS          | NUMBER(5)     |      | Days since the alert was raised
    """,
    "fx_rates": """
        CURRENCY_PAIR   | CHAR(6)      | pk | Currency pair, base then quote
        RATE_DATE       | DATE         | pk | Business date of the rate
        BASE_CURRENCY   | CHAR(3)      |    | ISO 4217 base currency
        QUOTE_CURRENCY  | CHAR(3)      |    | ISO 4217 quote currency
        MID_RATE        | NUMBER(18,8) |    | End-of-day mid-market rate
        RATE_SOURCE     | VARCHAR(12)  |    | Vendor feed the rate was taken from
    """,
    "branch_master": """
        BRANCH_CODE   | VARCHAR(6)  | pk | Branch code
        BRANCH_NAME   | VARCHAR(80) |    | Branch name
        REGION        | VARCHAR(4)  |    | Sales region
        COUNTRY_CODE  | CHAR(2)     |    | ISO 3166 country
        OPEN_DATE     | DATE        |    | Branch opening date
        IS_ACTIVE     | BOOLEAN     |    | True while the branch is trading
    """,
    "product_catalog": """
        PRODUCT_CODE    | VARCHAR(8)  | pk | Product code
        PRODUCT_NAME    | VARCHAR(80) |    | Product name
        PRODUCT_FAMILY  | VARCHAR(30) |    | Product family
        PRODUCT_LINE    | VARCHAR(30) |    | Line of business
        LAUNCH_DATE     | DATE        |    | Product launch date
        IS_ACTIVE       | BOOLEAN     |    | True while the product is on sale
    """,
    "treasury_positions": """
        DEAL_ID          | VARCHAR(20)  | pk | Deal ticket number
        INSTRUMENT_TYPE  | VARCHAR(20)  |    | Deposit, repo, FX swap, bond …
        COUNTERPARTY_ID  | VARCHAR(20)  |    | Counterparty identifier
        NOTIONAL_AMOUNT  | NUMBER(20,2) |    | Deal notional in deal currency
        CURRENCY_CODE    | CHAR(3)      |    | ISO 4217 deal currency
        TRADE_DATE       | DATE         |    | Trade date
        MATURITY_DATE    | DATE         |    | Maturity date
        BOOK_CODE        | VARCHAR(10)  |    | Treasury book
    """,
    "marketing_events": """
        EVENT_ID     | VARCHAR(40)   | pk   | Event identifier
        CUSTOMER_ID  | VARCHAR(20)   | null | Customer the event resolves to, where matched
        CAMPAIGN_ID  | VARCHAR(20)   |      | Campaign identifier
        EVENT_TYPE   | VARCHAR(12)   |      | SEND, OPEN, CLICK or CONVERSION
        EVENT_TS     | TIMESTAMP_NTZ |      | Event timestamp
        CHANNEL      | VARCHAR(8)    |      | EMAIL, PUSH, SMS or WEB
    """,

    # ------------------------------------------------------------ derived facts
    "fact_sales": """
        SALE_ID                 | VARCHAR(32)  | pk   | Surrogate key of the sale
        CUSTOMER_ID             | VARCHAR(20)  |      | Customer the sale is attributed to
        ACCOUNT_ID              | VARCHAR(20)  |      | Account opened by the sale
        PRODUCT_CODE            | VARCHAR(8)   |      | Product sold
        BRANCH_CODE             | VARCHAR(6)   |      | Branch credited with the sale
        SALE_DATE               | DATE         |      | Date the product was booked
        SALE_AMOUNT             | NUMBER(18,2) |      | Booked volume of the sale in account currency
        CURRENCY_CODE           | CHAR(3)      |      | ISO 4217 sale currency
        PRODUCT_FAMILY          | VARCHAR(30)  |      | Product family at the time of sale
        CUSTOMER_SEGMENT        | VARCHAR(30)  |      | Customer segment at the time of sale
        CAMPAIGN_ID             | VARCHAR(20)  | null | Last campaign touched in the 30 days before the sale
        IS_CAMPAIGN_ATTRIBUTED  | BOOLEAN      |      | True when the sale follows a campaign interaction
    """,
    "credit_risk_exposure": """
        EXPOSURE_ID              | VARCHAR(32)  | pk   | Surrogate key of the exposure snapshot
        LOAN_ID                  | VARCHAR(20)  |      | Facility
        CUSTOMER_ID              | VARCHAR(20)  |      | Obligor
        REPORTING_DATE           | DATE         |      | Snapshot date
        EXPOSURE_AT_DEFAULT      | NUMBER(20,2) |      | EAD in facility currency
        EXPOSURE_AT_DEFAULT_USD  | NUMBER(20,2) |      | EAD translated to USD at the reporting-date rate
        COLLATERAL_VALUE         | NUMBER(20,2) | null | Total eligible collateral held against the facility
        LOAN_TO_VALUE            | NUMBER(9,4)  | null | Outstanding balance divided by collateral value
        PROBABILITY_OF_DEFAULT   | NUMBER(7,6)  |      | Twelve-month probability of default
        LOSS_GIVEN_DEFAULT       | NUMBER(7,6)  |      | Expected loss severity on default
        IFRS9_STAGE              | NUMBER(1)    |      | Impairment stage 1, 2 or 3
        CUSTOMER_SEGMENT         | VARCHAR(30)  |      | Obligor segment
    """,

    # ------------------------------------------------------------ marts & targets
    "customer_360": """
        CUSTOMER_ID            | VARCHAR(20)  | pk   | Customer
        FULL_NAME              | VARCHAR(120) | pii  | Customer display name
        CUSTOMER_SEGMENT       | VARCHAR(30)  |      | Commercial segment
        KYC_RISK_RATING        | VARCHAR(10)  |      | Due-diligence risk rating; NOT RATED when missing
        ACTIVE_ACCOUNT_COUNT   | NUMBER(6)    |      | Number of active accounts held
        TOTAL_BALANCE          | NUMBER(20,2) |      | Sum of ledger balances across accounts
        TXN_COUNT_90D          | NUMBER(9)    |      | Transactions in the last 90 days
        TXN_VALUE_90D          | NUMBER(20,2) |      | Absolute transaction value in the last 90 days
        LIFETIME_SALES_AMOUNT  | NUMBER(20,2) |      | Booked sales volume since onboarding
        LAST_TRANSACTION_DATE  | DATE         | null | Date of the most recent transaction
        IS_ACTIVE_CUSTOMER     | BOOLEAN      |      | True when the customer transacted in the last 90 days
    """,
    "risk_exposure_mart": """
        REPORTING_DATE            | DATE         | pk | Snapshot date
        CUSTOMER_SEGMENT          | VARCHAR(30)  | pk | Obligor segment
        IFRS9_STAGE               | NUMBER(1)    | pk | Impairment stage
        TOTAL_EAD_USD             | NUMBER(22,2) |    | Total exposure at default in USD
        EXPECTED_CREDIT_LOSS_USD  | NUMBER(22,2) |    | Expected credit loss in USD
        AVG_PD                    | NUMBER(7,6)  |    | Exposure-weighted probability of default
        AVG_LTV                   | NUMBER(9,4)  |    | Exposure-weighted loan-to-value
        TREASURY_NOTIONAL_USD     | NUMBER(22,2) |    | Treasury counterparty notional in USD
        NEW_BUSINESS_VOLUME       | NUMBER(22,2) |    | Sales booked in the last 30 days
    """,
    "finance_reporting_mart": """
        FISCAL_PERIOD      | CHAR(7)      | pk | Fiscal period in YYYY-MM format
        LEGAL_ENTITY       | VARCHAR(6)   | pk | Legal entity code
        GL_ACCOUNT_CODE    | VARCHAR(10)  | pk | General ledger account
        REGION             | VARCHAR(4)   |    | Sales region of the owning cost centre
        BALANCE_LCY        | NUMBER(22,2) |    | Period balance in ledger currency
        BALANCE_USD        | NUMBER(22,2) |    | Period balance translated to USD
        SALES_REVENUE_USD  | NUMBER(22,2) |    | Booked sales volume attributed to the period
        FX_RATE_USED       | NUMBER(18,8) |    | Period-end rate applied for translation
    """,
    "sales_data_mart": """
        SALE_MONTH                 | DATE         | pk | First day of the sale month
        BRANCH_CODE                | VARCHAR(6)   | pk | Branch credited with the sales
        PRODUCT_FAMILY             | VARCHAR(30)  | pk | Product family
        PRODUCT_LINE               | VARCHAR(30)  |    | Line of business
        REGION                     | VARCHAR(4)   |    | Sales region of the branch
        BRANCH_NAME                | VARCHAR(80)  |    | Branch name
        TOTAL_SALES_AMOUNT         | NUMBER(22,2) |    | Booked sales volume
        SALES_COUNT                | NUMBER(9)    |    | Number of sales
        CAMPAIGN_ATTRIBUTED_SALES  | NUMBER(22,2) |    | Booked volume following a campaign interaction
    """,
    "regulatory_reporting": """
        REPORTING_DATE           | DATE         | pk | Reference date of the return
        LEGAL_ENTITY             | VARCHAR(6)   | pk | Reporting entity
        TEMPLATE_CODE            | VARCHAR(10)  | pk | Regulatory template, e.g. C 07.00
        ROW_CODE                 | VARCHAR(6)   | pk | Template row
        EXPOSURE_VALUE           | NUMBER(22,2) |    | Exposure value after credit risk mitigation
        RISK_WEIGHTED_ASSETS     | NUMBER(22,2) |    | Risk-weighted exposure amount
        CAPITAL_REQUIREMENT      | NUMBER(22,2) |    | Own funds requirement at 8% of RWA
        NON_PERFORMING_EXPOSURE  | NUMBER(22,2) |    | Outstanding balance more than 90 days past due
        TREASURY_EXPOSURE        | NUMBER(22,2) |    | Counterparty exposure from treasury deals
        GL_BALANCE               | NUMBER(22,2) |    | General ledger balance used for reconciliation
    """,
    "aml_analytics_mart": """
        CUSTOMER_ID             | VARCHAR(20)  | pk | Customer
        KYC_RISK_RATING         | VARCHAR(10)  |    | Due-diligence risk rating
        PEP_FLAG                | BOOLEAN      |    | Politically exposed person
        OPEN_ALERT_COUNT        | NUMBER(6)    |    | Alerts currently open or under review
        ALERTS_12M              | NUMBER(6)    |    | Alerts raised in the last twelve months
        SAR_COUNT_12M           | NUMBER(6)    |    | Suspicious activity reports filed in the last twelve months
        CROSS_BORDER_VALUE_90D  | NUMBER(20,2) |    | Cross-border payment value in the last 90 days
        CASH_TXN_VALUE_90D      | NUMBER(20,2) |    | Cash transaction value in the last 90 days
        CUSTOMER_RISK_SCORE     | NUMBER(5,2)  |    | Composite financial-crime risk score, 0-100
    """,
    "liquidity_mart": """
        REPORTING_DATE        | DATE         | pk | Business date
        CURRENCY_CODE         | CHAR(3)      | pk | Significant currency
        HQLA_AMOUNT_USD       | NUMBER(22,2) |    | High-quality liquid assets in USD
        NET_CASH_OUTFLOW_USD  | NUMBER(22,2) |    | Stressed 30-day net cash outflow in USD
        DEPOSIT_BALANCE_USD   | NUMBER(22,2) |    | Customer deposit balances in USD
        LCR_RATIO             | NUMBER(9,4)  |    | HQLA divided by net cash outflow
    """,
    "lending_performance_mart": """
        REPORTING_MONTH            | DATE         | pk | First day of the reporting month
        BRANCH_CODE                | VARCHAR(6)   | pk | Originating branch
        PRODUCT_CODE               | VARCHAR(8)   | pk | Lending product
        REGION                     | VARCHAR(4)   |    | Sales region of the branch
        APPLICATION_COUNT          | NUMBER(9)    |    | Applications submitted
        APPROVAL_RATE              | NUMBER(7,4)  |    | Approved applications as a share of decided
        AVG_TIME_TO_DECISION_DAYS  | NUMBER(7,2)  |    | Mean days from submission to decision
        OUTSTANDING_BALANCE        | NUMBER(22,2) |    | Outstanding loan balance
        NPL_BALANCE                | NUMBER(22,2) |    | Balance more than 90 days past due
        NPL_RATIO                  | NUMBER(7,4)  |    | NPL balance as a share of outstanding balance
    """,
    "audit_sampling_population": """
        POPULATION_ID   | VARCHAR(32)   | pk   | Surrogate key of the population record
        SOURCE_DATASET  | VARCHAR(40)   |      | Dataset the record was extracted from
        RECORD_KEY      | VARCHAR(40)   |      | Business key of the record in its source dataset
        CUSTOMER_ID     | VARCHAR(20)   | pii null | Customer associated with the record
        AMOUNT          | NUMBER(20,2)  |      | Monetary amount used for stratification
        RECORD_DATE     | DATE          |      | Transaction, posting or snapshot date
        RISK_STRATUM    | NUMBER(1)     |      | Value stratum 1 (lowest) to 5 (highest)
        EXTRACT_TS      | TIMESTAMP_NTZ |      | When the population was extracted
    """,
    "customer_segment_legacy": """
        CUSTOMER_ID    | VARCHAR(20)  | pk pii | Customer
        SEGMENT_CODE   | VARCHAR(8)   |      | Legacy segment code
        SEGMENT_NAME   | VARCHAR(40)  |      | Legacy segment name
        SCORE          | NUMBER(6,2)  | null | Output of the retired scoring model
        SNAPSHOT_DATE  | DATE         |      | Date the segment was last calculated
    """,
}
