from datetime import date, datetime, timedelta
from functools import wraps
from io import BytesIO
import os

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFProtect
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("CARETRACK_SECRET") or "caretrack-local-demo-key-change-before-deployment"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///caretrack.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("CARETRACK_ENV") == "production"
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
csrf = CSRFProtect(app)

def target_for_age(age):
    if age <= 3: return (1200, 16)
    if age <= 6: return (1360, 20)
    if age <= 9: return (1700, 30)
    if age <= 12: return (2200, 40)
    if age <= 15: return (2500, 55)
    return (2700, 60)

app.jinja_env.globals["target_for_age"] = target_for_age


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)


class Child(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    dob = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    blood_group = db.Column(db.String(5), nullable=False)
    allergies = db.Column(db.String(250), default="None known")
    emergency_notes = db.Column(db.Text, default="")
    conditions = db.Column(db.Text, default="None recorded")
    vaccines = db.relationship("Vaccination", backref="child", cascade="all, delete-orphan")
    growth = db.relationship("Growth", backref="child", cascade="all, delete-orphan")
    meals = db.relationship("Meal", backref="child", cascade="all, delete-orphan")
    wellness = db.relationship("Wellness", backref="child", cascade="all, delete-orphan")
    visits = db.relationship("Visit", backref="child", cascade="all, delete-orphan")

    @property
    def age(self):
        today = date.today()
        return today.year - self.dob.year - ((today.month, today.day) < (self.dob.month, self.dob.day))


class Vaccination(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    child_id = db.Column(db.Integer, db.ForeignKey("child.id"), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    administered_date = db.Column(db.Date)
    notes = db.Column(db.String(250), default="")

    @property
    def status(self):
        if self.administered_date: return "Completed"
        return "Overdue" if self.due_date < date.today() else ("Due Soon" if self.due_date <= date.today() + timedelta(days=14) else "Upcoming")


class Growth(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    child_id = db.Column(db.Integer, db.ForeignKey("child.id"), nullable=False)
    recorded_on = db.Column(db.Date, nullable=False)
    height_cm = db.Column(db.Float, nullable=False)
    weight_kg = db.Column(db.Float, nullable=False)
    @property
    def bmi(self): return round(self.weight_kg / ((self.height_cm / 100) ** 2), 1)


class Meal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    child_id = db.Column(db.Integer, db.ForeignKey("child.id"), nullable=False)
    logged_on = db.Column(db.Date, nullable=False)
    meal_type = db.Column(db.String(30), nullable=False)
    calories = db.Column(db.Integer, nullable=False)
    protein_g = db.Column(db.Float, nullable=False)
    notes = db.Column(db.String(250), default="")


class Wellness(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    child_id = db.Column(db.Integer, db.ForeignKey("child.id"), nullable=False)
    recorded_on = db.Column(db.Date, nullable=False)
    mood = db.Column(db.Integer, nullable=False)
    sleep_quality = db.Column(db.String(20), nullable=False)
    social_engagement = db.Column(db.String(30), nullable=False)
    notes = db.Column(db.Text, default="")


class Visit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    child_id = db.Column(db.Integer, db.ForeignKey("child.id"), nullable=False)
    visited_on = db.Column(db.Date, nullable=False)
    doctor = db.Column(db.String(100), nullable=False)
    reason = db.Column(db.String(250), nullable=False)
    prescription = db.Column(db.String(250), default="No prescription")


@login_manager.user_loader
def load_user(user_id): return db.session.get(User, int(user_id))


def caretaker_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role not in ("Admin", "Caretaker"):
            flash("This action is available to caretakers and administrators.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped


def visible_child(child_id):
    child = db.get_or_404(Child, child_id)
    return child


@app.route("/")
def home(): return redirect(url_for("dashboard")) if current_user.is_authenticated else redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for("dashboard"))
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if user and user.check_password(request.form.get("password", "")):
            login_user(user, remember=True)
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout(): logout_user(); return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    children = Child.query.order_by(Child.name).all()
    vaccines = Vaccination.query.filter(Vaccination.administered_date.is_(None)).all()
    attention = []
    for child in children:
        recent = Wellness.query.filter_by(child_id=child.id).order_by(Wellness.recorded_on.desc(), Wellness.id.desc()).limit(2).all()
        if len(recent) == 2 and all(x.mood <= 2 for x in recent): attention.append({"child": child, "entries": list(reversed(recent))})
    today = date.today()
    meals = Meal.query.filter_by(logged_on=today).all()
    by_child = {m.child_id: m for m in meals}
    compliant = sum(1 for c in children if c.id in by_child and by_child[c.id].calories >= target_for_age(c.age)[0] * .9)
    compliance = round(100 * compliant / len(children)) if children else 0
    return render_template("dashboard.html", children=children, vaccines=vaccines, attention=attention, compliance=compliance, by_child=by_child, today=today)


@app.route("/children")
@login_required
def children():
    search = request.args.get("q", "").strip()
    gender = request.args.get("gender", "")
    blood = request.args.get("blood", "")
    age_band = request.args.get("age", "")
    query = Child.query
    if search: query = query.filter(Child.name.ilike(f"%{search}%"))
    if gender: query = query.filter_by(gender=gender)
    if blood: query = query.filter_by(blood_group=blood)
    result = query.order_by(Child.name).all()
    if age_band:
        bounds = {"2-5": (2, 5), "6-9": (6, 9), "10-13": (10, 13), "14-16": (14, 16)}.get(age_band)
        if bounds: result = [c for c in result if bounds[0] <= c.age <= bounds[1]]
    return render_template("children.html", children=result, search=search, gender=gender, blood=blood, age_band=age_band)


@app.route("/children/<int:child_id>")
@login_required
def child_detail(child_id):
    child = visible_child(child_id)
    growth = Growth.query.filter_by(child_id=child.id).order_by(Growth.recorded_on).all()
    wellness = Wellness.query.filter_by(child_id=child.id).order_by(Wellness.recorded_on.desc()).all()
    return render_template("child.html", child=child, growth=growth, wellness=wellness, today=date.today(),
                           vaccines=Vaccination.query.filter_by(child_id=child.id).order_by(Vaccination.due_date).all(),
                           meals=Meal.query.filter_by(child_id=child.id).order_by(Meal.logged_on.desc()).limit(10).all(),
                           visits=Visit.query.filter_by(child_id=child.id).order_by(Visit.visited_on.desc()).all())


@app.route("/children/<int:child_id>/vaccines/<int:vaccine_id>", methods=["POST"])
@login_required
def administer_vaccine(child_id, vaccine_id):
    vaccine = db.get_or_404(Vaccination, vaccine_id)
    if vaccine.child_id != child_id: abort(404)
    vaccine.administered_date = date.fromisoformat(request.form["administered_date"])
    vaccine.notes = request.form.get("notes", "")
    db.session.commit()
    flash(f"{vaccine.name} recorded as administered.", "success")
    return redirect(url_for("child_detail", child_id=child_id))


@app.route("/children/<int:child_id>/growth", methods=["POST"])
@login_required
def add_growth(child_id):
    child = visible_child(child_id)
    entry = Growth(child_id=child.id, recorded_on=date.fromisoformat(request.form["recorded_on"]), height_cm=float(request.form["height_cm"]), weight_kg=float(request.form["weight_kg"]))
    if not 40 <= entry.height_cm <= 220 or not 2 <= entry.weight_kg <= 180:
        flash("Enter a height from 40–220 cm and weight from 2–180 kg.", "error")
    else:
        db.session.add(entry); db.session.commit(); flash("Growth measurement saved.", "success")
    return redirect(url_for("child_detail", child_id=child.id))


@app.route("/children/<int:child_id>/meals", methods=["POST"])
@caretaker_required
def add_meal(child_id):
    child = visible_child(child_id)
    db.session.add(Meal(child_id=child.id, logged_on=date.fromisoformat(request.form["logged_on"]), meal_type=request.form["meal_type"], calories=int(request.form["calories"]), protein_g=float(request.form["protein_g"]), notes=request.form.get("notes", "")))
    db.session.commit(); flash("Nutrition entry saved.", "success")
    return redirect(url_for("child_detail", child_id=child.id))


@app.route("/children/<int:child_id>/wellness", methods=["POST"])
@caretaker_required
def add_wellness(child_id):
    child = visible_child(child_id)
    mood = int(request.form["mood"])
    if mood < 1 or mood > 5: abort(400)
    db.session.add(Wellness(child_id=child.id, recorded_on=date.fromisoformat(request.form["recorded_on"]), mood=mood, sleep_quality=request.form["sleep_quality"], social_engagement=request.form["social_engagement"], notes=request.form.get("notes", "")))
    db.session.commit(); flash("Wellness check-in saved.", "success")
    return redirect(url_for("child_detail", child_id=child.id))


@app.route("/children/new", methods=["GET", "POST"])
@caretaker_required
def new_child():
    if request.method == "POST":
        dob = date.fromisoformat(request.form["dob"])
        if dob > date.today() or dob < date.today() - timedelta(days=18*366):
            flash("Date of birth must be within the last 18 years.", "error")
            return redirect(url_for("new_child"))
        child = Child(name=request.form["name"].strip(), dob=dob, gender=request.form["gender"], blood_group=request.form["blood_group"], allergies=request.form.get("allergies", "None known"), emergency_notes=request.form.get("emergency_notes", ""), conditions=request.form.get("conditions", "None recorded"))
        db.session.add(child); db.session.flush()
        milestones = [("BCG",0),("OPV-0",0),("OPV-1",42),("Pentavalent-1",42),("Rotavirus-1",42),("OPV-2",70),("Pentavalent-2",70),("Rotavirus-2",70),("OPV-3",98),("Pentavalent-3",98),("Rotavirus-3",98),("MR-1",274),("DPT Booster-1",487),("OPV Booster",487),("MR-2",487),("DPT Booster-2",1826),("Td-1",3652),("Td-2",5844)]
        for vaccine, days in milestones:
            db.session.add(Vaccination(child_id=child.id,name=vaccine,due_date=dob+timedelta(days=days),notes="Confirm with clinician and immunization card"))
        db.session.commit(); flash("Child profile created with a vaccine schedule.", "success")
        return redirect(url_for("child_detail", child_id=child.id))
    return render_template("child_form.html", today=date.today())


@app.route("/children/<int:child_id>/edit", methods=["POST"])
@caretaker_required
def edit_child(child_id):
    child = visible_child(child_id)
    child.name = request.form["name"].strip()
    child.allergies = request.form.get("allergies", "").strip() or "None known"
    child.conditions = request.form.get("conditions", "").strip() or "None recorded"
    child.emergency_notes = request.form.get("emergency_notes", "").strip()
    db.session.commit()
    flash("Child profile updated.", "success")
    return redirect(url_for("child_detail", child_id=child.id))


@app.route("/children/<int:child_id>/visits", methods=["POST"])
@login_required
def add_visit(child_id):
    child = visible_child(child_id)
    db.session.add(Visit(child_id=child.id, visited_on=date.fromisoformat(request.form["visited_on"]), doctor=request.form["doctor"].strip(), reason=request.form["reason"].strip(), prescription=request.form.get("prescription", "").strip() or "No prescription"))
    db.session.commit(); flash("Doctor visit saved.", "success")
    return redirect(url_for("child_detail", child_id=child.id) + "#visits")


@app.route("/children/<int:child_id>/export")
@login_required
def export_summary(child_id):
    child = visible_child(child_id)
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=letter, rightMargin=0.55*inch, leftMargin=0.55*inch, topMargin=0.55*inch, bottomMargin=0.55*inch)
    styles = getSampleStyleSheet(); story = [Paragraph("CareTrack · Medical Summary", styles["Title"]), Paragraph(f"Generated {date.today():%d %B %Y} · Clinical reference", styles["Normal"]), Spacer(1, 14)]
    details = [["Child", child.name, "Age / gender", f"{child.age} / {child.gender}"], ["Date of birth", child.dob.strftime("%d %b %Y"), "Blood group", child.blood_group], ["Allergies", child.allergies, "Conditions", child.conditions], ["Emergency notes", child.emergency_notes, "", ""]]
    t=Table(details, colWidths=[1.05*inch,2.25*inch,1.05*inch,2.25*inch]); t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#e8f5ef")),("GRID",(0,0),(-1,-1),.4,colors.white),("VALIGN",(0,0),(-1,-1),"TOP"),("FONTSIZE",(0,0),(-1,-1),8), ("LEFTPADDING",(0,0),(-1,-1),7), ("TOPPADDING",(0,0),(-1,-1),6)])); story += [Paragraph("Child details",styles["Heading2"]),t,Spacer(1,12)]
    def section(title, rows, widths):
        story.append(Paragraph(title, styles["Heading2"]))
        if rows:
            table=Table(rows, repeatRows=1, colWidths=widths); table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#187568")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.35,colors.HexColor("#dce5df")),("FONTSIZE",(0,0),(-1,-1),7.5),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f7f8f3")])]))
            story.extend([table,Spacer(1,10)])
        else: story.extend([Paragraph("No records available.",styles["Normal"]),Spacer(1,8)])
    vs=sorted(child.vaccines,key=lambda x:x.due_date,reverse=True)
    section("Immunizations",[["Vaccine","Due","Status","Date given"]]+[[v.name,v.due_date.strftime("%d %b %Y"),v.status,v.administered_date.strftime("%d %b %Y") if v.administered_date else "—"] for v in vs], [1.7*inch,1.45*inch,1.4*inch,2.05*inch])
    gs=sorted(child.growth,key=lambda x:x.recorded_on,reverse=True)
    section("Growth history",[["Date","Height","Weight","BMI"]]+[[g.recorded_on.strftime("%d %b %Y"),f"{g.height_cm} cm",f"{g.weight_kg} kg",str(g.bmi)] for g in gs], [1.6*inch,1.6*inch,1.6*inch,1.8*inch])
    visits=sorted(child.visits,key=lambda x:x.visited_on,reverse=True)
    section("Doctor visits",[["Date","Doctor","Reason","Prescription"]]+[[v.visited_on.strftime("%d %b %Y"),v.doctor,v.reason,v.prescription] for v in visits], [1*inch,1.4*inch,2*inch,2.2*inch])
    ws=sorted(child.wellness,key=lambda x:x.recorded_on,reverse=True)
    section("Latest wellness",[["Date","Mood","Sleep","Social engagement","Notes"]]+[[w.recorded_on.strftime("%d %b %Y"),f"{w.mood}/5",w.sleep_quality,w.social_engagement,w.notes] for w in ws[:1]], [1.05*inch,.7*inch,1.2*inch,1.5*inch,2.15*inch])
    story.append(Paragraph("Generated for clinical reference. Verify details with source records and a qualified clinician. BMI-for-age percentiles are the clinical standard for children.", styles["Italic"]))
    doc.build(story); out.seek(0)
    return send_file(out,mimetype="application/pdf",as_attachment=True,download_name=f"{child.name.replace(' ','_')}_medical_summary.pdf")


@app.route("/children/<int:child_id>/growth-data")
@login_required
def growth_data(child_id):
    child = visible_child(child_id)
    records = Growth.query.filter_by(child_id=child.id).order_by(Growth.recorded_on).all()
    return jsonify({"labels": [x.recorded_on.strftime("%b %Y") for x in records], "height": [x.height_cm for x in records], "weight": [x.weight_kg for x in records]})


def seed_database():
    if User.query.first(): return
    for email, name, role in [("caretaker@caretrack.org", "Ananya Rao", "Caretaker"), ("doctor@caretrack.org", "Dr. Meera Shah", "Doctor"), ("admin@caretrack.org", "CareTrack Admin", "Admin")]:
        u = User(email=email, name=name, role=role); u.set_password("demo123"); db.session.add(u)
    names = [
        ("Aarav Kumar", 2, "Boy", "O+", "Peanuts", "Asthma action plan in file", "Mild asthma"),
        ("Diya Patel", 4, "Girl", "A+", "None known", "Call caretaker Kavita for urgent concerns", "None recorded"),
        ("Kabir Singh", 6, "Boy", "B+", "Dust", "Inhaler kept with nurse", "Seasonal allergic rhinitis"),
        ("Meera Nair", 8, "Girl", "AB+", "None known", "Emergency contact: centre supervisor", "None recorded"),
        ("Arjun Das", 10, "Boy", "A-", "Eggs", "Monitor for food reaction", "Iron deficiency, under review"),
        ("Sana Khan", 12, "Girl", "O-", "None known", "No acute concerns", "None recorded"),
        ("Rohan Verma", 14, "Boy", "B-", "Penicillin", "Penicillin allergy: avoid beta-lactam antibiotics", "None recorded"),
        ("Isha Reddy", 16, "Girl", "O+", "None known", "No acute concerns", "Migraine, managed with clinician plan"),
    ]
    today = date.today()
    schedule = [("BCG", 0), ("OPV-0", 0), ("OPV-1", 45), ("Pentavalent-1", 45), ("OPV-2", 75), ("Pentavalent-2", 75), ("OPV-3", 105), ("Pentavalent-3", 105), ("MR-1", 270), ("DPT Booster-1", 540), ("OPV Booster", 540), ("MR-2", 540), ("DPT Booster-2", 5*365), ("Td", 10*365), ("Td", 16*365)]
    for idx, (name, age, gender, blood, allergy, emergency, conditions) in enumerate(names):
        dob = today - timedelta(days=age*365 + 42 + idx*11)
        child = Child(name=name, dob=dob, gender=gender, blood_group=blood, allergies=allergy, emergency_notes=emergency, conditions=conditions)
        db.session.add(child); db.session.flush()
        for vname, days in schedule:
            due = dob + timedelta(days=days)
            administered = due + timedelta(days=4) if due < today - timedelta(days=40) and (days + idx*17) % 5 != 0 else None
            if due <= today + timedelta(days=120) or administered:
                db.session.add(Vaccination(child_id=child.id, name=vname, due_date=due, administered_date=administered, notes="Demo record · verify against immunization card" if administered else "Confirm with clinician and immunization card"))
        base_h, base_w = 86 + (age-2)*5.3, 11 + (age-2)*2.4
        for month in range(6, -1, -1):
            d = today - timedelta(days=month*30)
            db.session.add(Growth(child_id=child.id, recorded_on=d, height_cm=round(base_h + (5-month)*0.35, 1), weight_kg=round(base_w + (5-month)*0.24, 1)))
        db.session.add(Meal(child_id=child.id, logged_on=today, meal_type="Daily total", calories=(1550 if age < 10 else 2050) - (idx % 3)*70, protein_g=round(42 + idx*2.2, 1), notes="Balanced meals; fruit and milk included"))
        for w in range(8):
            mood = (1 if w == 0 else 2) if idx == 6 and w < 2 else max(3, 5 - ((idx+w) % 3))
            db.session.add(Wellness(child_id=child.id, recorded_on=today-timedelta(days=7*w), mood=mood, sleep_quality=["Good", "Fair", "Good", "Good"][w%4], social_engagement=["Engaged", "Active", "Engaged", "Quiet"][w%4], notes="Weekly caretaker check-in" if mood > 2 else "Reports feeling low; follow up gently"))
        for days_ago in range(13, -1, -1):
            if days_ago == 0: continue
            db.session.add(Meal(child_id=child.id, logged_on=today-timedelta(days=days_ago), meal_type="Daily total", calories=max(700, int(target_for_age(age)[0] * (0.82 + ((idx+days_ago)%5)*0.045))), protein_g=round(target_for_age(age)[1] * (0.85 + ((idx+days_ago)%4)*0.05),1), notes="Daily meals and supplements recorded"))
        db.session.add(Visit(child_id=child.id, visited_on=today-timedelta(days=35+idx*3), doctor="Dr. Meera Shah", reason="Routine health review", prescription="Continue current care plan; review at next visit" if conditions != "None recorded" else "No medication prescribed"))
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_database()


if __name__ == "__main__":
    app.run(debug=os.environ.get("CARETRACK_DEBUG", "0") == "1", port=int(os.environ.get("PORT", 5000)))

