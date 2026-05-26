# config.py
from pydantic import BaseModel
from typing import List, Optional

class UserProfile(BaseModel):
    name:                str
    email:               str
    phone:               str
    resume_path:         str = ""
    resume_text:         str = ""
    skills:              List[str] = []
    experience_years:    int = 0
    preferred_roles:     List[str] = []
    preferred_locations: List[str] = []
    current_salary:      str = ""
    expected_salary:     str = ""
    notice_period:       str = "30"
    linkedin_url:        str = ""
    portfolio_url:       str = ""
    summary:             str = ""
    gender:              str = ""
    age:                 Optional[int] = None

class PlatformConfig(BaseModel):
    enabled_platforms:        List[str]
    auto_apply:               bool  = False
    max_applications_per_day: int   = 20
    min_match_score:          float = 0.40
    pages_per_search:         int   = 1      # ← NEW: how many pages per role+location