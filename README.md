# CareTrack

CareTrack is a locally runnable orphanage health and records demo aligned with UN SDG 3. It includes role-based sign-in, child health profiles, UIP-inspired vaccine milestones, growth and nutrition records, wellness check-ins, and a downloadable clinical summary PDF.

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python seed.py
python app.py
```

Then open <http://127.0.0.1:5000>.

Demo accounts (both use `demo123`):

- Caretaker: `caretaker@caretrack.org`
- Visiting doctor: `doctor@caretrack.org`

The SQLite database is created at `instance/caretrack.db`. `python seed.py` rebuilds the demo database and replaces existing records. The database is excluded from Git.

## Project structure

```text
caretrack/
├── app.py                     # Flask app, SQLAlchemy models, routes, and seed data
├── seed.py                    # Initialize and populate the local demo database
├── requirements.txt           # Python dependencies
├── README.md
└── templates/
    ├── base.html              # Responsive shell, navigation, and flash messages
    ├── login.html             # Demo sign-in
    ├── dashboard.html         # KPIs, wellness alert, and vaccine watch
    ├── children.html          # Searchable directory
    ├── child.html             # Overview and care tabs
    ├── child_form.html        # New child profile
    └── report.html            # Print-ready summary fallback
```

The PDF export is generated with ReportLab. Tailwind CSS and Chart.js load from their CDNs, so those visual features need an internet connection in the browser. Growth history and medical records remain local in SQLite.

## Roles

Caretakers can add children and record nutrition and wellness. Doctors can review profiles, record growth, administer vaccines, and add doctor visits. Both roles can export a medical summary. Passwords are stored as Werkzeug hashes.

## Privacy and clinical use

This is a college demonstration application with realistic fictional records. UIP milestone dates are planning prompts and must be checked against the current official schedule and each child's immunization card. Nutrition values are approximate planning targets. The BMI value is a screening aid; BMI-for-age percentiles are the clinical standard for children. Do not enter real children's data into this demo. A real deployment requires HTTPS, a production database, backups, audit controls, and review under applicable child-data privacy and healthcare rules.


## Deploy a demo

The repository includes a Render Blueprint (`render.yaml`). Create a private GitHub repository, push this project, then choose **New → Blueprint** in Render and select the repository. Render will create a free web service and assign a public onrender.com URL. The free service uses temporary local storage, so SQLite records can reset on restarts, redeploys, or idle spin-down. This demo uses fictional sample records only; do not enter real children's health information. GitHub Pages cannot run the Flask backend.

