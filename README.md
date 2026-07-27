# FinBee MVP

FinBee is an AI-powered financial intelligence platform for SMEs in Oman. It provides automated financial summaries, VAT compliance tools, and audit checks using a FastAPI backend and a beautiful, interactive single-page dashboard.

## Features Implemented
1. **Financial Summary Engine**: Calculates Gross Revenue, Net Profit, Profit Margin, Burn Rate, and Runway.
2. **VAT Engine**: Handles Oman-specific VAT compliance (5% VAT rate, VAT-inclusive calculations).
3. **Audit Engine**: Flags missing invoices for large expenses, warns about abnormal category spending, and validates category classifications.
4. **Interactive Dashboard**: A glassmorphic frontend built with HTML, CSS, and JS to visualize financial analytics and record transactions in real time.

## Tech Stack
- **Backend**: Python, FastAPI, SQLAlchemy
- **Database**: SQLite (local)
- **Frontend**: HTML5, Vanilla CSS, JS (Chart.js for visualizations)

## Getting Started

### 1. Prerequisites
Make sure you have Python 3.10+ installed.

### 2. Installation
Install the required dependencies:
```bash
pip install -r requirements.txt
```

### 3. Running the Server
Launch the FastAPI server using Uvicorn:
```bash
uvicorn app.main:app --reload
```

The application will be accessible at:
- **Web Dashboard (Frontend)**: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
