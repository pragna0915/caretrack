"""Create the CareTrack demo database and eight sample child profiles."""
from app import app, db, seed_database

with app.app_context():
    db.drop_all()
    db.create_all()
    seed_database()
    print("CareTrack demo database reset with eight child profiles. Demo users use password demo123.")

