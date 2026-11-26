# Habesha Sec Seller

Start (first run creates the admin account konjotsi@gmail.com):
    pip install -r requirements.txt
    ADMIN_PASSWORD='a-strong-password-12+chars' python app.py
Open http://localhost:5000  (admin: /admin)

Production (HTTPS required):
    HTTPS=1 ADMIN_PASSWORD=... gunicorn -w 1 --threads 4 -b 127.0.0.1:8000 app:app
Put Nginx/Caddy with HTTPS in front. Use ONE worker (-w 1) because the price checker runs inside the app.
Set TRUST_PROXY=1 when behind Nginx/Caddy so login limits use the real visitor IP.

Back up: store.db, uploads/ (payment screenshots + deliveries), secret.key. Never publish them.

Price checker: Admin > Price sync. Checks each product that has a "Source URL" every N hours,
sets cost = their price and your price = cost + markup % (default 30%).
