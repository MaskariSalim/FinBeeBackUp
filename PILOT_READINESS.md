# FinBee Pilot Phase Deployment & Operations Manual

This guide outlines the path to deploying and operating the FinBee AI-powered financial system for its pilot phase. It details compliance with Omani data sovereignty regulations, database migration strategies, backup schedules, and security hardening procedures.

---

## 1. Local Omani Hosting Infrastructure

To comply with the **Omani Personal Data Protection Law (PDPL - Royal Decree No. 6/2022)**, financial records of entities operating in Oman must be stored on physical servers located within the borders of the Sultanate.

### Recommended Providers
1. **Oman Data Park (ODP)**: The primary national cloud provider offering secure virtual machines, backup services, and compliance certificates.
2. **MCIT Local Cloud (Government Entities)**: Hosted under the Ministry of Transport, Communications and Information Technology.
3. **Equinix MC1 (Muscat)**: Direct data center colocation if deploying dedicated hardware.

### Recommended VM Specifications (Pilot Phase)
* **OS**: Ubuntu Server 22.04 LTS (x64)
* **vCPU**: 4 Cores (Intel Xeon or AMD EPYC)
* **Memory**: 8 GB RAM (To handle FastAPI concurrent workers and ML anomaly detection scans)
* **Storage**: 100 GB SSD (Enterprise grade, RAID 10 configuration)
* **Network**: Dedicated static IP with a local firewall enforcing strict port mapping (only allow ports `80` / `443` for web traffic, and `22` restricted to client VPN ranges).

---

## 2. Production Database Migration (SQLite to PostgreSQL)

While the development environment uses SQLite, the production pilot must utilize **PostgreSQL** to handle multi-user concurrency, connection pooling, and relational transaction safety.

### Step 2.1: Spin Up PostgreSQL Instance
Ensure PostgreSQL 15+ is installed locally on a separate secure VM or as a managed database service from ODP:
```bash
sudo apt update
sudo apt install postgresql postgresql-contrib
```

### Step 2.2: Configure Production Connection String
Set the `DATABASE_URL` environment variable on the server. FinBee's database engine will automatically detect it:
```bash
export DATABASE_URL="postgresql://finbee_admin:your_secure_password@local-pg-db:5432/finbee_prod"
```

### Step 2.3: DB Migration Command
FinBee uses standard SQLAlchemy models. The tables and GCC-specific migrations are automatically executed on startup inside the `lifespan` manager in [app/main.py](file:///app/main.py):
```bash
# To verify migration execution, start the server:
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## 3. Automated Daily Backup Strategy

To ensure business continuity, a cron job must be configured to take daily snapshots of the database, compress them, and store them in an encrypted, local S3-compliant bucket inside ODP.

### Step 3.1: Backup Script
Create a script at `/opt/finbee/scripts/backup.sh`:
```bash
#!/bin/bash
# Configuration
DB_NAME="finbee_prod"
DB_USER="finbee_admin"
BACKUP_DIR="/var/backups/finbee"
DATE=$(date +%Y%m%d_%H%M%S)
FILENAME="${BACKUP_DIR}/finbee_backup_${DATE}.sql.gz"

# Ensure directory exists
mkdir -p ${BACKUP_DIR}

# Execute pg_dump
PGPASSWORD="your_secure_password" pg_dump -h localhost -U ${DB_USER} -d ${DB_NAME} | gzip > ${FILENAME}

# Retain backups locally for 30 days
find ${BACKUP_DIR} -type f -name "*.sql.gz" -mtime +30 -delete

echo "Backup created successfully: ${FILENAME}"
```

### Step 3.2: Automate via Cron Job
Edit the crontab for the admin user:
```bash
crontab -e
```
Add the following line to execute backups daily at **02:00 AM AST**:
```cron
0 2 * * * /bin/bash /opt/finbee/scripts/backup.sh >> /var/log/finbee_backup.log 2>&1
```

---

## 4. GCC Compliance & Audit Settings

Ensure that GCC VAT compliance flags are activated for pilot businesses.

1. **VAT Rates**:
   * **Oman**: Standard rate of 5% (Mandatory threshold: **38,500 OMR** annual taxable turnover).
   * **KSA**: Standard rate of 15%.
   * **UAE**: Standard rate of 5%.
2. **Internal Control Enforcement**:
   * **Receipt Upload**: Require invoices/receipts for all expense transactions above **100 OMR** to pass auditing validation.
   * **Anomaly Log Printing**: The pilot coordinator can print compile logs directly from the Audit Room dashboard to submit to local compliance officers.

---

## 5. Pilot Phase Launch Checklist

- [ ] **Infrastructure Setup**: Deploy virtual machine in Oman Data Park (ODP).
- [ ] **SSL Configuration**: Generate Let's Encrypt certificates using Certbot (`certbot --nginx -d app.finbee.om`).
- [ ] **Environment Variables**: Configure `.env` on production host (`SECRET_KEY`, `DATABASE_URL`).
- [ ] **Run Initial Migrations**: Start FastAPI server to trigger lifespan database schemas automatically.
- [ ] **Register Pilot Companies**: Guide initial businesses through the new detailed GCC onboarding chatbot flow.
- [ ] **Verify Backup Cron**: Manually run `/opt/finbee/scripts/backup.sh` and inspect the generated SQL output.
