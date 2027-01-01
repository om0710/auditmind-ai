"""Procurement records, documents and the demo-organization flag.

Financial records get SELECT and INSERT only: the application cannot change or delete them.
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"
MONEY = "numeric(18,2) NOT NULL"
CURRENCY = "currency char(3) NOT NULL DEFAULT 'INR'"


def ref(column: str, table: str, nullable: bool = False) -> str:
    """Composite key, so a row can never point at another tenant's row."""
    null = "" if nullable else " NOT NULL"
    return (f"{column} uuid{null}, FOREIGN KEY (tenant_id, {column}) "
            f"REFERENCES {table}(tenant_id, id)")


# Order matters: referenced tables come first.
TABLES: list[tuple[str, str]] = [
    ("documents", """
        kind varchar(30) NOT NULL CHECK (kind IN
          ('invoice','purchase_order','contract','policy','payment_register','vendor_master','other')),
        filename varchar(255) NOT NULL,
        content_type varchar(120) NOT NULL,
        size_bytes bigint NOT NULL CHECK (size_bytes > 0),
        sha256 char(64) NOT NULL,
        storage_key varchar(300) NOT NULL,
        status varchar(20) NOT NULL DEFAULT 'uploaded' CHECK (status IN
          ('uploaded','validating','extracting','classifying','indexing','ready',
           'needs_review','failed')),
        uploaded_by uuid,
        UNIQUE (tenant_id, sha256)"""),
    ("departments", "name varchar(100) NOT NULL, UNIQUE (tenant_id, name)"),
    ("employees", f"""
        code varchar(30) NOT NULL,
        full_name varchar(200) NOT NULL,
        title varchar(100) NOT NULL,
        {ref("department_id", "departments")},
        UNIQUE (tenant_id, code)"""),
    ("approval_limits", """
        title varchar(100) NOT NULL,
        max_amount numeric(18,2),
        UNIQUE (tenant_id, title)"""),
    ("vendors", """
        code varchar(30) NOT NULL,
        name varchar(200) NOT NULL,
        category varchar(100),
        status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
        address varchar(400),
        phone varchar(30),
        email varchar(320),
        tax_id_encrypted text,
        tax_id_hash char(64),
        tax_id_last4 varchar(4),
        UNIQUE (tenant_id, code)"""),
    ("vendor_bank_accounts", f"""
        {ref("vendor_id", "vendors")},
        account_encrypted text NOT NULL,
        account_hash char(64) NOT NULL,
        account_last4 varchar(4) NOT NULL,
        ifsc varchar(11),
        UNIQUE (tenant_id, vendor_id, account_hash)"""),
    ("contracts", f"""
        {ref("vendor_id", "vendors")},
        number varchar(60) NOT NULL,
        title varchar(200) NOT NULL,
        starts_on date NOT NULL,
        ends_on date NOT NULL CHECK (ends_on >= starts_on),
        {ref("document_id", "documents", True)},
        UNIQUE (tenant_id, number)"""),
    ("policies", f"""
        code varchar(30) NOT NULL,
        title varchar(200) NOT NULL,
        version varchar(20) NOT NULL,
        effective_from date NOT NULL,
        {ref("document_id", "documents", True)},
        UNIQUE (tenant_id, code, version)"""),
    ("purchase_orders", f"""
        number varchar(60) NOT NULL,
        {ref("vendor_id", "vendors")},
        {ref("department_id", "departments")},
        {ref("contract_id", "contracts", True)},
        ordered_on date NOT NULL,
        subtotal {MONEY} CHECK (subtotal >= 0),
        tax_amount {MONEY} CHECK (tax_amount >= 0),
        total {MONEY} CHECK (total >= 0),
        {CURRENCY},
        UNIQUE (tenant_id, number)"""),
    ("po_lines", f"""
        {ref("purchase_order_id", "purchase_orders")},
        line_no integer NOT NULL,
        description varchar(300) NOT NULL,
        quantity numeric(14,3) NOT NULL CHECK (quantity > 0),
        unit_price {MONEY} CHECK (unit_price >= 0),
        UNIQUE (tenant_id, purchase_order_id, line_no)"""),
    ("goods_receipts", f"""
        {ref("po_line_id", "po_lines")},
        quantity numeric(14,3) NOT NULL CHECK (quantity > 0),
        received_on date NOT NULL"""),
    # Invoice numbers are deliberately not unique: duplicates must be storable to be found.
    ("invoices", f"""
        number varchar(60) NOT NULL,
        number_normalised varchar(60) NOT NULL,
        {ref("vendor_id", "vendors")},
        {ref("purchase_order_id", "purchase_orders", True)},
        {ref("document_id", "documents", True)},
        issued_on date NOT NULL,
        subtotal {MONEY},
        tax_amount {MONEY},
        total {MONEY},
        {CURRENCY}"""),
    ("invoice_lines", f"""
        {ref("invoice_id", "invoices")},
        line_no integer NOT NULL,
        description varchar(300) NOT NULL,
        quantity numeric(14,3) NOT NULL,
        unit_price {MONEY},
        UNIQUE (tenant_id, invoice_id, line_no)"""),
    ("payments", f"""
        reference varchar(60) NOT NULL,
        {ref("vendor_id", "vendors")},
        {ref("invoice_id", "invoices", True)},
        paid_on date NOT NULL,
        amount {MONEY} CHECK (amount > 0),
        {CURRENCY},
        account_hash char(64),
        account_last4 varchar(4)"""),
    ("expense_claims", f"""
        number varchar(60) NOT NULL,
        {ref("employee_id", "employees")},
        category varchar(60) NOT NULL,
        description varchar(300) NOT NULL,
        spent_on date NOT NULL,
        amount {MONEY} CHECK (amount > 0),
        {CURRENCY}"""),
    ("transactions", f"""
        kind varchar(20) NOT NULL CHECK (kind IN ('payment','expense','manual')),
        reference varchar(60) NOT NULL,
        occurred_on date NOT NULL,
        amount {MONEY},
        {CURRENCY},
        {ref("vendor_id", "vendors", True)},
        {ref("payment_id", "payments", True)},
        {ref("expense_claim_id", "expense_claims", True)}"""),
    ("transaction_approvals", f"""
        {ref("approver_id", "employees")},
        {ref("purchase_order_id", "purchase_orders", True)},
        {ref("invoice_id", "invoices", True)},
        {ref("expense_claim_id", "expense_claims", True)},
        approved_on date NOT NULL,
        approved_amount {MONEY},
        CHECK (num_nonnulls(purchase_order_id, invoice_id, expense_claim_id) = 1)"""),
]

