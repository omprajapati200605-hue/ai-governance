#!/usr/bin/env bash
# One-time setup for Ubuntu/Debian. Run:  chmod +x setup.sh run.sh && ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"
echo "== 1/5 Installing PostgreSQL and Python tools (may ask for your password) =="
sudo apt-get update -qq && sudo apt-get install -y -qq postgresql python3-venv python3-pip
sudo service postgresql start 2>/dev/null || sudo systemctl start postgresql || true
echo "== 2/5 Creating the database and settings file (.env) =="
if [ ! -f .env ]; then
  DBPW=$(python3 -c 'import secrets;print(secrets.token_hex(12))')
  SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
  sudo -u postgres psql -qc "CREATE USER governance WITH PASSWORD '$DBPW';" 2>/dev/null || sudo -u postgres psql -qc "ALTER USER governance WITH PASSWORD '$DBPW';"
  sudo -u postgres psql -qc "CREATE DATABASE governance OWNER governance;" 2>/dev/null || true
  printf 'DATABASE_URL=postgresql+psycopg://governance:%s@localhost:5432/governance\nAPP_SECRET=%s\n' "$DBPW" "$SECRET" > .env
  chmod 600 .env
fi
echo "== 3/5 Python packages =="
python3 -m venv venv && . venv/bin/activate && pip install -q -r requirements.txt
echo "== 4/5 Creating the company, 56 users and 100 clients =="
set -a; . ./.env; set +a
alembic upgrade head
python seed.py
echo "== 5/5 Done. Start the platform with:  ./run.sh   then open http://127.0.0.1:8000 =="
echo "Logins are in seed_credentials.csv (first run only). manager@company.test is the Company Manager."
