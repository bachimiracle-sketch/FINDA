"""Shared Jinja2 environment. Routes import `templates` from here rather
than each constructing their own — avoids v1's pattern of HTML embedded as
Python f-strings directly in route functions (app.py was 3,760 lines of
that). See ARCHITECTURE.md §2/§10.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES_DIR = Path(__file__).parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