INDEXES = [
    "invoices (tenant_id, vendor_id, issued_on)",
    "invoices (tenant_id, number_normalised)",
    "payments (tenant_id, vendor_id, paid_on)",
    "payments (tenant_id, invoice_id)",
    "purchase_orders (tenant_id, vendor_id, ordered_on)",
    "transactions (tenant_id, occurred_on)",
    "vendors (tenant_id, tax_id_hash)",
    "vendor_bank_accounts (tenant_id, account_hash)",
]
UPDATABLE = {"vendors", "documents"}


def upgrade() -> None:
    op.execute("ALTER TABLE organizations ADD COLUMN is_demo boolean NOT NULL DEFAULT false")
    for name, body in TABLES:
        op.execute(f"""CREATE TABLE {name} (
          id uuid PRIMARY KEY,
          tenant_id uuid NOT NULL REFERENCES organizations(id),
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (tenant_id, id),
          {body})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {name}
          USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})""")
        extra = ", UPDATE" if name in UPDATABLE else ""
        op.execute(f"GRANT SELECT, INSERT{extra} ON {name} TO auditmind_app")
    for index, columns in enumerate(INDEXES):
        table, rest = columns.split(" ", 1)
        op.execute(f"CREATE INDEX ix_records_{index} ON {table} {rest}")


def downgrade() -> None:
    for name, _ in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
    op.execute("ALTER TABLE organizations DROP COLUMN is_demo")
