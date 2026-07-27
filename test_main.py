import unittest
import os
os.environ["TESTING"] = "true"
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

# Setup in-memory SQLite database with StaticPool to share connection with FastAPI TestClient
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
TEST_PASSWORD_HASH = get_password_hash("Oman1234!")


class TestFinBeeEngine(unittest.TestCase):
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
            tax_registered=True,
            onboarding_complete=True
        )
        self.db.add(self.default_user)
        self.db.commit()
        self.db.refresh(self.default_user)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=engine)

    def test_audit_missing_invoice_detection(self):
        # Flag any expense > 100 OMR/SAR without invoice
        tx_data = TransactionCreate(
            title="High cost software subscription",
            amount=120.0,
            transaction_type="expense",
            category="Technology & Software",
            vat_applicable=False,
            invoice_attached=False,
            partner_name="SaaS Solutions"
        )
        tx = TransactionService.create_transaction(self.db, tx_data, self.default_user)

        # Query audit flags
        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx.id).all()
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].warning_type, "missing_invoice")
        self.assertIn("above 100", flags[0].message)

    def test_audit_category_validation(self):
        # Transaction containing "rent" in title but categorized under "Travel & Transport"
        tx_data = TransactionCreate(
            title="Office Rent Payment Q2",
            amount=50.0,
            transaction_type="expense",
            category="Travel & Transport",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Al Habib Realtors"
        )
        tx = TransactionService.create_transaction(self.db, tx_data, self.default_user)

        # Query audit flags
        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx.id).all()
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].warning_type, "category_validation")
        self.assertIn("Rent & Utilities", flags[0].message)

    def test_audit_abnormal_spending_detection(self):
        # Seed two normal travel expenses of 50 OMR.
        tx_data_1 = TransactionCreate(
            title="Taxi ride",
            amount=50.0,
            transaction_type="expense",
            category="Travel & Transport",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Muscat Taxi"
        )
        TransactionService.create_transaction(self.db, tx_data_1, self.default_user)
        
        tx_data_2 = TransactionCreate(
            title="Fuel cost",
            amount=50.0,
            transaction_type="expense",
            category="Travel & Transport",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Oman Oil"
        )
        TransactionService.create_transaction(self.db, tx_data_2, self.default_user)

        # Average is 50. Now add an abnormal transaction of 150 OMR (exceeding 2.0x average).
        tx_data_abnormal = TransactionCreate(
            title="Flight booking Salalah",
            amount=150.0,
            transaction_type="expense",
            category="Travel & Transport",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Oman Air"
        )
        tx_abnormal = TransactionService.create_transaction(self.db, tx_data_abnormal, self.default_user)

        # Query audit flags
        flags = self.db.query(AuditFlag).filter(AuditFlag.transaction_id == tx_abnormal.id).all()
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].warning_type, "abnormal_spending")
        self.assertIn("more than 2x your historical average", flags[0].message)

    def test_financial_summary_calculations(self):
        # Create Sales (Income): 1000 OMR
        tx_sales = TransactionCreate(
            title="Client billing",
            amount=1000.0,
            transaction_type="income",
            category="Sales",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Client A"
        )
        TransactionService.create_transaction(self.db, tx_sales, self.default_user)

        # Create COGS (Product purchase): 300 OMR
        tx_cogs = TransactionCreate(
            title="Supplier materials",
            amount=300.0,
            transaction_type="purchase",
            category="COGS",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Supplier B"
        )
        TransactionService.create_transaction(self.db, tx_cogs, self.default_user)

        # Create Operating Expense: 200 OMR
        tx_opex = TransactionCreate(
            title="Office utility",
            amount=200.0,
            transaction_type="expense",
            category="Rent & Utilities",
            vat_applicable=False,
            invoice_attached=True,
            partner_name="Muscat Electricity"
        )
        TransactionService.create_transaction(self.db, tx_opex, self.default_user)

        # Calculate summary
        summary = SummaryService.calculate_summary(self.db, self.default_user)
        
        self.assertEqual(summary.gross_revenue, 1000.0)
        self.assertEqual(summary.expense_breakdown.cogs, 300.0)
        self.assertEqual(summary.expense_breakdown.operating_expenses, 200.0)
        self.assertEqual(summary.net_profit, 425.0)
        self.assertEqual(summary.profit_margin, 42.5)
        self.assertEqual(summary.gross_profit, 700.0)
        self.assertEqual(summary.gross_margin, 70.0)
        self.assertEqual(summary.ebitda, 500.0)
        self.assertEqual(summary.npat, 425.0)
        self.assertEqual(summary.net_profit_margin, 42.5)
        self.assertEqual(summary.current_ratio, 0.0)
        self.assertEqual(summary.currency, "OMR")

    # --- Endpoint / Auth & Scoping Integration Tests ---
 
    def test_user_registration_and_login_flow(self):
        # 1. Register User
        reg_payload = {
            "username": "fahad",
            "email": "fahad@sme.om",
            "password": "Omanpass1!",
            "country": "Oman"
        }
        response = self.client.post("/api/auth/register", json=reg_payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["username"], "fahad")
        self.assertEqual(data["country"], "Oman")
        self.assertEqual(data["currency"], "OMR")
        self.assertFalse(data["onboarding_complete"])
 
        # 2. Login User
        login_payload = {
            "username": "fahad",
            "password": "Omanpass1!"
        }
        response = self.client.post("/api/auth/login", json=login_payload)
        self.assertEqual(response.status_code, 200)
        tokens = response.json()
        self.assertIn("access_token", tokens)
        self.assertEqual(tokens["token_type"], "bearer")
        token = tokens["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
 
        # 3. Get /me
        response = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(response.status_code, 200)
        me = response.json()
        self.assertEqual(me["username"], "fahad")
        self.assertEqual(me["currency"], "OMR")
 
        # 4. Complete Onboarding
        onboard_payload = {
            "starting_cash": 25000.0,
            "industry": "Consulting Services",
            "vat_registered": True,
            "vat_number": "OM123456789",
            "income_sources": "B2B client invoices",
            "major_expenses": "Rent, contractor payouts",
            "monthly_budget": 5000.0
        }
        response = self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
        self.assertEqual(response.status_code, 200)
        onboard_res = response.json()
        self.assertTrue(onboard_res["onboarding_complete"])
        self.assertEqual(onboard_res["starting_cash"], 25000.0)

    def test_registration_rejects_weak_or_common_passwords(self):
        weak_payloads = [
            ("common", "oman1234"),
            ("missing_symbol", "Oman1234"),
            ("missing_uppercase", "oman1234!"),
            ("missing_lowercase", "OMAN1234!"),
            ("missing_number", "Omanpass!"),
        ]

        for username, password in weak_payloads:
            response = self.client.post("/api/auth/register", json={
                "username": username,
                "email": f"{username}@sme.om",
                "password": password,
                "country": "Oman"
            })
            self.assertEqual(response.status_code, 422)
 
    def test_multi_tenant_isolation(self):
        # Set up User A (Oman, 'salim') and User B (Oman, 'fahad')
        user_b = User(
            id=2,
            username="fahad",
            email="fahad@sme.om",
            password_hash=TEST_PASSWORD_HASH,
            country="Oman",
            currency="OMR",
            starting_cash=20000.0,
            tax_registered=True,
            onboarding_complete=True
        )
        self.db.add(user_b)
        self.db.commit()
 
        # Generate tokens
        token_a = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"}).json()["access_token"]
        token_b = self.client.post("/api/auth/login", json={"username": "fahad", "password": "Oman1234!"}).json()["access_token"]
 
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}
 
        # User A creates a transaction
        tx_a_payload = {
            "title": "Oman Rent",
            "amount": 500.0,
            "transaction_type": "expense",
            "category": "Rent & Utilities",
            "vat_applicable": True,
            "invoice_attached": True,
            "partner_name": "Muscat Properties"
        }
        res_create_a = self.client.post("/api/transactions", json=tx_a_payload, headers=headers_a)
        self.assertEqual(res_create_a.status_code, 201)
        tx_a_id = res_create_a.json()["id"]

        res_biz_a = self.client.get("/api/businesses", headers=headers_a)
        self.assertEqual(res_biz_a.status_code, 200)
        business_a_id = res_biz_a.json()[0]["id"]
  
        # User B gets their transactions list (should be empty initially)
        res_list_b = self.client.get("/api/transactions", headers=headers_b)
        self.assertEqual(res_list_b.status_code, 200)
        self.assertEqual(len(res_list_b.json()), 0)

        # User B cannot force access to User A's business by passing business_id
        res_cross_read = self.client.get(f"/api/transactions?business_id={business_a_id}", headers=headers_b)
        self.assertEqual(res_cross_read.status_code, 403)

        res_cross_delete = self.client.delete(f"/api/transactions/{tx_a_id}?business_id={business_a_id}", headers=headers_b)
        self.assertEqual(res_cross_delete.status_code, 403)
 
        # User A gets their transaction list (should have 1)
        res_list_a = self.client.get("/api/transactions", headers=headers_a)
        self.assertEqual(res_list_a.status_code, 200)
        self.assertEqual(len(res_list_a.json()), 1)
        self.assertEqual(res_list_a.json()[0]["title"], "Oman Rent")
 
 
    def test_reports_generation(self):
        # Log in Salim
        token = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
 
        # Generate report for current year
        current_year = datetime.utcnow().year
        response = self.client.get(f"/api/reports/print?year={current_year}", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        html_content = response.text
        self.assertIn("FinBee Financial Report", html_content)
        self.assertIn("salim", html_content)
        self.assertIn("OMR", html_content)
        self.assertIn("Annual Financial Report", html_content)
 
    def test_business_and_teammates_flow(self):
        # Log in Salim
        token = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
 
        # Create another user to invite
        user_to_invite = User(
            id=5,
            username="ali",
            email="ali@sme.om",
            password_hash=TEST_PASSWORD_HASH,
            country="Oman",
            currency="OMR",
            starting_cash=5000.0,
            tax_registered=False,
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

        invalid_role_payload = {
            "username_or_email": "ali",
            "role": "Owner"
        }
        res_invalid_role = self.client.post(f"/api/businesses/{first_biz_id}/teammates", json=invalid_role_payload, headers=headers)
        self.assertEqual(res_invalid_role.status_code, 422)
 
        # 3. Get teammates list
        res_teammates = self.client.get(f"/api/businesses/{first_biz_id}/teammates", headers=headers)
        self.assertEqual(res_teammates.status_code, 200)
        # Should have salim (Owner) and ali (Accountant)
        self.assertEqual(len(res_teammates.json()), 2)
 
    def test_ml_price_variance_anomaly(self):
        # Create a default business and register a token
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"})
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
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"})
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
        self.assertIn("tax", res_chat_vat.json()["reply"].lower())
 
    def test_user_management_api(self):
        login_res = self.client.post("/api/auth/login", json={"username": "salim", "password": "Oman1234!"})
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
 
        # Update profile
        res_update = self.client.put("/api/auth/update", json={"username": "salim_updated", "email": "salim_updated@sme.om"}, headers=headers)
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()["username"], "salim_updated")
        self.assertEqual(res_update.json()["email"], "salim_updated@sme.om")
 
        # Re-login with new username
        login_res2 = self.client.post("/api/auth/login", json={"username": "salim_updated", "password": "Oman1234!"})
        self.assertEqual(login_res2.status_code, 200)
        token2 = login_res2.json()["access_token"]
        headers2 = {"Authorization": f"Bearer {token2}"}
 
        # Change password
        res_pw = self.client.post("/api/auth/change-password", json={"old_password": "Oman1234!", "new_password": "NewSecure1!"}, headers=headers2)
        self.assertEqual(res_pw.status_code, 200)
 
        # Re-login with new password
        login_res3 = self.client.post("/api/auth/login", json={"username": "salim_updated", "password": "NewSecure1!"})
        self.assertEqual(login_res3.status_code, 200)
 
    def test_public_ai_chat_api(self):
        # Call public chat without authentication
        res = self.client.post("/api/ai/public-chat", json={"message": "What is the VAT rate in Oman?"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("Oman", res.json()["reply"])
        self.assertIn("5%", res.json()["reply"])
 
        # Call public chat with features question
        res_feat = self.client.post("/api/ai/public-chat", json={"message": "What features do you have?"})
        self.assertEqual(res_feat.status_code, 200)
        self.assertIn("Compliance", res_feat.json()["reply"])
 
    def test_corporate_tax_calculation_oman(self):
        # 1. Register User in Oman
        reg_payload = {
            "username": "oman_owner",
            "email": "owner@oman.om",
            "password": "Omanpass1!",
            "country": "Oman"
        }
        res_reg = self.client.post("/api/auth/register", json=reg_payload)
        self.assertEqual(res_reg.status_code, 201)
 
        # 2. Login
        login_payload = {"username": "oman_owner", "password": "Omanpass1!"}
        res_login = self.client.post("/api/auth/login", json=login_payload)
        self.assertEqual(res_login.status_code, 200)
        token = res_login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
 
        # 3. Onboard (SME Eligible: starting cash 30,000 OMR <= 50,000 OMR)
        onboard_payload = {
            "starting_cash": 30000.0,
            "industry": "Consulting",
            "tax_registered": True,
            "tax_number": "OM987654321",
            "income_sources": "Consulting fees",
            "major_expenses": "Rent",
            "monthly_budget": 1000.0
        }
        res_onboard = self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
        self.assertEqual(res_onboard.status_code, 200)
 
        # 4. Get active business and tax profile, and update headcount to 10 (SME Eligible)
        res_profile = self.client.get("/api/tax/profile", headers=headers)
        self.assertEqual(res_profile.status_code, 200)
        profile = res_profile.json()
        self.assertEqual(profile["share_capital"], 30000.0)
 
        res_update = self.client.post("/api/tax/profile", json={"employee_headcount": 10, "riyada_registered": True}, headers=headers)
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()["employee_headcount"], 10)
 
        # 5. Create transactions (Income 80,000 OMR <= 100,000 OMR limit, Expense 10,000 OMR)
        # Net Profit = 70,000 OMR.
        # Since it is SME eligible, CIT rate should be 3%
        # Tax = 70,000 * 3% = 2,100 OMR.
        tx1 = {
            "title": "SME Sales",
            "amount": 80000.0,
            "transaction_type": "income",
            "category": "Sales",
            "vat_applicable": False,
            "invoice_attached": True,
            "partner_name": "Muscat LLC"
        }
        self.client.post("/api/transactions", json=tx1, headers=headers)
        
        tx2 = {
            "title": "Rent expense",
            "amount": 10000.0,
            "transaction_type": "expense",
            "category": "Rent & Utilities",
            "vat_applicable": False,
            "invoice_attached": True,
            "partner_name": "Al Habib Realtors"
        }
        self.client.post("/api/transactions", json=tx2, headers=headers)
 
        # 6. Retrieve corporate tax summary - should be 3% SME rate
        year = datetime.now().year
        res_summary = self.client.get(f"/api/tax/corporate-summary?year={year}", headers=headers)
        self.assertEqual(res_summary.status_code, 200)
        summary = res_summary.json()
        self.assertEqual(summary["gross_revenue"], 80000.0)
        self.assertEqual(summary["net_profit"], 67900.0)
        self.assertEqual(summary["cit_rate_applied"], 0.03)
        self.assertEqual(summary["corporate_tax_liability"], 2100.0)
 
        # 7. Update profile to make it ineligible (e.g. Riyada not registered)
        # Standard CIT rate is 15%.
        # Tax = 70,000 * 15% = 10,500 OMR.
        self.client.post("/api/tax/profile", json={"riyada_registered": False}, headers=headers)
 
        res_summary2 = self.client.get(f"/api/tax/corporate-summary?year={year}", headers=headers)
        self.assertEqual(res_summary2.status_code, 200)
        summary2 = res_summary2.json()
        self.assertEqual(summary2["cit_rate_applied"], 0.15)
        self.assertEqual(summary2["corporate_tax_liability"], 10500.0)
 
        # 8. Update business industry to "Petroleum Exploration"
        # Petroleum CIT rate is 55%.
        # Tax = 70,000 * 55% = 38,500 OMR.
        # We can update the industry using auth onboard
        onboard_payload["industry"] = "Petroleum Exploration"
        self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
 
        res_summary3 = self.client.get(f"/api/tax/corporate-summary?year={year}", headers=headers)
        self.assertEqual(res_summary3.status_code, 200)
        summary3 = res_summary3.json()
        self.assertEqual(summary3["cit_rate_applied"], 0.55)
        self.assertEqual(summary3["corporate_tax_liability"], 38500.0)

    def test_download_audit_csv_route(self):
        # Register and onboard a new business
        username = f"auditcsv_{int(datetime.now().timestamp())}"
        email = f"{username}@finbee.com"
        reg_res = self.client.post("/api/auth/register", json={
            "username": username,
            "email": email,
            "password": "Oman1234!",
            "full_name": "Audit CSV User",
            "country": "Oman",
            "currency": "OMR"
        })
        self.assertEqual(reg_res.status_code, 201)
        login_res = self.client.post("/api/auth/login", json={"username": username, "password": "Oman1234!"})
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        onboard_payload = {
            "starting_cash": 10000.0,
            "industry": "Consulting",
            "tax_registered": True,
            "tax_number": "OM1111222233",
            "income_sources": "Consulting",
            "major_expenses": "Software",
            "monthly_budget": 500.0,
            "months_founded": 1
        }
        self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
        
        # Call the report-csv endpoint
        res = self.client.get("/api/reports/csv", headers=headers)
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/csv", res.headers["content-type"])
        self.assertIn("Category", res.text)

    def test_full_print_report_route(self):
        # Register and onboard a new business
        username = f"fullprint_{int(datetime.now().timestamp())}"
        email = f"{username}@finbee.com"
        reg_res = self.client.post("/api/auth/register", json={
            "username": username,
            "email": email,
            "password": "Oman1234!",
            "full_name": "Full Print User",
            "country": "Oman",
            "currency": "OMR"
        })
        self.assertEqual(reg_res.status_code, 201)
        login_res = self.client.post("/api/auth/login", json={"username": username, "password": "Oman1234!"})
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        onboard_payload = {
            "starting_cash": 10000.0,
            "industry": "Consulting",
            "tax_registered": True,
            "tax_number": "OM1111222233",
            "income_sources": "Consulting",
            "major_expenses": "Software",
            "monthly_budget": 500.0,
            "months_founded": 1
        }
        self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
        
        # Call the full-print endpoint
        year = datetime.now().year
        res = self.client.get(f"/api/reports/print?year={year}", headers=headers)
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/html", res.headers["content-type"])
        self.assertIn("FINANCIAL STATEMENTS", res.text)
        self.assertIn("Notes to the Financial Statements", res.text)
        self.assertIn("Ledger Schedule", res.text)

    def test_financial_metrics_and_ratios(self):
        # Register and onboard a new business
        username = f"metrics_{int(datetime.now().timestamp())}"
        email = f"{username}@finbee.com"
        reg_res = self.client.post("/api/auth/register", json={
            "username": username,
            "email": email,
            "password": "Oman1234!",
            "full_name": "Metrics User",
            "country": "Oman",
            "currency": "OMR"
        })
        self.assertEqual(reg_res.status_code, 201)
        login_res = self.client.post("/api/auth/login", json={"username": username, "password": "Oman1234!"})
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        onboard_payload = {
            "starting_cash": 10000.0,
            "industry": "Consulting",
            "tax_registered": True,
            "tax_number": "OM1111222233",
            "income_sources": "Consulting",
            "major_expenses": "Software",
            "monthly_budget": 500.0,
            "months_founded": 12
        }
        self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)

        # Update tax profile with balance sheet numbers and Riyada registration
        profile_payload = {
            "riyada_registered": True,
            "share_capital": 20000.0,
            "tax_deductions": 1000.0,
            "depreciation_amortization": 500.0,
            "current_assets": 15000.0,
            "current_liabilities": 5000.0,
            "inventory": 3000.0,
            "operating_cash_flow": 4000.0
        }
        res_profile = self.client.post("/api/tax/profile", json=profile_payload, headers=headers)
        self.assertEqual(res_profile.status_code, 200)

        # Create transactions: Income = 50,000, COGS = 10,000, OPEX = 10,000
        # GP = 50k - 10k = 40k. Gross Margin = 40k/50k = 80%.
        # EBITDA = 40k - 10k = 30k.
        # NTI = 50k - (10k+10k) - 1k (deductions) = 29k.
        # Concession: Riyada=True, Capital=20k<=50k, Revenue=50k<=100k -> SME Eligible (3% tax)
        # Tax = 29k * 0.03 = 870.
        # NPAT = EBITDA (30k) - D&A (500) - Tax (870) = 28,630 OMR.
        # Net Profit Margin = 28630 / 50000 = 57.26%.
        # Current Ratio = 15k / 5k = 3.0.
        # Quick Ratio = (15k - 3k) / 5k = 2.4.
        # OCF Ratio = 4k / 5k = 0.8.
        tx_in = {
            "title": "Project Milestone",
            "amount": 50000.0,
            "transaction_type": "income",
            "category": "Sales",
            "vat_applicable": False,
            "invoice_attached": True,
            "partner_name": "Oman Corp"
        }
        self.client.post("/api/transactions", json=tx_in, headers=headers)

        tx_cogs = {
            "title": "Inventory Purchase",
            "amount": 10000.0,
            "transaction_type": "purchase",
            "category": "COGS",
            "vat_applicable": False,
            "invoice_attached": True,
            "partner_name": "Supplier LLC"
        }
        self.client.post("/api/transactions", json=tx_cogs, headers=headers)

        tx_opex = {
            "title": "Consultant fees",
            "amount": 10000.0,
            "transaction_type": "expense",
            "category": "Consulting",
            "vat_applicable": False,
            "invoice_attached": True,
            "partner_name": "Consultant"
        }
        self.client.post("/api/transactions", json=tx_opex, headers=headers)

        # Retrieve Dashboard Summary
        res_summary = self.client.get("/api/dashboard", headers=headers)
        self.assertEqual(res_summary.status_code, 200)
        summary = res_summary.json()["summary"]

        self.assertEqual(summary["gross_revenue"], 50000.0)
        self.assertEqual(summary["gross_profit"], 40000.0)
        self.assertEqual(summary["gross_margin"], 80.0)
        self.assertEqual(summary["ebitda"], 30000.0)
        self.assertEqual(summary["npat"], 28630.0)
        self.assertEqual(summary["net_profit"], 28630.0)
        self.assertEqual(summary["net_profit_margin"], 57.26)
        self.assertEqual(summary["current_ratio"], 3.0)
        self.assertEqual(summary["quick_ratio"], 2.4)
        self.assertEqual(summary["operating_cash_flow_ratio"], 0.8)
        self.assertIn("net_taxable_income", summary["explanation"])

        self.assertEqual(summary["cash_flow"]["runway"], 23.2)

    def test_runway_safeguard_non_burning(self):
        # Register and onboard a new business with no transactions (no expenses)
        username = f"noburn_{int(datetime.now().timestamp())}"
        email = f"{username}@finbee.com"
        reg_res = self.client.post("/api/auth/register", json={
            "username": username,
            "email": email,
            "password": "Oman1234!",
            "full_name": "No Burn User",
            "country": "Oman",
            "currency": "OMR"
        })
        self.assertEqual(reg_res.status_code, 201)
        login_res = self.client.post("/api/auth/login", json={"username": username, "password": "Oman1234!"})
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        onboard_payload = {
            "starting_cash": 10000.0,
            "industry": "Consulting",
            "tax_registered": True,
            "tax_number": "OM1111222233",
            "income_sources": "Consulting",
            "major_expenses": "None",
            "monthly_budget": 0.0,
            "months_founded": 12
        }
        self.client.post("/api/auth/onboard", json=onboard_payload, headers=headers)
        
        # Check runway when there are no expenses
        res_summary = self.client.get("/api/dashboard", headers=headers)
        self.assertEqual(res_summary.status_code, 200)
        summary = res_summary.json()["summary"]
        self.assertEqual(summary["cash_flow"]["burn_rate"], 0.0)
        self.assertEqual(summary["cash_flow"]["runway"], 999.0)


if __name__ == "__main__":
    unittest.main()
