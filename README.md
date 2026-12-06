# Citizen Complaint System

A desktop application where citizens file complaints about public services (roads, water, electricity), officers handle them, and admins oversee everything. Built for PROG211 Object-Oriented Programming 1 at Limkokwing University of Creative Technology, Sierra Leone (Semester 3, September 2026 to February 2027).

>
Stack: Python 3 (OOP) + PyQt6 (GUI) + PostgreSQL (psycopg2)

Team: [Member 1 name], [Member 2 name], [Member 3 name]
Lecturers added as collaborators: [Amandus Benjamin Coker], [Sheik Umar Kanu]

---

## Features

- File, edit, assign and delete complaints in three categories: Road, Water, Electricity.
- Each complaint gets an automatic priority (High / Medium / Low) based on its category details (severity, households affected, or outage).
- A fixed status flow: Submitted → In Progress → Resolved, or Rejected. Invalid moves are blocked in both the Python code and the database.
- Officers can only take complaints from their own department. Admins can take any.
- Citizens receive a notification whenever their complaint changes status.
- Manage citizens, officers and admins from their own tabs, with search.
- Full status history for every complaint.

## Project structure

```
complaint_core.py        OOP core: classes, inheritance, polymorphism
database.py              PostgreSQL layer (psycopg2), maps rows to objects
gui.py                   PyQt6 interface (Complaints, Citizens, Officers tabs)
sql/                     PostgreSQL schema and sample data (01 to 03)
docs/                    UML class diagram and GUI screenshots
```

## How it works

```
 PyQt6 GUI (gui.py)  ->  OOP classes (complaint_core.py)  ->  database.py  ->  PostgreSQL
```

The GUI never writes SQL. It creates and changes Python objects, and `database.py` saves them to PostgreSQL and rebuilds objects when loading.

## OOP concepts applied (PROG211 tasks)

| Task | Where
| 1. GUI (PyQt6) | `gui.py`: forms, tables, CRUD buttons linked to PostgreSQL
| 2. Classes and objects `Person`, `Citizen`, `Officer`, `Admin`, `Complaint` and its subclasses. Instance, class (`Complaint.category()`) and static (`Person.is_valid_phone()`) methods
| 3. Data structures | `ComplaintManager` (dict of complaints), lists for history and inbox, tuples (`ALLOWED_TRANSITIONS`, `CATEGORIES`) 
| 4. Encapsulation | Private attributes with `@property` getters and validating setters 
| 5. Inheritance | Single: `Citizen`. Hierarchical: `Person → Officer → Admin` and `Complaint → Road/Water/Electricity`. Multiple: `Officer(Notifiable, Person)`. `super()` is used throughout 
| 6. Polymorphism and interfaces | Abstract `Person` and `Complaint`; each subclass overrides `get_priority()` and `get_department()`. In the GUI, `CitizensTab` and `OfficersTab` override hooks of the `PeopleTab` base class |
| 7. PostgreSQL | `database.py` with psycopg2, plus the schema in `sql/` (full database work is in the DCOMP 114 repository)

## Setup

Requirements: Python 3.10 or newer, PostgreSQL 12 or newer.

1. Clone the repository and install the dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Create a database named `Complaint system` and run the scripts in `sql/` in this order (pgAdmin: open each file in the Query Tool and press F5):

   `01_schema.sql` → `02_advanced.sql` → `03_sample_data.sql`

   > `01_schema.sql` drops and recreates every table, so running it again resets all data.

3. Set your database password (optional, the login window also asks for it):

   ```bash
   # Windows (PowerShell)
   $env:DB_PASSWORD = "your-password"
   # macOS / Linux
   export DB_PASSWORD="your-password"
   ```

4. Start the app:

   bash
   python gui.py
   

   In the login window, enter host (`localhost`), port (`5432`), database (`Complaint system`), user and password.

## Example usage

Using the GUI

1. Open the **Complaints** tab and click **Add**.
2. Choose category `Road`, citizen `Aminata Kamara`, title `Large pothole`, location `Wilkinson Road`, severity `5`, then Save.
3. Select the new row, click Assign officer and choose a Roads officer.
4. Click Change status and move it to `In Progress`, then `Resolved`.

Result: the row shows priority `High` (severity 4 or above), the status changes, and the citizen gets a notification for each change.

Using the OOP core on its own (`python complaint_core.py`):

```
[Citizen] #1 Aminata Kamara (+232 76 123456)
[Officer] #2 Musa Bangura (+232 77 654321)
[Admin] #3 Fatmata Sesay (+232 78 111222)

#1 [Road] Large pothole | Submitted | High priority | Unassigned
#2 [Water] No water supply | Submitted | High priority | Unassigned

--- Error handling
Blocked: Cannot move from Resolved to In Progress.
Blocked: Musa Bangura works in Roads, not Water.
Blocked: Name cannot be empty.
Blocked: Invalid phone number: abc
```

## Digital Public Goods (DPG) alignment

This section explains how the project follows the nine DPG Standard indicators. Items marked **TODO** are not finished yet; complete or remove them before submitting.

| # | DPG indicator | How this project addresses it 

| 1 | Relevance to the SDGs | Supports SDG 16 (peace, justice and strong institutions: accountable, transparent public services) and SDG 11 (sustainable cities: roads, water and power). |
| 2 | Open licensing | Source code is released under the MIT License (see `LICENSE`). |
| 3 | Clear ownership | Owned by the project team listed above; contributions are tracked in the Git history. |
| 4 | Platform independence | Built only on open-source tools (Python, PyQt6, PostgreSQL). Runs on Windows, macOS and Linux. |
| 5 | Documentation | This README, the UML class diagram in `docs/`, the database repository's README and the group report. |
| 6 | Data extraction | Data lives in standard PostgreSQL tables and can be exported with `pg_dump` or `COPY`. **TODO:** add a CSV export button in the GUI. |
| 7 | Privacy and applicable laws | Stores only the minimum personal data (name, phone, address). No credentials are stored in the code; the password comes from the login window or the `DB_PASSWORD` environment variable. **TODO:** add a short data-protection note on who can see citizen data. |
| 8 | Standards and best practices | Uses a 3NF database design and parameterised SQL queries (values are never pasted into SQL strings). 
| 9 | Do no harm | Phone numbers and addresses are personal data, so the database should run on a trusted machine and not be shared publicly. Status changes are logged in a history table for accountability. |

Screenshots of each tab are in `docs/screenshots/`.

Accessibility and usability: buttons have keyboard shortcuts (`Alt` + underlined letter) and tooltips, tables can be searched and filtered, and errors are shown in plain language.

## Testing

- `python complaint_core.py` runs the OOP demo, including blocked invalid actions.
- `python test_database.py` checks saving, loading, assigning and deleting through PostgreSQL.
- The database rule tests (PASS or FAIL) and their results are in the DCOMP 114 database repository.

## Limitations

- Desktop only; there is no web or mobile interface.
- No user login or passwords inside the app: anyone who can connect to the database can use every tab.
- Phone numbers are checked for format only, not verified.

## License

MIT License. See `LICENSE`.
