import re
from datetime import datetime

class NlpService:
    @staticmethod
    def parse_voice_text(text: str, default_currency: str = "OMR") -> dict:
        text_clean = text.strip()
        parsed = {
            "title": text_clean,
            "amount": 10.0,
            "transaction_type": "expense",
            "category": "Technology & Software",
            "partner_name": "General Merchant",
            "payment_method": "Bank Transfer",
            "vat_applicable": True,
            "currency": default_currency
        }
        text_lower = text_clean.lower()

        # 1. Income vs Expense
        income_keywords_en = ["received", "earned", "income", "sales", "made", "revenue", "deposit", "got"]
        income_keywords_ar = ["استلمت", "كسبت", "دخل", "مبيعات", "ايراد", "إيرادات", "إيداع", "حصلت"]
        is_income = any(kw in text_lower for kw in income_keywords_en) or \
                    any(kw in text_clean for kw in income_keywords_ar)
        
        if is_income:
            parsed["transaction_type"] = "income"
            parsed["category"] = "Sales"
            parsed["partner_name"] = "Client"
        else:
            parsed["transaction_type"] = "expense"
            parsed["category"] = "Rent & Utilities"
            parsed["partner_name"] = "Supplier"

        # 2. Extract Amount
        numbers = re.findall(r"\d+(?:\,\d+)*(?:\.\d+)?", text_clean)
        if numbers:
            amt_str = numbers[0].replace(",", "")
            try:
                parsed["amount"] = round(float(amt_str), 3)
            except ValueError:
                pass

        # 3. Extract Currency
        currency_map = {
            "omr": "OMR", "rial": "OMR", "rials": "OMR", "ريال": "OMR",
            "sar": "SAR", "سعودي": "SAR",
            "aed": "AED", "dirham": "AED", "dirhams": "AED", "درهم": "AED",
            "bhd": "BHD", "دينار بحريني": "BHD",
            "qar": "QAR", "ريال قطري": "QAR",
            "kwd": "KWD", "دينار كويتي": "KWD"
        }
        for kw, symbol in currency_map.items():
            if kw in text_lower or kw in text_clean:
                parsed["currency"] = symbol
                break

        # 4. Extract Partner
        match_en = re.search(r"(?:to|from|at|with|vendor)\s+([A-Za-z0-9\s]+?)(?:\s+(?:for|via|by|on|in|using)\b|$)", text_clean, re.IGNORECASE)
        if match_en:
            partner = match_en.group(1).strip()
            if len(partner) > 1 and partner.lower() not in ["cash", "card", "bank", "transfer"]:
                parsed["partner_name"] = partner.title()

        match_ar = re.search(r"(?:من|لـ|ل|شركة|محل|مؤسسة)\s+([\u0621-\u064A0-9\s]+?)(?:\s+(?:عن|بواسطة|عبر|في|نقد|كاش)\b|$)", text_clean)
        if match_ar:
            partner = match_ar.group(1).strip()
            if len(partner) > 1 and partner not in ["نقد", "كاش", "البنك", "تحويل"]:
                parsed["partner_name"] = partner

        # 5. Extract Payment Method
        if any(w in text_lower for w in ["cash", "hand", "نقد", "كاش"]):
            parsed["payment_method"] = "Cash"
        elif any(w in text_lower for w in ["card", "visa", "mastercard", "pos", "بطاقة"]):
            parsed["payment_method"] = "Card"
        else:
            parsed["payment_method"] = "Bank Transfer"

        # 6. Categorization Map
        category_map = {
            "rent": "Rent & Utilities", "lease": "Rent & Utilities", "electricity": "Rent & Utilities",
            "water bill": "Rent & Utilities", "internet": "Rent & Utilities", "كهرباء": "Rent & Utilities",
            "salary": "Salaries & Benefits", "payroll": "Salaries & Benefits", " رواتب": "Salaries & Benefits",
            "flight": "Travel & Transport", "ticket": "Travel & Transport", "hotel": "Travel & Transport",
            "fuel": "Travel & Transport", "بترول": "Travel & Transport",
            "inventory": "COGS", "raw materials": "COGS", "purchase": "COGS",
            "marketing": "Marketing & Sales", "ads": "Marketing & Sales", "تسويق": "Marketing & Sales",
            "software": "Technology & Software", "saas": "Technology & Software", "hosting": "Technology & Software"
        }
        for kw, cat in category_map.items():
            if kw in title_lower or kw in text_clean:
                parsed["category"] = cat
                break

        if is_income:
            parsed["title"] = f"Income: {parsed['partner_name']}"
        else:
            parsed["title"] = f"Expense: {parsed['partner_name']}"

        if text_clean:
            words = text_clean.split()
            if len(words) > 6:
                parsed["title"] = " ".join(words[:6]) + "..."
            else:
                parsed["title"] = text_clean

        return parsed