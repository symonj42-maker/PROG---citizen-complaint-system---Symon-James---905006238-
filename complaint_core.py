"""Citizen Complaint System - OOP core (no database or GUI yet).

Task map (PROG211):
  Task 2 Classes & Objects   -> Person, Citizen, Officer, Admin, Complaint + subclasses
  Task 3 Data Structures     -> ComplaintManager (dict), lists, tuples
  Task 4 Encapsulation       -> private attributes, @property, setters
  Task 5 Inheritance         -> single (Citizen), hierarchical (Road/Water/Electricity),
                                multiple (Officer inherits Person + Notifiable), super()
  Task 6 Polymorphism        -> abstract Person / Complaint, overridden methods
"""
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum


# ---------------------------------------------------------------- constants
class Status(Enum):
    SUBMITTED = "Submitted"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    REJECTED = "Rejected"


# Tuples = immutable values (extra credit)
ALLOWED_TRANSITIONS = {
    Status.SUBMITTED: (Status.IN_PROGRESS, Status.REJECTED),
    Status.IN_PROGRESS: (Status.RESOLVED, Status.REJECTED),
    Status.RESOLVED: (),
    Status.REJECTED: (),
}
CATEGORIES = ("Road", "Water", "Electricity")


# ------------------------------------------------------------------- mixin
class Notifiable:
    """Second parent class, used for multiple inheritance."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)  # passes name, phone on to Person
        self._inbox = []

    def notify(self, message):
        self._inbox.append(message)

    @property
    def inbox(self):
        return list(self._inbox)  # copy, so the original stays protected


# ------------------------------------------------------------------ people
class Person(ABC):
    """Abstract base class for all users."""

    _id_counter = 0  # class variable

    def __init__(self, name, phone):
        Person._id_counter += 1
        self._person_id = Person._id_counter
        self.name = name    # goes through the setter
        self.phone = phone  # goes through the setter
        super().__init__()

    @staticmethod
    def is_valid_phone(phone):
        digits = phone.replace("+", "").replace(" ", "").replace("-", "")
        return digits.isdigit() and 8 <= len(digits) <= 12

    @property
    def person_id(self):
        return self._person_id

    def set_id(self, db_id):
        """Used by the database layer to give the object its stored id."""
        self._person_id = db_id

    @property
    def name(self):
        return self.__name

    @name.setter
    def name(self, value):
        if not value or not value.strip():
            raise ValueError("Name cannot be empty.")
        self.__name = value.strip()

    @property
    def phone(self):
        return self.__phone

    @phone.setter
    def phone(self, value):
        if not Person.is_valid_phone(value):
            raise ValueError(f"Invalid phone number: {value}")
        self.__phone = value

    @abstractmethod
    def get_role(self):
        """Every subclass must state its role."""

    def __str__(self):
        return f"[{self.get_role()}] #{self.person_id} {self.name} ({self.phone})"


class Citizen(Notifiable, Person):
    def __init__(self, name, phone, address):
        super().__init__(name, phone)
        self.address = address
        self._complaint_ids = []

    def get_role(self):
        return "Citizen"

    def record_complaint(self, complaint_id):
        if complaint_id not in self._complaint_ids:
            self._complaint_ids.append(complaint_id)

    def forget_complaint(self, complaint_id):
        if complaint_id in self._complaint_ids:
            self._complaint_ids.remove(complaint_id)

    @property
    def complaint_ids(self):
        return tuple(self._complaint_ids)


class Officer(Notifiable, Person):
    def __init__(self, name, phone, department):
        super().__init__(name, phone)
        self._department = department
        self._assigned = []

    def get_role(self):
        return "Officer"

    @property
    def department(self):
        return self._department

    @department.setter
    def department(self, value):
        if not value or not value.strip():
            raise ValueError("Department cannot be empty.")
        self._department = value.strip()

    @property
    def assigned(self):
        return tuple(self._assigned)

    def take_case(self, complaint):
        if complaint.get_department() != self._department:
            raise ValueError(
                f"{self.name} works in {self._department}, "
                f"not {complaint.get_department()}."
            )
        if complaint.complaint_id not in self._assigned:
            self._assigned.append(complaint.complaint_id)

    def release_case(self, complaint_id):
        if complaint_id in self._assigned:
            self._assigned.remove(complaint_id)

    def update_status(self, complaint, new_status):
        complaint.change_status(new_status, self)


class Admin(Officer):
    """Hierarchical inheritance: Person -> Officer -> Admin."""

    def __init__(self, name, phone):
        super().__init__(name, phone, "Administration")

    def get_role(self):  # overriding
        return "Admin"

    def take_case(self, complaint):  # admins may handle any department
        if complaint.complaint_id not in self._assigned:
            self._assigned.append(complaint.complaint_id)

    def remove_complaint(self, manager, complaint_id):
        return manager.delete_complaint(complaint_id)


# -------------------------------------------------------------- complaints
class Complaint(ABC):
    """Abstract base class. Subclasses decide department and priority."""

    _counter = 0

    def __init__(self, citizen, title, description, location):
        Complaint._counter += 1
        self._complaint_id = Complaint._counter
        self._citizen = citizen
        self.title = title
        self.description = description
        self._location = location
        self._status = Status.SUBMITTED
        self._officer = None
        self._created_at = datetime.now()
        self._history = [(self._created_at, Status.SUBMITTED)]  # list of tuples

    # ---- abstract methods (polymorphism)
    @abstractmethod
    def get_department(self):
        """Which department handles this complaint."""

    @abstractmethod
    def get_priority(self):
        """Return 'High', 'Medium' or 'Low'."""

    @abstractmethod
    def get_extra(self):
        """Subclass-specific data as {column_name: value} for the database."""

    # ---- class method
    @classmethod
    def category(cls):
        return cls.__name__.replace("Complaint", "")

    # ---- properties
    @property
    def complaint_id(self):
        return self._complaint_id

    @property
    def citizen(self):
        return self._citizen

    @property
    def title(self):
        return self.__title

    @title.setter
    def title(self, value):
        if not value or len(value.strip()) < 3:
            raise ValueError("Title must be at least 3 characters.")
        self.__title = value.strip()

    @property
    def description(self):
        return self._description

    @description.setter
    def description(self, value):
        if not value or not value.strip():
            raise ValueError("Description cannot be empty.")
        self._description = value.strip()

    @property
    def location(self):
        return self._location

    @location.setter
    def location(self, value):
        if not value or not value.strip():
            raise ValueError("Location cannot be empty.")
        self._location = value.strip()

    @property
    def status(self):
        return self._status

    @property
    def officer(self):
        return self._officer

    @property
    def history(self):
        return tuple(self._history)

    # ---- behaviour
    def assign(self, officer):
        officer.take_case(self)
        self._officer = officer

    def change_status(self, new_status, officer):
        if new_status not in ALLOWED_TRANSITIONS[self._status]:
            raise ValueError(
                f"Cannot move from {self._status.value} to {new_status.value}."
            )
        if self._officer is not officer and not isinstance(officer, Admin):
            raise PermissionError("Only the assigned officer or an Admin can do that.")
        self._status = new_status
        self._history.append((datetime.now(), new_status))
        self._citizen.notify(
            f"Complaint #{self._complaint_id} is now {new_status.value}."
        )

    def restore(self, complaint_id, status, officer, created_at, history):
        """Give the object its stored state (used by the database layer)."""
        old_id = self._complaint_id
        if self._officer is not None:
            self._officer.release_case(old_id)  # drop the temporary id
        self._complaint_id = complaint_id
        self._citizen.record_complaint(complaint_id)
        self._status = status
        self._created_at = created_at
        self._history = list(history)
        self._officer = None
        if officer is not None:
            officer.take_case(self)
            self._officer = officer

    def __str__(self):
        who = self._officer.name if self._officer else "Unassigned"
        return (
            f"#{self._complaint_id} [{self.category()}] {self.title} | "
            f"{self._status.value} | {self.get_priority()} priority | {who}"
        )


class RoadComplaint(Complaint):
    def __init__(self, citizen, title, description, location, severity):
        super().__init__(citizen, title, description, location)
        self.__severity = severity

    def get_department(self):
        return "Roads"

    def get_extra(self):
        return {"severity": self.__severity}

    def get_priority(self):
        return "High" if self.__severity >= 4 else "Medium" if self.__severity >= 2 else "Low"


class WaterComplaint(Complaint):
    def __init__(self, citizen, title, description, location, households_affected):
        super().__init__(citizen, title, description, location)
        self.__households = households_affected

    def get_department(self):
        return "Water"

    def get_extra(self):
        return {"households_affected": self.__households}

    def get_priority(self):
        return "High" if self.__households >= 50 else "Medium" if self.__households >= 10 else "Low"


class ElectricityComplaint(Complaint):
    def __init__(self, citizen, title, description, location, is_outage):
        super().__init__(citizen, title, description, location)
        self.__is_outage = is_outage

    def get_department(self):
        return "Electricity"

    def get_extra(self):
        return {"is_outage": self.__is_outage}

    def get_priority(self):
        return "High" if self.__is_outage else "Low"


# ----------------------------------------------------------------- manager
class ComplaintManager:
    """Holds objects in memory (dict). The database layer will replace this later."""

    def __init__(self):
        self._complaints = {}  # id -> Complaint

    def add_complaint(self, complaint):
        self._complaints[complaint.complaint_id] = complaint
        complaint.citizen.record_complaint(complaint.complaint_id)
        return complaint

    def get_complaint(self, complaint_id):
        if complaint_id not in self._complaints:
            raise KeyError(f"No complaint with id {complaint_id}.")
        return self._complaints[complaint_id]

    def update_complaint(self, complaint_id, title=None, description=None):
        c = self.get_complaint(complaint_id)
        if title is not None:
            c.title = title
        if description is not None:
            c.description = description
        return c

    def delete_complaint(self, complaint_id):
        return self._complaints.pop(complaint_id)

    def filter_by_status(self, status):
        return [c for c in self._complaints.values() if c.status == status]

    def display_all(self):
        if not self._complaints:
            print("No complaints stored.")
        for c in self._complaints.values():
            print(c)


# -------------------------------------------------------------------- demo
if __name__ == "__main__":
    manager = ComplaintManager()

    aminata = Citizen("Aminata Kamara", "+232 76 123456", "12 Wilkinson Rd, Freetown")
    musa = Officer("Musa Bangura", "+232 77 654321", "Roads")
    admin = Admin("Fatmata Sesay", "+232 78 111222")
    for p in (aminata, musa, admin):
        print(p)

    # Polymorphism: same calls, different behaviour per subclass
    c1 = manager.add_complaint(
        RoadComplaint(aminata, "Large pothole", "Deep hole near the junction", "Wilkinson Rd", 5))
    c2 = manager.add_complaint(
        WaterComplaint(aminata, "No water supply", "Dry taps for 3 days", "Congo Cross", 80))
    c3 = manager.add_complaint(
        ElectricityComplaint(aminata, "Street light out", "Dark street at night", "Lumley", False))

    print("\n--- All complaints")
    manager.display_all()

    print("\n--- Workflow")
    c1.assign(musa)
    musa.update_status(c1, Status.IN_PROGRESS)
    musa.update_status(c1, Status.RESOLVED)
    print(c1)
    print("Citizen inbox:", aminata.inbox)

    print("\n--- Error handling")
    for action in (
        lambda: musa.update_status(c1, Status.IN_PROGRESS),  # invalid transition
        lambda: c2.assign(musa),                             # wrong department
        lambda: Citizen("", "+232 76 123456", "x"),          # empty name
        lambda: Citizen("Test", "abc", "x"),                 # bad phone
    ):
        try:
            action()
        except (ValueError, PermissionError) as err:
            print("Blocked:", err)

    print("\n--- Admin deletes a complaint")
    admin.remove_complaint(manager, c3.complaint_id)
    manager.display_all()
