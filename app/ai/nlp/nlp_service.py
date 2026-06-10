import re
from datetime import datetime

class NlpService:
    @staticmethod
    def parse_voice_text(text: str, default_currency: str = "OMR") -> dict:
        """
        Parses freeform English/Arabic text and extracts:
        - title
        - amount
        - transaction_type
        - category
        - partner_name
        - payment_method
        - vat_applicable
        - currency
        """
        text_clean = text.strip()
        
        # Default responses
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

        # Lowercase for English parsing
        text_lower = text_clean.lower()

        # 1. Detect transaction type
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
        # Try to find numbers (e.g. 45 or 45.500 or 1,200.50)
        numbers = re.findall(r"\d+(?:\,\d+)*(?:\.\d+)?", text_clean)
        if numbers:
            # Take the first number found as the main amount
            amt_str = numbers[0].replace(",", "")
            try:
                parsed["amount"] = round(float(amt_str), 3)
            except ValueError:
                pass

        # 3. Extract Currency
        currency_map = {
            "omr": "OMR", "rial": "OMR", "rials": "OMR", "ريال": "OMR", "ريالات": "OMR",
            "sar": "SAR", "سعودي": "SAR",
            "aed": "AED", "dirham": "AED", "dirhams": "AED", "درهم": "AED", "دراهم": "AED",
            "bhd": "BHD", "دينار بحريني": "BHD",
            "qar": "QAR", "ريال قطري": "QAR",
            "kwd": "KWD", "دينار كويتي": "KWD"
        }
        for kw, symbol in currency_map.items():
            if kw in text_lower or kw in text_clean:
                parsed["currency"] = symbol
                break

        # 4. Extract Partner
        # Try English pattern: paid/spent/received [amount] [currency] to/from [partner]
        partner_found = False
        
        # En Pattern: (paid|spent|received) ... (to|from|at) [Partner Name]
        match_en = re.search(r"(?:to|from|at|with|vendor)\s+([A-Za-z0-9\s]+?)(?:\s+(?:for|via|by|on|in|using)\b|$)", text_clean, re.IGNORECASE)
        if match_en:
            partner = match_en.group(1).strip()
            if len(partner) > 1 and partner.lower() not in ["cash", "card", "bank", "transfer"]:
                parsed["partner_name"] = partner.title()
                partner_found = True

        # Ar Pattern: (دفعت|استلمت) ... (لـ|ل|من|شركة|محل) [Partner Name]
        match_ar = re.search(r"(?:من|لـ|ل|شركة|محل|مؤسسة)\s+([\u0621-\u064A0-9\s]+?)(?:\s+(?:عن|بواسطة|عبر|في|نقد|كاش)\b|$)", text_clean)
        if match_ar:
            partner = match_ar.group(1).strip()
            if len(partner) > 1 and partner not in ["نقد", "كاش", "البنك", "تحويل"]:
                parsed["partner_name"] = partner
                partner_found = True

        # 5. Extract Payment Method
        if any(w in text_lower for w in ["cash", "hand", "نقد", "كاش"]):
            parsed["payment_method"] = "Cash"
        elif any(w in text_lower for w in ["card", "visa", "mastercard", "pos", "بطاقة", "فيزا"]):
            parsed["payment_method"] = "Card"
        else:
            parsed["payment_method"] = "Bank Transfer"

        # 6. Extract Category / Smart Categorization
        title_lower = text_lower
        category_map = {
            "rent": "Rent & Utilities", "lease": "Rent & Utilities", "electricity": "Rent & Utilities",
            "utilities": "Rent & Utilities", "water bill": "Rent & Utilities", "internet": "Rent & Utilities",
            "electricity": "Rent & Utilities", "كهرباء": "Rent & Utilities", "إيجار": "Rent & Utilities",
            "ايجار": "Rent & Utilities", "مياه": "Rent & Utilities", "إنترنت": "Rent & Utilities",
            
            "salary": "Salaries & Benefits", "payroll": "Salaries & Benefits", "wages": "Salaries & Benefits",
            "staff": "Salaries & Benefits", "employee": "Salaries & Benefits", "رواتب": "Salaries & Benefits",
            "راتب": "Salaries & Benefits", "أجور": "Salaries & Benefits",
            
            "flight": "Travel & Transport", "ticket": "Travel & Transport", "hotel": "Travel & Transport",
            "taxi": "Travel & Transport", "fuel": "Travel & Transport", "petrol": "Travel & Transport",
            "سفر": "Travel & Transport", "تذكرة": "Travel & Transport", "فندق": "Travel & Transport",
            "وقود": "Travel & Transport", "بترول": "Travel & Transport", "تكسي": "Travel & Transport",
            
            "inventory": "COGS", "raw materials": "COGS", "stock": "COGS", "purchase": "COGS",
            "supplies": "COGS", "بضاعة": "COGS", "مواد خام": "COGS", "مخزون": "COGS",
            
            "marketing": "Marketing & Sales", "ads": "Marketing & Sales", "advertising": "Marketing & Sales",
            "social media": "Marketing & Sales", "تسويق": "Marketing & Sales", "إعلانات": "Marketing & Sales",
            "اعلان": "Marketing & Sales",
            
            "software": "Technology & Software", "saas": "Technology & Software", "hosting": "Technology & Software",
            "cloud": "Technology & Software", "server": "Technology & Software", "برامج": "Technology & Software",
            "سيرفر": "Technology & Software", "استضافة": "Technology & Software"
        }

        matched_category = False
        for kw, cat in category_map.items():
            if kw in title_lower or kw in text_clean:
                parsed["category"] = cat
                matched_category = True
                break

        # Define title
        if is_income:
            parsed["title"] = f"Income: {parsed['partner_name']}"
        else:
            parsed["title"] = f"Expense: {parsed['partner_name']}"

        # Clean Arabic details in title if parsed
        if text_clean:
            # limit title length
            words = text_clean.split()
            if len(words) > 6:
                parsed["title"] = " ".join(words[:6]) + "..."
            else:
                parsed["title"] = text_clean

        return parsed