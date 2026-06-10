import unittest
from datetime import datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Import local modules
from app.main import app
from app.database.connection import Base, get_db
from app.models.user import User
from app.models.transaction import Transaction
from app.models.audit_flag import AuditFlag
from app.schemas.transaction_schema import TransactionCreate, UserRegister, UserLogin, UserOnboard
from app.services.transaction_service import TransactionService
from app.services.summary_service import SummaryService
from app.services.tax_service import TaxService
from app.services.audit_service import AuditService

# Setup in-memory SQLite database
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

# Override FastAPI get_db dependency
app.dependency_overrides[get_db] = override_get_db

from app.utils.security import get_password_hash
TEST_PASSWORD_HASH = get_password_hash("oman1234")


class TestFinSmartEngine(unittest.TestCase):
    def setUp(self):
        # Create all tables in the memory db
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()
        self.client = TestClient(app)

        # Create a default test user
        self.default_user = User(
            id=1,
            username="salim",
            email="salim@sme.om",
            password_hash=TEST_PASSWORD_HASH,
            country="Oman",
            currency="OMR",
            starting_cash=10000.0,
            vat_registered=True,
            onboarding_complete=True
        )
        self.db.add(self.default_user)
        self.db.commit()
        self.db.refresh(self.default_user)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=engine)

    def test_vat_inclusive_calculation(self):
        # Create a VAT-applicable transaction of 105.000 OMR
        # With 5% VAT rate in Oman, vat_amount = 105 * (0.05 / 1.05) = 5.000 OMR
        tx_data = TransactionCreate(
            title="Sales Invoice A",
            amount=105.0,
            transaction_type="income",
            category="Sales",
            vat_applicable=True,
            invoice_attached=True,
            partner_name="Oman Tech Group"
        )
        tx = TransactionService.create_transaction(self.db, tx_data, self.default_user)
        
        self.assertEqual(tx.vat_amount, 5.0)
        self.assertTrue(tx.vat_applicable)

        # Create a non-VAT transaction
        tx_data_no_vat = TransactionCreate(
            title="Sales Invoice B",
            amount=100.0,
            transaction_type="income",
            category="Sales",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Oman Tech Group"
        )
        tx_no_vat = TransactionService.create_transaction(self.db, tx_data_no_vat, self.default_user)
        self.assertEqual(tx_no_vat.vat_amount, 0.0)

    def test_audit_missing_invoice_detection(self):
        # Create an expense over 100 OMR without invoice attached
        tx_data = TransactionCreate(
            title="Suspicious Purchase",
            amount=150.0,
            transaction_type="expense",
            category="Rent & Utilities",
            vat_applicable=False,
            invoice_attached=False,
            partner_name="General Supplier"
        )
        tx = TransactionService.create_transaction(self.db, tx_data, self.default_user)
        
        # Verify that an audit flag was generated
        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx.id).all()
        self.assertTrue(any(f.warning_type == "missing_invoice" for f in flags))

    def test_audit_abnormal_spending_detection(self):
        # Create baseline expenses first
        for i in range(3):
            tx_base = TransactionCreate(
                title=f"Office Utility {i}",
                amount=50.0,
                transaction_type="expense",
                category="Rent & Utilities",
                vat_applicable=False,
                invoice_attached=True,
                partner_name="Omantel"
            )
            TransactionService.create_transaction(self.db, tx_base, self.default_user)

        # Create an expense more than 2x the average (average is 50.0, so limit is 100.0)
        tx_abnormal = TransactionCreate(
            title="Spiked Utility Bill",
            amount=120.0,
            transaction_type="expense",
            category="Rent & Utilities",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Omantel"
        )
        tx = TransactionService.create_transaction(self.db, tx_abnormal, self.default_user)

        # Verify that an abnormal spending flag was generated
        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx.id).all()
        self.assertTrue(any(f.warning_type == "abnormal_spending" for f in flags))

    def test_audit_category_heuristics_check(self):
        # Title says "utility" but classified under Sales
        tx_misclassified = TransactionCreate(
            title="Office internet utility cost",
            amount=60.0,
            transaction_type="expense",
            category="Sales",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Omantel"
        )
        tx = TransactionService.create_transaction(self.db, tx_misclassified, self.default_user)

        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx.id).all()
        self.assertTrue(any(f.warning_type == "category_validation" for f in flags))

    def test_summary_financials_aggregation(self):
        # Log income and expense
        tx_inc = TransactionCreate(
            title="Service Fee Payment",
            amount=1000.0,
            transaction_type="income",
            category="Sales",
            vat_applicable=True,
            invoice_attached=True,
            partner_name="SME Client"
        )
        TransactionService.create_transaction(self.db, tx_inc, self.default_user)

        tx_exp = TransactionCreate(
            title="Raw Material Cost",
            amount=400.0,
            transaction_type="expense",
            category="COGS",
            vat_applicable=True,
            invoice_attached=True,
            partner_name="Raw Supplies Ltd"
        )
        TransactionService.create_transaction(self.db, tx_exp, self.default_user)

        summary = SummaryService.get_financial_summary(self.db, self.default_user.id)
        
        # OMR 1000 income, OMR 400 expense. Starting cash: 10000. Net profit: 600. Cash position: 10600.
        self.assertEqual(summary["total_income"], 1000.0)
        self.assertEqual(summary["total_expense"], 400.0)
        self.assertEqual(summary["cash_position"], 10600.0)
        self.assertEqual(summary["net_profit"], 600.0)

    def test_tax_vat_return_calculations(self):
        # 1. Log Income with 5% VAT (Oman)
        # Total = 105 OMR (Inclusive) -> VAT = 5 OMR
        tx_inc = TransactionCreate(
            title="Invoiced Income",
            amount=105.0,
            transaction_type="income",
            category="Sales",
            vat_applicable=True,
            invoice_attached=True,
            partner_name="Local Client"
        )
        TransactionService.create_transaction(self.db, tx_inc, self.default_user)

        # 2. Log Expense with 5% VAT (Oman)
        # Total = 42 OMR (Inclusive) -> VAT = 2 OMR
        tx_exp = TransactionCreate(
            title="Taxable Expense",
            amount=42.0,
            transaction_type="expense",
            category="COGS",
            vat_applicable=True,
            invoice_attached=True,
            partner_name="Taxable Vendor"
        )
        TransactionService.create_transaction(self.db, tx_exp, self.default_user)

        tax_report = TaxService.generate_vat_return_report(self.db, self.default_user.id)
        
        self.assertEqual(tax_report["output_vat"], 5.0)
        self.assertEqual(tax_report["input_vat"], 2.0)
        self.assertEqual(tax_report["net_vat_due"], 3.0) # 5.0 - 2.0 = 3.0 OMR payable

    def test_api_unauthorized_access(self):
        # Fetching transactions without headers must fail with 401
        res = self.client.get("/api/transactions")
        self.assertEqual(res.status_code, 401)

    def test_api_multi_business_isolation(self):
        # 1. Register two different businesses
        # Salim registers and gets a default business (id=1)
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "oman1234"})
        token = login_res.json()["access_token"]
        headers_biz1 = {"Authorization": f"Bearer {token}", "X-Business-ID": "1"}

        # Create a second business under Salim
        create_payload = {
            "name": "Branch UAE",
            "industry": "Consulting",
            "country": "UAE",
            "currency": "AED",
            "starting_cash": 25000.0,
            "monthly_budget": 5000.0,
            "vat_registered": True,
            "vat_number": "1002938475",
            "months_founded": 2
        }
        res_create = self.client.post("/api/businesses", json=create_payload, headers=headers_biz1)
        self.assertEqual(res_create.status_code, 201)
        biz2_id = res_create.json()["id"]
        headers_biz2 = {"Authorization": f"Bearer {token}", "X-Business-ID": str(biz2_id)}

        # 2. Add transaction in Business 1 (Oman)
        tx1 = {
            "title": "Business 1 Sale",
            "amount": 250.0,
            "transaction_type": "income",
            "category": "Sales",
            "partner_name": "Client A",
            "vat_applicable": False,
            "invoice_attached": True
        }
        res_tx1 = self.client.post("/api/transactions", json=tx1, headers=headers_biz1)
        self.assertEqual(res_tx1.status_code, 201)

        # 3. Add transaction in Business 2 (UAE)
        tx2 = {
            "title": "Business 2 Marketing",
            "amount": 800.0,
            "transaction_type": "expense",
            "category": "Marketing & Sales",
            "partner_name": "Ad Agency Dubai",
            "vat_applicable": False,
            "invoice_attached": True
        }
        res_tx2 = self.client.post("/api/transactions", json=tx2, headers=headers_biz2)
        self.assertEqual(res_tx2.status_code, 201)

        # 4. Fetch transactions for Business 1
        res_list1 = self.client.get("/api/transactions", headers=headers_biz1)
        self.assertEqual(len(res_list1.json()), 1)
        self.assertEqual(res_list1.json()[0]["title"], "Business 1 Sale")

        # 5. Fetch transactions for Business 2
        res_list2 = self.client.get("/api/transactions", headers=headers_biz2)
        self.assertEqual(len(res_list2.json()), 1)
        self.assertEqual(res_list2.json()[0]["title"], "Business 2 Marketing")

    def test_api_role_permissions(self):
        # 1. Setup Owner
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "oman1234"})
        token_owner = login_res.json()["access_token"]
        
        # Get Salim's default business ID
        res_biz = self.client.get("/api/businesses", headers={"Authorization": f"Bearer {token_owner}"})
        biz_id = res_biz.json()[0]["id"]

        # 2. Register a Staff user
        reg_staff = {
            "username": "staffmember",
            "email": "staff@sme.om",
            "password": "SecurePassword123!",
            "country": "Oman"
        }
        self.client.post("/api/auth/register", json=reg_staff)

        # Manually link the staff user as Staff role in the DB for this business
        staff_user = self.db.query(User).filter(User.username == "staffmember").first()
        from app.models.business import BusinessUser
        membership = BusinessUser(
            business_id=biz_id,
            user_id=staff_user.id,
            role="Staff"
        )
        self.db.add(membership)
        self.db.commit()

        # Login as Staff
        login_staff = self.client.post("/api/auth/login", json={"username": "staffmember", "password": "SecurePassword123!"})
        token_staff = login_staff.json()["access_token"]
        headers_staff = {"Authorization": f"Bearer {token_staff}", "X-Business-ID": str(biz_id)}

        # 3. Test Staff write capability
        tx_staff = {
            "title": "Staff expense entry",
            "amount": 40.0,
            "transaction_type": "expense",
            "category": "Office Supplies",
            "partner_name": "Stationery Shop",
            "vat_applicable": False,
            "invoice_attached": True
        }
        res_post = self.client.post("/api/transactions", json=tx_staff, headers=headers_staff)
        self.assertEqual(res_post.status_code, 201)
        tx_id = res_post.json()["id"]

        # 4. Test Staff DELETE block
        res_del = self.client.delete(f"/api/transactions/{tx_id}", headers=headers_staff)
        self.assertEqual(res_del.status_code, 403) # Blocked

        # 5. Register an Auditor user
        reg_auditor = {
            "username": "auditor_user",
            "email": "auditor@sme.om",
            "password": "SecurePassword123!",
            "country": "Oman"
        }
        self.client.post("/api/auth/register", json=reg_auditor)
        
        auditor_user = self.db.query(User).filter(User.username == "auditor_user").first()
        membership_aud = BusinessUser(
            business_id=biz_id,
            user_id=auditor_user.id,
            role="Auditor"
        )
        self.db.add(membership_aud)
        self.db.commit()

        # Login as Auditor
        login_aud = self.client.post("/api/auth/login", json={"username": "auditor_user", "password": "SecurePassword123!"})
        token_aud = login_aud.json()["access_token"]
        headers_aud = {"Authorization": f"Bearer {token_aud}", "X-Business-ID": str(biz_id)}

        # 6. Test Auditor write block
        res_aud_post = self.client.post("/api/transactions", json=tx_staff, headers=headers_aud)
        self.assertEqual(res_aud_post.status_code, 403) # Blocked

    def test_api_teammates_invitations(self):
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "oman1234"})
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Create user to invite
        user_to_invite = User(
            id=5,
            username="ali",
            email="ali@sme.om",
            password_hash=TEST_PASSWORD_HASH,
            country="Oman",
            currency="OMR",
            starting_cash=5000.0,
            vat_registered=False,
            onboarding_complete=True
        )
        self.db.add(user_to_invite)
        self.db.commit()

        # 1. Get businesses list
        res_list = self.client.get("/api/businesses", headers=headers)
        self.assertEqual(res_list.status_code, 200)
        self.assertTrue(len(res_list.json()) >= 1)
        first_biz_id = res_list.json()[0]["id"]

        # 2. Invite ali as Accountant
        invite_payload = {
            "username_or_email": "ali",
            "role": "Accountant"
        }
        res_invite = self.client.post(f"/api/businesses/{first_biz_id}/teammates", json=invite_payload, headers=headers)
        self.assertEqual(res_invite.status_code, 200)
        self.assertEqual(res_invite.json()["username"], "ali")
        self.assertEqual(res_invite.json()["role"], "Accountant")

        # 3. Get teammates list
        res_teammates = self.client.get(f"/api/businesses/{first_biz_id}/teammates", headers=headers)
        self.assertEqual(res_teammates.status_code, 200)
        self.assertEqual(len(res_teammates.json()), 2)

    def test_ml_price_variance_anomaly(self):
        # Create a default business and register a token
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "oman1234"})
        token = login_res.json()["access_token"]
        
        # 1. Fetch businesses to link transactions correctly
        headers_base = {"Authorization": f"Bearer {token}"}
        res_biz = self.client.get("/api/businesses", headers=headers_base)
        biz_id = res_biz.json()[0]["id"]
        headers = {"Authorization": f"Bearer {token}", "X-Business-ID": str(biz_id)}

        # Create 3 baseline transactions for the same vendor/category at 50.0 OMR
        for i in range(3):
            tx_payload = {
                "title": f"Internet Baseline {i+1}",
                "amount": 50.0,
                "transaction_type": "expense",
                "category": "Rent & Utilities",
                "partner_name": "Omantel",
                "reference_number": f"BASE-00{i+1}",
                "payment_method": "Bank Transfer",
                "status": "Paid",
                "description": "Baseline cost check",
                "vat_applicable": True,
                "invoice_attached": True
            }
            res = self.client.post("/api/transactions", json=tx_payload, headers=headers)
            self.assertEqual(res.status_code, 201)

        # Create a 4th transaction that deviates significantly (e.g. 85.0 OMR)
        deviant_payload = {
            "title": "Internet Budget Deviation",
            "amount": 85.0, # 70% deviation from 50.0
            "transaction_type": "expense",
            "category": "Rent & Utilities",
            "partner_name": "Omantel",
            "reference_number": "DEV-004",
            "payment_method": "Bank Transfer",
            "status": "Paid",
            "description": "Deviant cost check",
            "vat_applicable": True,
            "invoice_attached": True
        }
        res_dev = self.client.post("/api/transactions", json=deviant_payload, headers=headers)
        self.assertEqual(res_dev.status_code, 201)
        dev_tx_id = res_dev.json()["id"]

        # Fetch audit flags for this business and verify price_variance_anomaly was created
        res_flags = self.client.get("/api/audit/flags", headers=headers)
        self.assertEqual(res_flags.status_code, 200)
        flags = res_flags.json()
        
        # Verify that an anomaly was registered for the deviant transaction
        price_anomaly = next((f for f in flags if f["transaction_id"] == dev_tx_id and f["warning_type"] == "price_variance_anomaly"), None)
        self.assertIsNotNone(price_anomaly)
        self.assertIn("deviates by 70.0%", price_anomaly["message"])

    def test_ai_chat_api(self):
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "oman1234"})
        token = login_res.json()["access_token"]
        headers_base = {"Authorization": f"Bearer {token}"}
        res_biz = self.client.get("/api/businesses", headers=headers_base)
        biz_id = res_biz.json()[0]["id"]
        headers = {"Authorization": f"Bearer {token}", "X-Business-ID": str(biz_id)}

        # Chat about runway
        res_chat = self.client.post("/api/ai/chat", json={"message": "What is my current runway?"}, headers=headers)
        self.assertEqual(res_chat.status_code, 200)
        self.assertIn("cash", res_chat.json()["reply"].lower())

        # Chat about VAT
        res_chat_vat = self.client.post("/api/ai/chat", json={"message": "How much tax/vat do I owe?"}, headers=headers)
        self.assertEqual(res_chat_vat.status_code, 200)
        self.assertIn("vat", res_chat_vat.json()["reply"].lower())


if __name__ == "__main__":
    unittest.main()