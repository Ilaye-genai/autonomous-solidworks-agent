"""Per-session state. It lives in server memory only: nothing is written to a database."""
import re

sandboxes: dict = {}      # session id -> Daytona sandbox
emitters: dict = {}       # session id -> function that streams events to the browser
resets: dict = {}         # session id -> number of "New design" resets (a new LangGraph thread each time)
last_active: dict = {}    # session id -> last time the user did anything
timers: dict = {}         # session id -> seconds spent in the sandbox during the current request
requests_log: dict = {}   # session id -> what the user asked for, word for word
last_run: dict = {}       # session id -> metrics, code and params of the last good build
ran_code: dict = {}       # session id -> did the agent build something this round?
run_counts: dict = {}     # session id -> number of builds so far
param_notes: dict = {}    # session id -> note for the agent: the user moved the sliders
stop_flags: set = set()   # sessions whose Stop button was pressed
busy: set = set()         # sessions with a chat run or a slider rebuild in progress
ui_shown: set = set()     # sessions where the agent just put buttons on screen


def clean(sid: str) -> str:
    return re.sub(r"\W", "", sid)[:40] or "default"
