# api.py
from fastapi import FastAPI
from sqlalchemy import create_engine, Column, String, Float
from sqlalchemy.orm import declarative_base

app = FastAPI()
Base = declarative_base()
engine = create_engine("sqlite:///jobs.db")

class Application(Base):
    __tablename__ = "applications"
    id = Column(String, primary_key=True)
    title = Column(String)
    company = Column(String)
    platform = Column(String)
    status = Column(String)   # pending / applied / rejected
    match_score = Column(Float)

Base.metadata.create_all(engine)

@app.get("/applications")
def list_applications():
    # return all tracked applications
    pass

@app.post("/applications/{id}/approve")
def approve_application(id: str):
    # trigger the apply flow for this job
    pass