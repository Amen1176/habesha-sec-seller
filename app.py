import os, re, sqlite3, secrets, datetime, functools, math, threading, time, json, urllib.request, urllib.error
from flask import (Flask, g, render_template, request, redirect, url_for, session, flash, abort,
                   send_from_directory, make_response)
from werkzeug.security import generate_password_hash, check_password_hash

ADMIN_EMAIL = "konjotsi@gmail.com"
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "store.db")
UP = os.path.join(BASE, "uploads"); os.makedirs(UP, exist_ok=True)
SOURCE_HOST = "https://ethio-viral.com/"

app = Flask(__name__)
def _key():
    if os.environ.get("SECRET_KEY"): return os.environ["SECRET_KEY"]
    p = os.path.join(BASE, "secret.key")
    if not os.path.exists(p):
        with open(p, "w") as f: f.write(secrets.token_hex(32))
        try: os.chmod(p, 0o600)
        except OSError: pass
    return open(p).read().strip()
app.secret_key = _key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "1",
                  PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=7),
                  MAX_CONTENT_LENGTH=55 * 1024 * 1024)

BRANDS = [("chatgpt","GPT","#10a37f"),("gemini","G","#4285f4"),("spotify","SP","#1db954"),("coursera","C","#0056d2"),("muse","MU","#8b5cf6"),
  ("telegram","TG","#26a5e4"),("netflix","N","#e50914"),("youtube","YT","#ff0000"),("instagram","IG","#e1306c"),("tiktok","TT","#fe2c55"),
  ("facebook","f","#1877f2"),("pubg","PUBG","#f2a900"),("free fire","FF","#ff6a00"),("steam","ST","#1b2838"),("google play","GP","#34a853"),
  ("itunes","","#a2aaad"),("apple","","#a2aaad"),("esim","eSIM","#00bcd4"),("amazon","AZ","#ff9900"),("canva","Ca","#00c4cc"),("capcut","CC","#ffffff"),
  ("netflix","N","#e50914"),("disney","D+","#113ccf"),("xbox","X","#107c10"),("playstation","PS","#003791"),("roblox","RB","#e2231a")]
def _brand(name):
    n = (name or "").lower()
    for k, t, c in BRANDS:
        if k in n: return t or name[:1].upper(), c
    return (name[:1].upper() if name else "?"), "#00ff41"
app.add_template_filter(lambda n: _brand(n)[0], "brand_txt")
app.add_template_filter(lambda n: _brand(n)[1], "brand_color")

def now(): return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

# ---------------- database ----------------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db
@app.teardown_appcontext
def _close(e=None):
    d = g.pop("db", None)
    if d: d.close()
def q(sql, a=(), one=False):
    r = db().execute(sql, a).fetchall()
    return (r[0] if r else None) if one else r
