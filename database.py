"""Database layer (psycopg2) for the Citizen Complaint System.

Saves OOP objects to PostgreSQL and rebuilds them from rows.
Needs:  pip install psycopg2-binary
"""
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

from complaint_core import (
    Admin,
    Citizen,
    ElectricityComplaint,
    Officer,
    RoadComplaint,
    Status,
    WaterComplaint,
)


class DatabaseError(Exception):
    """Raised for any connection or SQL problem."""


class ComplaintDatabase:
    def __init__(self, password, host="localhost", port=5432,
                 dbname="Complaint system", user="postgres"):
        self._params = {
            "host": host, "port": port, "dbname": dbname,
            "user": user, "password": password,
        }
        self._conn = None
        self._users = {}  # user_id -> object, so each person is one object

    # ------------------------------------------------------ connection
    def connect(self):
        try:
            self._conn = psycopg2.connect(**self._params)
        except psycopg2.OperationalError as err:
            raise DatabaseError(f"Could not connect: {err}") from err

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()

    @contextmanager
    def _transaction(self):
        """One cursor, committed on success and rolled back on error."""
        if self._conn is None:
            raise DatabaseError("Not connected. Call connect() first.")
        cur = self._conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cur
            self._conn.commit()
        except psycopg2.Error as err:
            self._conn.rollback()
            raise DatabaseError(str(err).strip()) from err
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    # ----------------------------------------------------------- users
    @staticmethod
    def _department_id(cur, name):
        cur.execute("SELECT department_id FROM departments WHERE name = %s", (name,))
        row = cur.fetchone()
        if row is None:
            raise DatabaseError(f"Unknown department: {name}")
        return row["department_id"]

    def add_user(self, person):
        """INSERT a Citizen, Officer or Admin and give it its stored id."""
        role = person.get_role()
        with self._transaction() as cur:
            if role == "Citizen":
                cur.execute(
                    "INSERT INTO users (name, phone, role, address) "
                    "VALUES (%s, %s, %s, %s) RETURNING user_id",
                    (person.name, person.phone, role, person.address),
                )
            else:
                dept_id = self._department_id(cur, person.department)
                cur.execute(
                    "INSERT INTO users (name, phone, role, department_id) "
                    "VALUES (%s, %s, %s, %s) RETURNING user_id",
                    (person.name, person.phone, role, dept_id),
                )
            person.set_id(cur.fetchone()["user_id"])
        self._users[person.person_id] = person
        return person

    def update_user(self, person):
        """UPDATE the name, phone and address or department of a stored user."""
        try:
            with self._transaction() as cur:
                if person.get_role() == "Citizen":
                    cur.execute(
                        "UPDATE users SET name = %s, phone = %s, address = %s "
                        "WHERE user_id = %s",
                        (person.name, person.phone, person.address, person.person_id),
                    )
                else:
                    dept_id = self._department_id(cur, person.department)
                    cur.execute(
                        "UPDATE users SET name = %s, phone = %s, department_id = %s "
                        "WHERE user_id = %s",
                        (person.name, person.phone, dept_id, person.person_id),
                    )
                if cur.rowcount == 0:
                    raise DatabaseError(f"No user with id {person.person_id}.")
        except DatabaseError:
            self._users.pop(person.person_id, None)  # cached copy may be out of date
            raise

    def delete_user(self, user_id):
        """DELETE a user. Citizen complaints go too; officers' cases become unassigned."""
        with self._transaction() as cur:
            cur.execute("DELETE FROM users WHERE user_id = %s RETURNING user_id", (user_id,))
            if cur.fetchone() is None:
                raise DatabaseError(f"No user with id {user_id}.")
        self._users.pop(user_id, None)

    _USER_SQL = (
        "SELECT u.user_id, u.name, u.phone, u.role, u.address, d.name AS department "
        "FROM users u LEFT JOIN departments d ON u.department_id = d.department_id"
    )

    def _build_user(self, cur, row):
        if row["user_id"] in self._users:
            return self._users[row["user_id"]]
        if row["role"] == "Citizen":
            person = Citizen(row["name"], row["phone"], row["address"])
        elif row["role"] == "Officer":
            person = Officer(row["name"], row["phone"], row["department"])
        else:
            person = Admin(row["name"], row["phone"])
        person.set_id(row["user_id"])
        cur.execute(
            "SELECT message FROM notifications WHERE user_id = %s "
            "ORDER BY notification_id", (row["user_id"],))
        for note in cur.fetchall():
            person.notify(note["message"])  # refill the inbox
        self._users[row["user_id"]] = person
        return person

    def get_user(self, user_id):
        with self._transaction() as cur:
            return self._get_user(cur, user_id)

    def _get_user(self, cur, user_id):
        if user_id in self._users:
            return self._users[user_id]
        cur.execute(self._USER_SQL + " WHERE u.user_id = %s", (user_id,))
        row = cur.fetchone()
        if row is None:
            raise DatabaseError(f"No user with id {user_id}.")
        return self._build_user(cur, row)

    def list_users(self, role=None):
        with self._transaction() as cur:
            if role:
                cur.execute(self._USER_SQL + " WHERE u.role = %s ORDER BY u.user_id", (role,))
            else:
                cur.execute(self._USER_SQL + " ORDER BY u.user_id")
            return [self._build_user(cur, row) for row in cur.fetchall()]

    # ------------------------------------------------------ complaints
    def add_complaint(self, complaint):
        """INSERT a new complaint (call this before adding it to a manager)."""
        extra = complaint.get_extra()
        officer = complaint.officer
        with self._transaction() as cur:
            cur.execute(
                """INSERT INTO complaints
                   (category, title, description, location, status,
                    citizen_id, officer_id,
                    severity, households_affected, is_outage)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING complaint_id, created_at""",
                (
                    complaint.category(), complaint.title, complaint.description,
                    complaint.location, complaint.status.value,
                    complaint.citizen.person_id,
                    officer.person_id if officer else None,
                    extra.get("severity"),
                    extra.get("households_affected"),
                    extra.get("is_outage"),
                ),
            )
            row = cur.fetchone()
            complaint.restore(row["complaint_id"], complaint.status, officer,
                              row["created_at"], complaint.history)
            self._sync_history(cur, complaint)
        return complaint

    def save_complaint_changes(self, complaint):
        """UPDATE title, description, location, status and officer, and log new history."""
        officer = complaint.officer
        with self._transaction() as cur:
            cur.execute(
                "UPDATE complaints SET title = %s, description = %s, location = %s, "
                "status = %s, officer_id = %s WHERE complaint_id = %s",
                (complaint.title, complaint.description, complaint.location,
                 complaint.status.value,
                 officer.person_id if officer else None, complaint.complaint_id),
            )
            if cur.rowcount == 0:
                raise DatabaseError(f"No complaint with id {complaint.complaint_id}.")
            self._sync_history(cur, complaint)

    @staticmethod
    def _sync_history(cur, complaint):
        """Insert history entries (and citizen notifications) not yet stored."""
        cid = complaint.complaint_id
        cur.execute("SELECT COUNT(*) AS n FROM complaint_history WHERE complaint_id = %s", (cid,))
        stored = cur.fetchone()["n"]
        officer = complaint.officer
        for index in range(stored, len(complaint.history)):
            when, status = complaint.history[index]
            changer = complaint.citizen.person_id if index == 0 else (
                officer.person_id if officer else None)
            cur.execute(
                "INSERT INTO complaint_history (complaint_id, status, changed_by, changed_at) "
                "VALUES (%s, %s, %s, %s)",
                (cid, status.value, changer, when),
            )
            if index > 0:
                cur.execute(
                    "INSERT INTO notifications (user_id, message) VALUES (%s, %s)",
                    (complaint.citizen.person_id,
                     f"Complaint #{cid} is now {status.value}."),
                )

    def _build_complaint(self, cur, row):
        citizen = self._get_user(cur, row["citizen_id"])
        officer = self._get_user(cur, row["officer_id"]) if row["officer_id"] else None
        common = (citizen, row["title"], row["description"], row["location"])
        if row["category"] == "Road":
            complaint = RoadComplaint(*common, row["severity"])
        elif row["category"] == "Water":
            complaint = WaterComplaint(*common, row["households_affected"])
        else:
            complaint = ElectricityComplaint(*common, row["is_outage"])
        cur.execute(
            "SELECT status, changed_at FROM complaint_history "
            "WHERE complaint_id = %s ORDER BY changed_at, history_id",
            (row["complaint_id"],),
        )
        history = [(h["changed_at"], Status(h["status"])) for h in cur.fetchall()]
        complaint.restore(row["complaint_id"], Status(row["status"]), officer,
                          row["created_at"], history)
        return complaint

    def get_complaint(self, complaint_id):
        with self._transaction() as cur:
            cur.execute("SELECT * FROM complaints WHERE complaint_id = %s", (complaint_id,))
            row = cur.fetchone()
            if row is None:
                raise DatabaseError(f"No complaint with id {complaint_id}.")
            return self._build_complaint(cur, row)

    def list_complaints(self, status=None):
        with self._transaction() as cur:
            if status is not None:
                cur.execute("SELECT * FROM complaints WHERE status = %s ORDER BY complaint_id",
                            (status.value,))
            else:
                cur.execute("SELECT * FROM complaints ORDER BY complaint_id")
            return [self._build_complaint(cur, row) for row in cur.fetchall()]

    def delete_complaint(self, complaint_id):
        with self._transaction() as cur:
            cur.execute(
                "DELETE FROM complaints WHERE complaint_id = %s "
                "RETURNING citizen_id, officer_id", (complaint_id,))
            row = cur.fetchone()
            if row is None:
                raise DatabaseError(f"No complaint with id {complaint_id}.")
        citizen = self._users.get(row["citizen_id"])
        if citizen is not None:
            citizen.forget_complaint(complaint_id)
        officer = self._users.get(row["officer_id"])
        if officer is not None:
            officer.release_case(complaint_id)

    # ------------------------------------------------------- summaries
    def citizen_complaint_counts(self):
        """Return {citizen_id: number of complaints} for the Citizens tab."""
        with self._transaction() as cur:
            cur.execute(
                "SELECT citizen_id, COUNT(*) AS n FROM complaints GROUP BY citizen_id")
            return {row["citizen_id"]: row["n"] for row in cur.fetchall()}

    def officer_case_counts(self):
        """Return {officer_id: open cases (Submitted or In Progress)}."""
        with self._transaction() as cur:
            cur.execute(
                "SELECT officer_id, COUNT(*) AS n FROM complaints "
                "WHERE officer_id IS NOT NULL "
                "AND status IN ('Submitted', 'In Progress') "
                "GROUP BY officer_id")
            return {row["officer_id"]: row["n"] for row in cur.fetchall()}

    def forget_user(self, user_id):
        """Drop a cached user so it is rebuilt from the database next time."""
        self._users.pop(user_id, None)