def x(sql, a=()):
    c = db().execute(sql, a); db().commit(); return c.lastrowid

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, phone TEXT, pw TEXT,
  is_admin INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT, icon TEXT DEFAULT '', sort INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  name TEXT, description TEXT, cost REAL DEFAULT 0, price REAL DEFAULT 0, image TEXT DEFAULT '',
  input_type TEXT DEFAULT 'none', featured INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
  source_url TEXT DEFAULT '', auto_sync INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS payment_methods(id INTEGER PRIMARY KEY, name TEXT, account_name TEXT, account_number TEXT,
  instructions TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS coupons(id INTEGER PRIMARY KEY, code TEXT UNIQUE, kind TEXT DEFAULT 'percent', value REAL,
  min_order REAL DEFAULT 0, max_uses INTEGER DEFAULT 0, used INTEGER DEFAULT 0, expires TEXT DEFAULT '', active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  subtotal REAL, discount REAL, total REAL, cost_total REAL, coupon TEXT, coupon_released INTEGER DEFAULT 0,
  payment_method TEXT, payment_ref TEXT, proof TEXT, telegram TEXT, note TEXT,
  status TEXT DEFAULT 'pending', reject_reason TEXT, delivery_text TEXT, delivery_link TEXT, delivery_file TEXT,
  created TEXT, decided TEXT);
CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
  product_id INTEGER, name TEXT, price REAL, cost REAL, qty INTEGER, target TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS sync_log(id INTEGER PRIMARY KEY, ts TEXT, product TEXT, old REAL, new REAL, result TEXT);
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS ix_orders_ref ON orders(payment_ref);
"""
# (category, name, description, source cost in ETB, source slug)
SEED = [
 ("AI tools","ChatGPT Plus 1 Month (FW)","One month of ChatGPT Plus.",1999,"prm-chatgpt-plus-1-month-fw"),
 ("AI tools","Google AI Gemini Plus 6 Months (No Card Required)","Six months of Gemini Plus, no card required.",499,"prm-gemini-plus-6m-nocard"),
 ("AI tools","Muse AI 1B Token","AI account with 1 billion tokens.",399,"prm-muse-ai-account-1-billion-tokens"),
 ("Premium apps","Spotify Premium (1 Year)","Ad-free music for 12 months.",3999,"prm-spotify-premium-12m"),
 ("Premium apps","Coursera Premium","Premium learning access.",990,"prm-coursera-premium-nw"),
]
TG = [("Telegram Premium","Telegram Premium for your account.","username"),
      ("Telegram Stars","Telegram Stars sent to your account.","username"),
      ("Telegram Post Views","Views for your Telegram post.","link")]
PAY = [("Telebirr","Tsige Sebsibe","0912380554","Send the exact total to this Telebirr number."),
       ("CBE Bank","Tsige Sebsibe","1000421960031","Transfer the exact total to this CBE account."),
       ("Abyssinia Bank","Tsige Sebsibe","259209471","Transfer the exact total to this Abyssinia Bank account."),
       ("Binance Pay","User-of2d4","909908736","Send via Binance Pay ID 909908736."),
       ("USDT (ERC20)","ERC20 network only","0x28832f46db17161522c79625a3fe4ef1468692c1","Send USDT on the ERC20 network ONLY. Other networks lose your money.")]

def price_from(cost, markup): return math.ceil(cost * (1 + markup / 100) / 10) * 10

ALTERS = ["ALTER TABLE orders ADD COLUMN coupon_released INTEGER DEFAULT 0","ALTER TABLE orders ADD COLUMN proof TEXT",
 "ALTER TABLE orders ADD COLUMN telegram TEXT","ALTER TABLE orders ADD COLUMN reject_reason TEXT","ALTER TABLE orders ADD COLUMN delivery_text TEXT",
 "ALTER TABLE orders ADD COLUMN delivery_link TEXT","ALTER TABLE orders ADD COLUMN delivery_file TEXT","ALTER TABLE orders ADD COLUMN decided TEXT",
 "ALTER TABLE order_items ADD COLUMN target TEXT","ALTER TABLE products ADD COLUMN input_type TEXT DEFAULT 'none'",
 "ALTER TABLE products ADD COLUMN source_url TEXT DEFAULT ''","ALTER TABLE products ADD COLUMN auto_sync INTEGER DEFAULT 0",
 "ALTER TABLE products ADD COLUMN image TEXT DEFAULT ''"]
def migrate(c):
    for a in ALTERS:
        try: c.execute(a)
        except sqlite3.OperationalError: pass
    c.execute("UPDATE orders SET status='approved' WHERE status IN ('paid','delivered')")
    c.execute("UPDATE orders SET status='rejected' WHERE status IN ('cancelled','refunded')")
    try: c.execute("UPDATE orders SET delivery_text=delivery WHERE delivery_text IS NULL AND delivery IS NOT NULL")
    except sqlite3.OperationalError: pass
    if c.execute("SELECT 1 FROM payment_methods WHERE account_number LIKE '%XXXX%' OR account_number LIKE 'T...%'").fetchone():
        c.execute("DELETE FROM payment_methods")
        for n, a, num_, ins in PAY:
            c.execute("INSERT INTO payment_methods(name,account_name,account_number,instructions) VALUES(?,?,?,?)", (n, a, num_, ins))
    c.commit()
def init():
    c = sqlite3.connect(DB); c.executescript(SCHEMA); migrate(c)
    m = sqlite3.connect(":memory:"); m.executescript(SCHEMA)   # add any columns an older version lacked
    for (t,) in m.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
        for r in m.execute(f"PRAGMA table_info({t})").fetchall():
            if r[1] not in have:
                c.execute(f"ALTER TABLE {t} ADD COLUMN {r[1]} {r[2]}" + (f" DEFAULT {r[4]}" if r[4] is not None else ""))
    m.close()
    c.execute("UPDATE orders SET status='approved' WHERE status IN ('paid','delivered')")
    c.execute("UPDATE orders SET status='rejected' WHERE status IN ('cancelled','refunded')")
    c.execute("UPDATE products SET input_type='none' WHERE input_type IS NULL OR input_type=''")
    if not c.execute("SELECT 1 FROM payment_methods WHERE account_name LIKE '%Tsige%'").fetchone():
        c.execute("DELETE FROM payment_methods")
        for n, a, num_, ins in PAY:
            c.execute("INSERT INTO payment_methods(name,account_name,account_number,instructions) VALUES(?,?,?,?)", (n, a, num_, ins))
    c.commit()
    if not c.execute("SELECT 1 FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone():
        pw = os.environ.get("ADMIN_PASSWORD")
        if not pw or len(pw) < 10:
            pw = secrets.token_urlsafe(12); print(f"\n*** ADMIN CREATED: {ADMIN_EMAIL}  password: {pw}  (change it in Profile) ***\n")
        c.execute("INSERT INTO users(name,email,pw,is_admin,created) VALUES(?,?,?,1,?)", ("Admin", ADMIN_EMAIL, generate_password_hash(pw), now()))
    if not c.execute("SELECT 1 FROM categories").fetchone():
        ids = {}
        def cat(n):
            if n not in ids: ids[n] = c.execute("INSERT INTO categories(name,sort) VALUES(?,?)", (n, len(ids))).lastrowid
            return ids[n]
        for cn, n, d, cost, slug in SEED:
            c.execute("INSERT INTO products(category_id,name,description,cost,price,featured,source_url,auto_sync,created) VALUES(?,?,?,?,?,1,?,1,?)",
                      (cat(cn), n, d, cost, price_from(cost, 30), SOURCE_HOST + "store/product/" + slug, now()))
        for n, d, t in TG:  # hidden until the admin sets a price
            c.execute("INSERT INTO products(category_id,name,description,cost,price,input_type,active,created) VALUES(?,?,?,0,0,?,0,?)", (cat("Telegram"), n, d, t, now()))
        for n, a, num_, ins in PAY:
            c.execute("INSERT INTO payment_methods(name,account_name,account_number,instructions) VALUES(?,?,?,?)", (n, a, num_, ins))
        c.execute("INSERT INTO coupons(code,kind,value,min_order) VALUES('WELCOME10','percent',10,500)")
    for k, v in {"business_name":"Habesha Sec Seller","tagline":"Digital products, top-ups and social growth - paid in birr",
                 "whatsapp":"","telegram":"","currency":"ETB","announcement":"","logo":"","markup":"30",
                 "sync_enabled":"1","sync_hours":"6","last_sync":"0"}.items():
        c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
    have = {r[0] for r in c.execute("SELECT name FROM products")}
    tgc = c.execute("SELECT id FROM categories WHERE name='Telegram'").fetchone()
    tgc = tgc[0] if tgc else c.execute("INSERT INTO categories(name,sort) VALUES('Telegram',9)").lastrowid
    for n, d, t in TG:
        if n not in have: c.execute("INSERT INTO products(category_id,name,description,cost,price,input_type,active,created) VALUES(?,?,?,0,0,?,0,?)", (tgc, n, d, t, now()))
    c.commit(); c.close()

def S():
    if "S" not in g: g.S = {r["k"]: r["v"] for r in q("SELECT * FROM settings")}
    return g.S

# ---------------- uploads ----------------
def sniff(b):
    if b[:8] == b"\x89PNG\r\n\x1a\n": return "png"
    if b[:3] == b"\xff\xd8\xff": return "jpg"
    if b[:4] == b"GIF8": return "gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return "webp"
    if b[4:8] == b"ftyp": return "mp4"
    if b[:4] == b"\x1a\x45\xdf\xa3": return "webm"
    return None
IMG = {"png", "jpg", "gif", "webp"}; VID = {"mp4", "webm"}
MIME = {"png":"image/png","jpg":"image/jpeg","gif":"image/gif","webp":"image/webp","mp4":"video/mp4","webm":"video/webm"}
def save_upload(field, allowed, maxmb):
    fs = request.files.get(field)
    if not fs or not fs.filename: return None
    data = fs.read(maxmb * 1024 * 1024 + 1)
    if len(data) > maxmb * 1024 * 1024: raise ValueError(f"File too large (max {maxmb} MB).")
    kind = sniff(data[:16])
    if kind not in allowed: raise ValueError("Unsupported file type. Allowed: " + ", ".join(sorted(allowed)))
    name = secrets.token_hex(16) + "." + kind
    with open(os.path.join(UP, name), "wb") as f: f.write(data)
    return name
def rm_file(n):
    if n and re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|gif|webp|mp4|webm)", n):
        try: os.remove(os.path.join(UP, n))
        except OSError: pass

# ---------------- auth / security ----------------
def me():
    if "uid" not in session: return None
    if "me" not in g:
        u = q("SELECT * FROM users WHERE id=?", (session["uid"],), one=True)
        g.me = u if u and not u["blocked"] else None
    return g.me
def login_required(f):
    @functools.wraps(f)
    def w(*a, **k):
        if not me(): session.pop("uid", None); return redirect(url_for("login", next=request.path))
        return f(*a, **k)
    return w
def admin_required(f):
    @functools.wraps(f)
    def w(*a, **k):
        u = me()
        if not u: return redirect(url_for("login", next=request.path))
        if not u["is_admin"]: abort(403)
        return f(*a, **k)
    return w
@app.before_request
def csrf():
    session.permanent = True
    if request.method == "POST":
        t = request.form.get("_t", "")
        if not t or not secrets.compare_digest(t, session.get("_t", "")): abort(400, "Invalid or expired form. Go back and try again.")
@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: https:; media-src 'self'; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'")
    if os.environ.get("HTTPS") == "1": r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.method == "GET" and (me() is not None): r.headers["Cache-Control"] = "no-store"
    return r
@app.errorhandler(413)
def too_big(e): return "Upload too large (max 50 MB).", 413

FAILS = {}
def _ip(): 
    if os.environ.get("TRUST_PROXY") == "1": return (request.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or request.remote_addr)
    return request.remote_addr
def throttled(key):
    t = time.time(); FAILS[key] = [s for s in FAILS.get(key, []) if t - s < 900]
    return len(FAILS[key]) >= 6
@app.context_processor
def ctx():
    if "_t" not in session: session["_t"] = secrets.token_hex(16)
    u = me()
    return dict(S=S(), me=u, token=session["_t"], cart_n=sum(session.get("cart", {}).values()),
                cats=q("SELECT * FROM categories WHERE active=1 ORDER BY sort,name"),
                pending_n=(q("SELECT COUNT(*) FROM orders WHERE status='pending'", one=True)[0] if u and u["is_admin"] else 0),
                money=lambda v: f"{S().get('currency','ETB')} {v or 0:,.0f}")
def f_(k, d=""): return (request.form.get(k, d) or "").strip()
def num(k, d=0.0):
    try:
        v = float(request.form.get(k, d) or d); return v if math.isfinite(v) and v >= 0 else d
    except ValueError: return d
TG_USER = re.compile(r"^@?[A-Za-z][A-Za-z0-9_]{4,31}$")
TG_LINK = re.compile(r"^https://(t\.me|telegram\.me)/[A-Za-z0-9_/+\-?=&.]{3,200}$")
TXID = re.compile(r"^[A-Za-z0-9 _./\-]{4,100}$")
WEBURL = re.compile(r"^https?://[^\s<>\"']{4,500}$")

LOGOS = [("chatgpt","openai"),("openai","openai"),("gemini","googlegemini"),("google play","googleplay"),("google","google"),("spotify","spotify"),
 ("netflix","netflix"),("telegram","telegram"),("instagram","instagram"),("tiktok","tiktok"),("youtube","youtube"),("facebook","facebook"),
 ("steam","steam"),("itunes","apple"),("apple","apple"),("pubg","pubg"),("free fire","garena"),("coursera","coursera"),("binance","binance"),
 ("twitter","x"),("whatsapp","whatsapp"),("amazon","amazon"),("playstation","playstation"),("xbox","xbox"),("discord","discord"),
 ("canva","canva"),("linkedin","linkedin"),("snapchat","snapchat"),("disney","disneyplus"),("vpn","protonvpn"),("zoom","zoom")]
def logo_for(p):
    im = p["image"] or ""
    if re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|gif|webp)", im): return "/pimg/" + im
    if im: return im
    n = (p["name"] or "").lower()
    for k, slug in LOGOS:
        if k in n: return f"https://cdn.simpleicons.org/{slug}"
    return ""
app.jinja_env.globals["pimg"] = logo_for

# ---------------- storefront ----------------
@app.route("/")
def home():
    base = "SELECT * FROM products WHERE active=1 AND price>0 "
    return render_template("home.html", feat=q(base + "AND featured=1 ORDER BY id DESC LIMIT 8"), new=q(base + "ORDER BY id DESC LIMIT 8"))
@app.route("/shop")
def shop():
    cat = request.args.get("cat", type=int); s = request.args.get("q", "").strip()[:60]
    sql, a = "SELECT * FROM products WHERE active=1 AND price>0", []
    if cat: sql += " AND category_id=?"; a.append(cat)
    if s:
        esc = s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " AND (name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"; a += [f"%{esc}%"] * 2
    return render_template("shop.html", products=q(sql + " ORDER BY name", a), s=s)
@app.route("/product/<int:pid>")
def product(pid):
    p = q("SELECT * FROM products WHERE id=? AND active=1 AND price>0", (pid,), one=True) or abort(404)
    return render_template("product.html", p=p)

def cart_lines():
    lines, sub = [], 0
    for pid, n in session.get("cart", {}).items():
        p = q("SELECT * FROM products WHERE id=? AND active=1 AND price>0", (pid,), one=True)
        if p: lines.append((p, n)); sub += p["price"] * n
    return lines, sub
def calc_coupon(code, sub):
    if not code: return None, 0, ""
    c = q("SELECT * FROM coupons WHERE code=? COLLATE NOCASE AND active=1", (code,), one=True)
    if not c: return None, 0, "Invalid coupon code."
    if c["expires"] and c["expires"] < datetime.date.today().isoformat(): return None, 0, "Coupon expired."
    if c["max_uses"] and c["used"] >= c["max_uses"]: return None, 0, "Coupon usage limit reached."
    if sub < c["min_order"]: return None, 0, f"Minimum order for this coupon is {c['min_order']:,.0f}."
    d = sub * c["value"] / 100 if c["kind"] == "percent" else c["value"]
    return c, max(0, min(round(d), sub)), ""

@app.post("/cart/add/<int:pid>")
def cart_add(pid):
    q("SELECT 1 FROM products WHERE id=? AND active=1 AND price>0", (pid,), one=True) or abort(404)
    cart = session.get("cart", {}); n = max(1, min(request.form.get("qty", 1, type=int) or 1, 50))
    cart[str(pid)] = min(cart.get(str(pid), 0) + n, 50); session["cart"] = cart
    return redirect(url_for("cart"))
@app.post("/cart/update")
def cart_update():
    cart = {}
    for k, v in request.form.items():
        if k.startswith("q_") and k[2:].isdigit() and v.isdigit() and int(v) > 0: cart[k[2:]] = min(int(v), 50)
    session["cart"] = cart; return redirect(url_for("cart"))
@app.route("/cart")
def cart():
    lines, sub = cart_lines(); return render_template("cart.html", lines=lines, sub=sub)

@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    lines, sub = cart_lines()
    if not lines: return redirect(url_for("cart"))
    pms = q("SELECT * FROM payment_methods WHERE active=1")
    code = f_("coupon"); c, disc, err = calc_coupon(code, sub)
    if request.method == "POST" and request.form.get("action") == "place":
        pm = q("SELECT * FROM payment_methods WHERE id=? AND active=1", (request.form.get("pm"),), one=True)
        tg = f_("telegram"); ref = f_("ref"); targets = {}; bad = None
        if err: bad = err
        elif q("SELECT COUNT(*) FROM orders WHERE user_id=? AND status='pending'", (me()["id"],), one=True)[0] >= 10:
            bad = "You already have 10 pending orders. Please wait for them to be reviewed."
        elif not pm: bad = "Choose a payment method."
        elif not TG_USER.match(tg): bad = "Enter your Telegram username (like @yourname)."
        else:
            for p, n in lines:
                if p["input_type"] == "none": continue
                v = f_(f"t_{p['id']}")
                if p["input_type"] == "username" and not TG_USER.match(v): bad = f"Enter a valid Telegram username for: {p['name']}"
                if p["input_type"] == "link" and not TG_LINK.match(v): bad = f"Enter a valid Telegram post link (https://t.me/...) for: {p['name']}"
                targets[p["id"]] = v
        has_file = bool(request.files.get("proof") and request.files["proof"].filename)
        if not bad:
            if not ref and not has_file: bad = "Enter the transaction ID or upload the payment screenshot (at least one)."
            elif ref and not TXID.match(ref): bad = "Transaction ID looks invalid (4-100 letters/numbers)."
            elif ref and q("SELECT 1 FROM orders WHERE LOWER(payment_ref)=LOWER(?) AND status!='rejected'", (ref,), one=True):
                bad = "This transaction ID was already used on another order."
        proof = None
        if not bad:
            try: proof = save_upload("proof", IMG, 5)
            except ValueError as e: bad = str(e)
        if bad: flash(bad, "err")
        else:
            d = db()
            if c:
                rc = d.execute("UPDATE coupons SET used=used+1 WHERE id=? AND active=1 AND (max_uses=0 OR used<max_uses)", (c["id"],)).rowcount
                if rc == 0: d.rollback(); rm_file(proof); flash("Coupon usage limit reached.", "err"); return redirect(url_for("checkout"))
            cost = sum(p["cost"] * n for p, n in lines)
            oid = d.execute("INSERT INTO orders(user_id,subtotal,discount,total,cost_total,coupon,payment_method,payment_ref,proof,telegram,note,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (me()["id"], sub, disc, sub - disc, cost, c["code"] if c else None, pm["name"], ref, proof, tg.lstrip("@"), f_("note")[:500], now())).lastrowid
            for p, n in lines:
                d.execute("INSERT INTO order_items(order_id,product_id,name,price,cost,qty,target) VALUES(?,?,?,?,?,?,?)", (oid, p["id"], p["name"], p["price"], p["cost"], n, targets.get(p["id"], "")))
            d.commit(); session["cart"] = {}
            flash("Order received. Status: PENDING until the seller approves it.", "ok")
            return redirect(url_for("order_view", oid=oid))
    elif err and code: flash(err, "err")
    return render_template("checkout.html", lines=lines, sub=sub, disc=disc, code=code if c else "", pms=pms)

@app.route("/orders")
@login_required
def orders(): return render_template("orders.html", orders=q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (me()["id"],)))
@app.route("/orders/<int:oid>")
@login_required
def order_view(oid):
    if me()["is_admin"]: return redirect(url_for("a_order", oid=oid))
    o = q("SELECT * FROM orders WHERE id=? AND user_id=?", (oid, me()["id"]), one=True) or abort(404)
    return render_template("order.html", o=o, items=q("SELECT * FROM order_items WHERE order_id=?", (oid,)))

@app.route("/file/<name>")
@login_required
def file(name):
    if not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|gif|webp|mp4|webm)", name): abort(404)
    if not me()["is_admin"] and not q("SELECT 1 FROM orders WHERE user_id=? AND delivery_file=?", (me()["id"], name), one=True): abort(404)
    r = send_from_directory(UP, name, mimetype=MIME[name.rsplit(".", 1)[1]], max_age=0)
    r.headers["Content-Disposition"] = "inline"; r.headers["Cache-Control"] = "private, no-store"; return r
@app.route("/logo")
def logo():
    n = S().get("logo", "")
    if not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|gif|webp)", n or ""): abort(404)
    return send_from_directory(UP, n, mimetype=MIME[n.rsplit(".", 1)[1]], max_age=3600)

@app.route("/pimg/<name>")
def pimg(name):
    if not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|gif|webp)", name): abort(404)
    if not q("SELECT 1 FROM products WHERE image=?", (name,), one=True): abort(404)
    return send_from_directory(UP, name, mimetype=MIME[name.rsplit(".", 1)[1]], max_age=3600)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = f_("email").lower()[:120]
        if throttled("reg" + _ip()): flash("Too many attempts. Try later.", "err")
        elif len(request.form.get("pw", "")) < 8: flash("Password must be 8+ characters.", "err")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): flash("Enter a valid email.", "err")
        elif q("SELECT 1 FROM users WHERE email=?", (email,), one=True): FAILS.setdefault("reg" + _ip(), []).append(time.time()); flash("Email already registered.", "err")
        else:
            uid = x("INSERT INTO users(name,email,phone,pw,created) VALUES(?,?,?,?,?)", (f_("name")[:80], email, f_("phone")[:30], generate_password_hash(request.form["pw"]), now()))
            FAILS.setdefault("reg" + _ip(), []).append(time.time())
            cart = session.get("cart", {}); session.clear(); session["uid"] = uid; session["cart"] = cart
            return redirect(url_for("home"))
    return render_template("auth.html", mode="register")
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = f_("email").lower(); key = "login" + _ip() + email
        if throttled(key) or throttled("loginip" + _ip()): flash("Too many failed attempts. Wait 15 minutes.", "err")
        else:
            u = q("SELECT * FROM users WHERE email=?", (email,), one=True)
            ok = check_password_hash(u["pw"], request.form.get("pw", "")) if u else check_password_hash(generate_password_hash("x"), "y")
            if u and ok and not u["blocked"]:
                cart = session.get("cart", {}); session.clear(); session["uid"] = u["id"]; session["cart"] = cart
                n = request.args.get("next", "")
                return redirect(n if re.fullmatch(r"/[A-Za-z0-9_/\-]*", n) else url_for("home"))
            FAILS.setdefault(key, []).append(time.time()); FAILS.setdefault("loginip" + _ip(), []).append(time.time())
            flash("Wrong email or password, or account blocked.", "err")
    return render_template("auth.html", mode="login")
@app.post("/logout")
def logout(): session.clear(); return redirect(url_for("home"))
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        if request.form.get("pw"):
            if len(request.form["pw"]) < 8: flash("Password must be 8+ characters.", "err"); return redirect(url_for("profile"))
            x("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(request.form["pw"]), me()["id"]))
        x("UPDATE users SET name=?,phone=? WHERE id=?", (f_("name")[:80], f_("phone")[:30], me()["id"]))
        flash("Saved.", "ok"); return redirect(url_for("profile"))
    return render_template("profile.html")

# ---------------- admin ----------------
def review_rows(status):
    rows = q("SELECT o.*,u.email,u.name uname FROM orders o LEFT JOIN users u ON u.id=o.user_id WHERE o.status=? ORDER BY o.id ASC LIMIT 100", (status,))
    return [dict(o, lines=q("SELECT * FROM order_items WHERE order_id=?", (o["id"],))) for o in rows]
@app.route("/admin")
@admin_required
def a_dash():
    one = lambda s: q(s, one=True)[0] or 0
    st = dict(revenue=one("SELECT SUM(total) FROM orders WHERE status='approved'"),
              profit=one("SELECT SUM(total-cost_total) FROM orders WHERE status='approved'"),
              pending=one("SELECT COUNT(*) FROM orders WHERE status='pending'"), orders=one("SELECT COUNT(*) FROM orders"),
              users=one("SELECT COUNT(*) FROM users"), products=one("SELECT COUNT(*) FROM products"))
    return render_template("admin/dash.html", st=st, recent=q("SELECT o.*,u.email FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 10"), pend=review_rows("pending"))

@app.route("/admin/products")
@admin_required
def a_products(): return render_template("admin/products.html", rows=q("SELECT p.*,c.name cname FROM products p LEFT JOIN categories c ON c.id=p.category_id ORDER BY p.id DESC"))
@app.route("/admin/products/edit", methods=["GET", "POST"])
@app.route("/admin/products/edit/<int:pid>", methods=["GET", "POST"])
@admin_required
def a_product_edit(pid=None):
    p = q("SELECT * FROM products WHERE id=?", (pid,), one=True) if pid else None
    if pid and not p: abort(404)
    if request.method == "POST":
        src = f_("source_url"); it = f_("input_type")
        cid = request.form.get("category_id", type=int)
        if not f_("name"): flash("Name required.", "err")
        elif it not in ("none", "username", "link"): flash("Bad input type.", "err")
        elif src and not src.startswith(SOURCE_HOST): flash("Source URL must start with " + SOURCE_HOST, "err")
        elif f_("image_url") and not WEBURL.match(f_("image_url")): flash("Image link must be an http(s) URL.", "err")
        else:
            img = p["image"] if p else ""
            try: up = save_upload("image_file", IMG, 3)
            except ValueError as e: flash(str(e), "err"); return redirect(request.url)
            if up or f_("image_url") or request.form.get("remove_image"):
                if img and not img.startswith("http"): rm_file(img)
                img = up or f_("image_url") or ""
            v = (cid, f_("name")[:150], f_("description")[:2000], num("cost"), num("price"), img, it,
                 int(bool(request.form.get("featured"))), int(bool(request.form.get("active"))), src, int(bool(request.form.get("auto_sync")) and bool(src)))
            if p: x("UPDATE products SET category_id=?,name=?,description=?,cost=?,price=?,image=?,input_type=?,featured=?,active=?,source_url=?,auto_sync=? WHERE id=?", v + (pid,))
            else: x("INSERT INTO products(category_id,name,description,cost,price,image,input_type,featured,active,source_url,auto_sync,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", v + (now(),))
            flash("Product saved.", "ok"); return redirect(url_for("a_products"))
    return render_template("admin/product_form.html", p=p, allcats=q("SELECT * FROM categories ORDER BY name"))
@app.post("/admin/products/delete/<int:pid>")
@admin_required
def a_product_del(pid):
    o = q("SELECT image FROM products WHERE id=?", (pid,), one=True)
    if o and o["image"] and not o["image"].startswith("http"): rm_file(o["image"])
    x("DELETE FROM products WHERE id=?", (pid,)); flash("Product deleted.", "ok"); return redirect(url_for("a_products"))
@app.post("/admin/products/markup")
@admin_required
def a_markup():
    m = min(num("percent", 30), 1000)
    x("UPDATE products SET price=CAST((cost*(1+?/100.0)+9.999)/10 AS INTEGER)*10 WHERE cost>0", (m,))
    flash(f"All prices with a cost set to cost + {m:g}%.", "ok"); return redirect(url_for("a_products"))

@app.post("/admin/products/logos")
@admin_required
def a_logos():
    c = sqlite3.connect(DB, timeout=30); n = fetch_missing_logos(c); c.close()
    flash(f"{n} product logo(s) fetched." if n else "No logo could be fetched. Open a product and use 'Upload logo' instead.", "ok" if n else "err")
    return redirect(url_for("a_products"))
def crud(name, table, fields, order="id DESC"):
    @app.route(f"/admin/{name}", endpoint=f"a_{name}")
    @admin_required
    def lst(): return render_template(f"admin/{name}.html", rows=q(f"SELECT * FROM {table} ORDER BY {order}"), r=None)
    @app.route(f"/admin/{name}/save", methods=["POST"], endpoint=f"a_{name}_save")
    @app.route(f"/admin/{name}/save/<int:rid>", methods=["POST"], endpoint=f"a_{name}_save")
    @admin_required
    def sv(rid=None):
        vals = []
        for f, t in fields:
            vals.append(num(f) if t == "n" else int(bool(request.form.get(f))) if t == "b" else int(num(f)) if t == "i" else f_(f)[:500])
        if "name" in dict(fields) and not f_("name") or "code" in dict(fields) and not f_("code"): flash("Required field missing.", "err"); return redirect(url_for(f"a_{name}"))
        if name == "coupons":
            if f_("kind") not in ("percent", "fixed") or (f_("kind") == "percent" and not 0 < num("value") <= 100): flash("Percent must be 1-100.", "err"); return redirect(url_for("a_coupons"))
            if f_("expires") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", f_("expires")): flash("Expiry must be YYYY-MM-DD.", "err"); return redirect(url_for("a_coupons"))
        try:
            if rid: x(f"UPDATE {table} SET {','.join(f+'=?' for f,_ in fields)} WHERE id=?", vals + [rid])
            else: x(f"INSERT INTO {table}({','.join(f for f,_ in fields)}) VALUES({','.join('?'*len(fields))})", vals)
            flash("Saved.", "ok")
        except sqlite3.IntegrityError: flash("That value already exists.", "err")
        return redirect(url_for(f"a_{name}"))
    @app.route(f"/admin/{name}/edit/<int:rid>", endpoint=f"a_{name}_edit")
    @admin_required
    def ed(rid): return render_template(f"admin/{name}.html", rows=q(f"SELECT * FROM {table} ORDER BY {order}"), r=q(f"SELECT * FROM {table} WHERE id=?", (rid,), one=True) or abort(404))
    @app.post(f"/admin/{name}/delete/<int:rid>", endpoint=f"a_{name}_del")
    @admin_required
    def dl(rid): x(f"DELETE FROM {table} WHERE id=?", (rid,)); flash("Deleted.", "ok"); return redirect(url_for(f"a_{name}"))
crud("categories", "categories", [("name","s"),("icon","s"),("sort","i"),("active","b")], "sort,name")
crud("payments", "payment_methods", [("name","s"),("account_name","s"),("account_number","s"),("instructions","s"),("active","b")])
crud("coupons", "coupons", [("code","s"),("kind","s"),("value","n"),("min_order","n"),("max_uses","i"),("expires","s"),("active","b")])

@app.route("/admin/orders")
@admin_required
def a_orders():
    st = request.args.get("status", "")
    if st not in ("pending", "approved", "rejected"): st = ""
    sql = "SELECT o.*,u.email FROM orders o LEFT JOIN users u ON u.id=o.user_id" + (" WHERE o.status=?" if st else "") + " ORDER BY o.id DESC LIMIT 500"
    return render_template("admin/orders.html", rows=q(sql, (st,) if st else ()), st=st, pend=review_rows("pending") if st == "pending" else None)
@app.route("/admin/orders/<int:oid>", methods=["GET", "POST"])
@admin_required
def a_order(oid):
    o = q("SELECT o.*,u.email,u.name uname,u.phone FROM orders o LEFT JOIN users u ON u.id=o.user_id WHERE o.id=?", (oid,), one=True) or abort(404)
    if request.method == "POST":
        act = f_("action"); d = db()
        if act == "approve":
            text, link = f_("delivery_text")[:4000], f_("delivery_link")
            if link and not WEBURL.match(link): flash("Delivery link must start with http:// or https://", "err"); return redirect(url_for("a_order", oid=oid))
            try: fn = save_upload("delivery_file", IMG | VID, 50)
            except ValueError as e: flash(str(e), "err"); return redirect(url_for("a_order", oid=oid))
            if fn and o["delivery_file"]: rm_file(o["delivery_file"])
            fn = fn or o["delivery_file"]
            if not (text or link or fn): flash("Add the product to send: a message, link, image or video.", "err"); return redirect(url_for("a_order", oid=oid))
            d.execute("UPDATE orders SET status='approved',delivery_text=?,delivery_link=?,delivery_file=?,reject_reason='',decided=? WHERE id=?", (text, link, fn, now(), oid))
            flash("Approved and delivered to the customer.", "ok")
        elif act == "reject":
            d.execute("UPDATE orders SET status='rejected',reject_reason=?,decided=? WHERE id=?", (f_("reason")[:500], now(), oid))
            if o["coupon"] and not o["coupon_released"]:
                d.execute("UPDATE coupons SET used=MAX(used-1,0) WHERE code=? COLLATE NOCASE", (o["coupon"],)); d.execute("UPDATE orders SET coupon_released=1 WHERE id=?", (oid,))
            flash("Order rejected.", "ok")
        elif act == "pending": d.execute("UPDATE orders SET status='pending' WHERE id=?", (oid,)); flash("Back to pending.", "ok")
        d.commit()
        if f_("back") == "queue": return redirect(url_for("a_orders", status="pending"))
        return redirect(url_for("a_order", oid=oid))
    return render_template("admin/order.html", o=o, items=q("SELECT * FROM order_items WHERE order_id=?", (oid,)))
@app.post("/admin/orders/delete/<int:oid>")
@admin_required
def a_order_del(oid):
    o = q("SELECT * FROM orders WHERE id=?", (oid,), one=True) or abort(404)
    rm_file(o["proof"]); rm_file(o["delivery_file"]); x("DELETE FROM orders WHERE id=?", (oid,))
    flash("Order deleted.", "ok"); return redirect(url_for("a_orders"))

@app.route("/admin/users")
@admin_required
def a_users(): return render_template("admin/users.html", rows=q("SELECT u.*,(SELECT COUNT(*) FROM orders WHERE user_id=u.id) n FROM users u ORDER BY id DESC"))
@app.post("/admin/users/<int:uid>/<act>")
@admin_required
def a_user_act(uid, act):
    u = q("SELECT * FROM users WHERE id=?", (uid,), one=True) or abort(404)
    if act not in ("block", "promote", "demote", "delete", "reset"): abort(404)
    if u["email"] == ADMIN_EMAIL and act in ("block", "demote", "delete"): flash("The owner account is protected.", "err")
    elif act == "block": x("UPDATE users SET blocked=1-blocked WHERE id=?", (uid,)); flash("Updated.", "ok")
    elif act == "promote": x("UPDATE users SET is_admin=1 WHERE id=?", (uid,)); flash("User is now admin.", "ok")
    elif act == "demote": x("UPDATE users SET is_admin=0 WHERE id=?", (uid,)); flash("Admin rights removed.", "ok")
    elif act == "delete": x("DELETE FROM users WHERE id=?", (uid,)); flash("User deleted.", "ok")
    elif act == "reset":
        pw = secrets.token_urlsafe(9); x("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(pw), uid)); flash(f"New password for {u['email']}: {pw}  (send it to them privately)", "ok")
    return redirect(url_for("a_users"))

@app.route("/admin/settings", methods=["GET", "POST"])
@admin_required
def a_settings():
    if request.method == "POST":
        for k in ("business_name", "tagline", "announcement", "whatsapp", "telegram", "currency"):
            x("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, f_(k)[:300]))
        try:
            fn = save_upload("logo", IMG, 3)
            if fn: rm_file(S().get("logo")); x("INSERT OR REPLACE INTO settings VALUES('logo',?)", (fn,))
        except ValueError as e: flash(str(e), "err")
        if request.form.get("remove_logo"): rm_file(S().get("logo")); x("INSERT OR REPLACE INTO settings VALUES('logo','')")
        flash("Settings saved.", "ok"); return redirect(url_for("a_settings"))
    return render_template("admin/settings.html")

# ---------------- price sync ----------------
class _Redir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if newurl.startswith(SOURCE_HOST) else None
def fetch_price(url):
    if not url.startswith(SOURCE_HOST): raise ValueError("URL not allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (price-check)"})
    html = urllib.request.build_opener(_Redir).open(req, timeout=15).read(2_000_000).decode("utf-8", "ignore")
    for pat in (r'"priceCurrency"\s*:\s*"ETB"[^}]*?"price"\s*:\s*"?([\d.]+)', r'"price"\s*:\s*"?([\d.]+)"?[^}]*?"priceCurrency"\s*:\s*"ETB"',
                r'product:price:amount"\s+content="([\d.]+)', r'ETB\s*([\d,]+(?:\.\d+)?)'):
        m = re.search(pat, html)
        if m:
            try: v = float(m.group(1).replace(",", "")); 
            except ValueError: continue
            if v > 0: return v
    return None
def _open(url, limit):
    if not url.startswith(SOURCE_HOST): raise ValueError("URL not allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (price-check)"})
    return urllib.request.build_opener(_Redir).open(req, timeout=15).read(limit)
def fetch_logo(page_url):
    from urllib.parse import urljoin
    html = _open(page_url, 2_000_000).decode("utf-8", "ignore")
    m = (re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', html)
         or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', html))
    if not m: return None
    data = _open(urljoin(page_url, m.group(1).replace("&amp;", "&")), 2_000_001)
    kind = sniff(data[:16])
    if len(data) > 2_000_000 or kind not in IMG: return None
    name = secrets.token_hex(16) + "." + kind
    with open(os.path.join(UP, name), "wb") as f: f.write(data)
    return name
def fetch_missing_logos(conn):
    n = 0
    for pid, url in conn.execute("SELECT id,source_url FROM products WHERE (image IS NULL OR image='') AND source_url!=''").fetchall():
        try:
            name = fetch_logo(url)
            if name: conn.execute("UPDATE products SET image=? WHERE id=?", (name, pid)); n += 1
        except Exception: pass
    conn.commit(); return n
def sync_all(conn):
    cur = conn.cursor(); cur.row_factory = sqlite3.Row
    markup = float(dict(cur.execute("SELECT k,v FROM settings").fetchall()).get("markup", 30) or 30)
    changed = 0
    for p in cur.execute("SELECT * FROM products WHERE auto_sync=1 AND source_url!=''").fetchall():
        try:
            new = fetch_price(p["source_url"])
            if new is None: res = "No price found on page - kept old price"
            elif abs(new - p["cost"]) < 0.5: continue
            elif p["cost"] > 0 and abs(new - p["cost"]) / p["cost"] > 0.6: res = "Change over 60% - NOT applied, please check manually"
            else:
                cur.execute("UPDATE products SET cost=?,price=? WHERE id=?", (new, price_from(new, markup), p["id"]))
                res = f"Updated: new price {price_from(new, markup):,.0f} (cost + {markup:g}%)"; changed += 1
        except Exception as e: new, res = None, "Check failed: " + type(e).__name__
        cur.execute("INSERT INTO sync_log(ts,product,old,new,result) VALUES(?,?,?,?,?)", (now(), p["name"], p["cost"], new, res))
    cur.execute("DELETE FROM sync_log WHERE id NOT IN (SELECT id FROM sync_log ORDER BY id DESC LIMIT 500)")
    conn.commit(); fetch_missing_logos(conn); return changed
def sync_loop():
    while True:
        time.sleep(300)
        try:
            c = sqlite3.connect(DB, timeout=30); s = dict(c.execute("SELECT k,v FROM settings").fetchall())
            hrs = max(1, float(s.get("sync_hours", 6) or 6)); last = float(s.get("last_sync", 0) or 0)
            if s.get("sync_enabled") == "1" and time.time() - last >= hrs * 3600:
                if c.execute("UPDATE settings SET v=? WHERE k='last_sync' AND v=?", (str(time.time()), s["last_sync"])).rowcount:
                    c.commit(); sync_all(c)
            c.close()
        except Exception: pass
@app.route("/admin/sync", methods=["GET", "POST"])
@admin_required
def a_sync():
    if request.method == "POST":
        if request.form.get("action") == "run":
            c = sqlite3.connect(DB, timeout=30); n = sync_all(c); c.execute("UPDATE settings SET v=? WHERE k='last_sync'", (str(time.time()),)); c.commit(); c.close()
            flash(f"Price check finished. {n} price(s) changed.", "ok")
        else:
            m = min(num("markup", 30), 1000)
            x("INSERT OR REPLACE INTO settings VALUES('markup',?)", (f"{m:g}",)); x("INSERT OR REPLACE INTO settings VALUES('sync_enabled',?)", ("1" if request.form.get("enabled") else "0",))
            x("INSERT OR REPLACE INTO settings VALUES('sync_hours',?)", (str(max(1, int(num("hours", 6)))),)); flash("Saved.", "ok")
        return redirect(url_for("a_sync"))
    return render_template("admin/sync.html", log=q("SELECT * FROM sync_log ORDER BY id DESC LIMIT 100"))

init()
if os.environ.get("NO_SYNC") != "1": threading.Thread(target=sync_loop, daemon=True).start()
if __name__ == "__main__":
    app.run(host="127.0.0.1" if os.environ.get("HTTPS") == "1" else "0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
