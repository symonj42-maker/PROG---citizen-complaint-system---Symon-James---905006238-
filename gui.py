"""PyQt6 GUI for the Citizen Complaint System.

Part 1: connection dialog, main window with tabs, and the Complaints tab
(table + add / edit / assign / change status / delete, all saved to PostgreSQL).
Part 2: Citizens and Officers tabs (search, add / edit / delete, saved to PostgreSQL).

Run with:  python gui.py
Needs:     pip install PyQt6 psycopg2-binary
"""
import os
import sys

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QAbstractItemView,
    QVBoxLayout,
    QWidget,
)

from complaint_core import (
    ALLOWED_TRANSITIONS,
    Admin,
    Citizen,
    ElectricityComplaint,
    Officer,
    Person,
    RoadComplaint,
    Status,
    WaterComplaint,
)
from database import ComplaintDatabase, DatabaseError

CATEGORY_CLASSES = {
    "Road": RoadComplaint,
    "Water": WaterComplaint,
    "Electricity": ElectricityComplaint,
}
# which form field feeds each subclass constructor
EXTRA_FIELD = {"Road": "severity", "Water": "households", "Electricity": "outage"}

DEPARTMENTS = ("Roads", "Water", "Electricity")
PRIORITY_COLORS = {"High": "#F7C1C1", "Medium": "#FAC775"}


def show_error(parent, error):
    QMessageBox.warning(parent, "Could not complete that", str(error))


# ------------------------------------------------------------ connection
class ConnectDialog(QDialog):
    """Asks for the PostgreSQL connection details."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connect to PostgreSQL")
        self.host = QLineEdit("localhost")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(5432)
        self.dbname = QLineEdit("Complaint system")
        self.user = QLineEdit("postgres")
        self.password = QLineEdit(os.environ.get("DB_PASSWORD", ""))
        self.password.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout(self)
        form.addRow("&Host:", self.host)
        form.addRow("&Port:", self.port)
        form.addRow("&Database:", self.dbname)
        form.addRow("&User:", self.user)
        form.addRow("Pass&word:", self.password)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def settings(self):
        return {
            "host": self.host.text().strip(),
            "port": self.port.value(),
            "dbname": self.dbname.text().strip(),
            "user": self.user.text().strip(),
            "password": self.password.text(),
        }


# ----------------------------------------------------------- complaint form
class ComplaintForm(QDialog):
    """Add form (new complaint) or edit form (title, description, location only)."""

    def __init__(self, citizens, complaint=None, parent=None):
        super().__init__(parent)
        self._editing = complaint is not None
        self.setWindowTitle("Edit complaint" if self._editing else "New complaint")
        self.setMinimumWidth(380)

        self.category = QComboBox()
        self.category.addItems(list(CATEGORY_CLASSES))
        self.citizen = QComboBox()
        for person in citizens:
            self.citizen.addItem(f"{person.name} ({person.phone})", person)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Short summary, e.g. Large pothole")
        self.description = QPlainTextEdit()
        self.description.setFixedHeight(80)
        self.location = QLineEdit()
        self.severity = QSpinBox()
        self.severity.setRange(1, 5)
        self.severity.setToolTip("1 = minor, 5 = dangerous")
        self.households = QSpinBox()
        self.households.setRange(0, 1_000_000)
        self.outage = QCheckBox("Power is completely out")

        self.form = QFormLayout(self)
        self.form.addRow("&Category:", self.category)
        self.form.addRow("C&itizen:", self.citizen)
        self.form.addRow("&Title:", self.title_edit)
        self.form.addRow("&Description:", self.description)
        self.form.addRow("&Location:", self.location)
        self.form.addRow("Se&verity (1-5):", self.severity)
        self.form.addRow("&Households affected:", self.households)
        self.form.addRow("Outage:", self.outage)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)

        self.category.currentTextChanged.connect(self._show_extra_field)
        if self._editing:
            self._prefill(complaint)
        self._show_extra_field(self.category.currentText())

    def _prefill(self, complaint):
        self.category.setCurrentText(complaint.category())
        self.title_edit.setText(complaint.title)
        self.description.setPlainText(complaint.description)
        self.location.setText(complaint.location)
        extra = complaint.get_extra()
        self.severity.setValue(extra.get("severity") or 1)
        self.households.setValue(extra.get("households_affected") or 0)
        self.outage.setChecked(bool(extra.get("is_outage")))
        # only the text fields can change after a complaint is filed
        for widget in (self.category, self.citizen, self.severity,
                       self.households, self.outage):
            widget.setEnabled(False)

    def _show_extra_field(self, category):
        wanted = EXTRA_FIELD[category]
        for name, widget in (("severity", self.severity),
                             ("households", self.households),
                             ("outage", self.outage)):
            visible = name == wanted
            widget.setVisible(visible)
            label = self.form.labelForField(widget)
            if label is not None:
                label.setVisible(visible)

    def accept(self):
        if not self.title_edit.text().strip() or not self.location.text().strip():
            QMessageBox.information(self, "Missing details",
                                    "Please fill in the title and the location.")
            return
        super().accept()

    def values(self):
        return {
            "category": self.category.currentText(),
            "citizen": self.citizen.currentData(),
            "title": self.title_edit.text(),
            "description": self.description.toPlainText(),
            "location": self.location.text(),
            "severity": self.severity.value(),
            "households": self.households.value(),
            "outage": self.outage.isChecked(),
        }


# ----------------------------------------------------------- complaints tab
class ComplaintsTab(QWidget):
    COLUMNS = ("ID", "Category", "Title", "Location",
               "Citizen", "Officer", "Priority", "Status")

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._complaints = []  # objects shown in the table, same order as rows

        self.status_filter = QComboBox()
        self.status_filter.addItem("All", None)
        for status in Status:
            self.status_filter.addItem(status.value, status)
        self.status_filter.setToolTip("Show only complaints with this status")

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.doubleClicked.connect(self.edit_complaint)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Show:"))
        top.addWidget(self.status_filter)
        top.addStretch()
        layout.addLayout(top)
        layout.addWidget(self.table)

        row = QHBoxLayout()
        for text, tip, handler in (
            ("&Add", "File a new complaint", self.add_complaint),
            ("&Edit", "Edit the selected complaint", self.edit_complaint),
            ("A&ssign officer", "Assign an officer to the selected complaint", self.assign_officer),
            ("Change s&tatus", "Move the selected complaint to its next status", self.change_status),
            ("&Delete", "Delete the selected complaint", self.delete_complaint),
            ("&Refresh", "Reload from the database", self.refresh),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            row.addWidget(button)
        layout.addLayout(row)

        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.refresh()

    # ---- helpers
    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self._complaints):
            QMessageBox.information(self, "Select a complaint",
                                    "Click a row in the table first.")
            return None
        return self._complaints[row]

    def refresh(self):
        try:
            self._complaints = self._db.list_complaints(self.status_filter.currentData())
        except DatabaseError as err:
            show_error(self, err)
            return
        self.table.setRowCount(len(self._complaints))
        for row, c in enumerate(self._complaints):
            cells = (
                c.complaint_id, c.category(), c.title, c.location, c.citizen.name,
                c.officer.name if c.officer else "Unassigned",
                c.get_priority(), c.status.value,
            )
            for col, value in enumerate(cells):
                item = QTableWidgetItem(str(value))
                if col == 6 and value in PRIORITY_COLORS:
                    item.setBackground(QColor(PRIORITY_COLORS[value]))
                    item.setForeground(QColor("#222222"))
                self.table.setItem(row, col, item)

    # ---- CRUD actions
    def add_complaint(self):
        try:
            citizens = self._db.list_users("Citizen")
        except DatabaseError as err:
            show_error(self, err)
            return
        if not citizens:
            QMessageBox.information(self, "No citizens", "Add a citizen first.")
            return
        form = ComplaintForm(citizens, parent=self)
        if form.exec() != QDialog.DialogCode.Accepted:
            return
        v = form.values()
        try:
            cls = CATEGORY_CLASSES[v["category"]]  # polymorphism: pick the subclass
            complaint = cls(v["citizen"], v["title"], v["description"],
                            v["location"], v[EXTRA_FIELD[v["category"]]])
            self._db.add_complaint(complaint)
        except (ValueError, DatabaseError) as err:
            show_error(self, err)
        self.refresh()

    def edit_complaint(self, *_):
        complaint = self._selected()
        if complaint is None:
            return
        form = ComplaintForm([complaint.citizen], complaint, self)
        if form.exec() != QDialog.DialogCode.Accepted:
            return
        v = form.values()
        try:
            complaint.title = v["title"]            # setters validate the input
            complaint.description = v["description"]
            complaint.location = v["location"]
            self._db.save_complaint_changes(complaint)
        except (ValueError, DatabaseError) as err:
            show_error(self, err)
        self.refresh()

    def assign_officer(self):
        complaint = self._selected()
        if complaint is None:
            return
        try:
            staff = self._db.list_users("Officer") + self._db.list_users("Admin")
        except DatabaseError as err:
            show_error(self, err)
            return
        eligible = [s for s in staff
                    if isinstance(s, Admin) or s.department == complaint.get_department()]
        if not eligible:
            QMessageBox.information(
                self, "No officer available",
                f"No officer works in the {complaint.get_department()} department.")
            return
        labels = [f"{s.name} ({s.department})" for s in eligible]
        choice, ok = QInputDialog.getItem(self, "Assign officer", "Officer:", labels, 0, False)
        if not ok:
            return
        try:
            complaint.assign(eligible[labels.index(choice)])
            self._db.save_complaint_changes(complaint)
        except (ValueError, DatabaseError) as err:
            show_error(self, err)
        self.refresh()

    def change_status(self):
        complaint = self._selected()
        if complaint is None:
            return
        options = ALLOWED_TRANSITIONS[complaint.status]
        if not options:
            QMessageBox.information(
                self, "Closed",
                f"This complaint is {complaint.status.value} and cannot change again.")
            return
        labels = [s.value for s in options]
        choice, ok = QInputDialog.getItem(
            self, "Change status", f"Move from {complaint.status.value} to:", labels, 0, False)
        if not ok:
            return
        new_status = options[labels.index(choice)]
        try:
            if new_status != Status.REJECTED and complaint.officer is None:
                raise ValueError("Assign an officer before starting or resolving a complaint.")
            actor = complaint.officer
            if actor is None:  # only an Admin may reject an unassigned complaint
                admins = self._db.list_users("Admin")
                if not admins:
                    raise ValueError("No Admin exists to reject this complaint.")
                actor = admins[0]
            complaint.change_status(new_status, actor)
            self._db.save_complaint_changes(complaint)
        except (ValueError, PermissionError, DatabaseError) as err:
            show_error(self, err)
        self.refresh()

    def delete_complaint(self):
        complaint = self._selected()
        if complaint is None:
            return
        answer = QMessageBox.question(
            self, "Delete complaint",
            f"Delete complaint #{complaint.complaint_id} \"{complaint.title}\"?\n"
            "This cannot be undone.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._db.delete_complaint(complaint.complaint_id)
        except DatabaseError as err:
            show_error(self, err)
        self.refresh()


# ------------------------------------------------------------ person form
class PersonForm(QDialog):
    """Add / edit form for a citizen (kind="citizen") or an officer / admin (kind="staff")."""

    def __init__(self, kind, person=None, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._editing = person is not None
        noun = "citizen" if kind == "citizen" else "staff member"
        self.setWindowTitle(f"Edit {noun}" if self._editing else f"New {noun}")
        self.setMinimumWidth(360)

        self.name = QLineEdit()
        self.name.setMaxLength(100)
        self.phone = QLineEdit()
        self.phone.setMaxLength(20)
        self.phone.setPlaceholderText("+232 76 123456")
        self.address = QLineEdit()
        self.address.setMaxLength(200)
        self.role = QComboBox()
        self.role.addItems(["Officer", "Admin"])
        self.department = QComboBox()
        self.department.addItems(DEPARTMENTS)

        form = QFormLayout(self)
        form.addRow("&Name:", self.name)
        form.addRow("&Phone:", self.phone)
        if kind == "citizen":
            form.addRow("&Address:", self.address)
        else:
            form.addRow("&Role:", self.role)
            form.addRow("&Department:", self.department)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.role.currentTextChanged.connect(self._role_changed)
        if person is not None:
            self._prefill(person)
        self._role_changed(self.role.currentText())

    def _prefill(self, person):
        self.name.setText(person.name)
        self.phone.setText(person.phone)
        if self._kind == "citizen":
            self.address.setText(person.address)
        else:
            self.role.setCurrentText(person.get_role())
            self.role.setEnabled(False)  # a person's role cannot change later
            if person.get_role() == "Officer":
                self.department.setCurrentText(person.department)

    def _role_changed(self, role):
        # admins always belong to the Administration department
        self.department.setEnabled(role != "Admin")

    def accept(self):
        if not self.name.text().strip():
            QMessageBox.information(self, "Missing details", "Please enter a name.")
            return
        if not Person.is_valid_phone(self.phone.text().strip()):  # static method
            QMessageBox.information(
                self, "Invalid phone number",
                "Enter a phone number with 8 to 12 digits, e.g. +232 76 123456.")
            return
        if self._kind == "citizen" and not self.address.text().strip():
            QMessageBox.information(self, "Missing details", "Please enter an address.")
            return
        super().accept()

    def values(self):
        return {
            "name": self.name.text(),
            "phone": self.phone.text().strip(),
            "address": self.address.text().strip(),
            "role": self.role.currentText(),
            "department": self.department.currentText(),
        }


# ------------------------------------------------------------- people tabs
class PeopleTab(QWidget):
    """Base class for the Citizens and Officers tabs.

    It holds the table, the search box and the Add / Edit / Delete / Refresh
    buttons. Subclasses override the small hook methods below (polymorphism).
    """

    COLUMNS = ()
    NOUN = "person"

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._people = []  # objects shown in the table, same order as rows

        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Search {self.NOUN}s...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.doubleClicked.connect(self.edit_person)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.table)

        row = QHBoxLayout()
        for text, tip, handler in (
            ("&Add", f"Add a new {self.NOUN}", self.add_person),
            ("&Edit", f"Edit the selected {self.NOUN}", self.edit_person),
            ("&Delete", f"Delete the selected {self.NOUN}", self.delete_person),
            ("&Refresh", "Reload from the database", self.refresh),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            row.addWidget(button)
        layout.addLayout(row)

        self.refresh()

    # ---- hooks that each subclass overrides
    def _load(self):
        raise NotImplementedError

    def _counts(self):
        raise NotImplementedError

    def _cells(self, person, counts):
        raise NotImplementedError

    def _form(self, person=None):
        raise NotImplementedError

    def _create(self, values):
        raise NotImplementedError

    def _apply(self, person, values):
        raise NotImplementedError

    def _delete_note(self, person):
        return ""

    # ---- helpers
    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self._people):
            QMessageBox.information(self, f"Select a {self.NOUN}",
                                    "Click a row in the table first.")
            return None
        return self._people[row]

    def _apply_filter(self):
        text = self.search.text().strip().lower()
        for row in range(self.table.rowCount()):
            haystack = " ".join(
                self.table.item(row, col).text() for col in range(self.table.columnCount())
            ).lower()
            self.table.setRowHidden(row, text not in haystack)

    def refresh(self):
        try:
            self._people = self._load()
            counts = self._counts()
        except DatabaseError as err:
            show_error(self, err)
            return
        self.table.setRowCount(len(self._people))
        for row, person in enumerate(self._people):
            for col, value in enumerate(self._cells(person, counts)):
                self.table.setItem(row, col, QTableWidgetItem(str(value)))
        self._apply_filter()

    # ---- CRUD actions
    def add_person(self):
        form = self._form()
        if form.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            person = self._create(form.values())
            self._db.add_user(person)
        except (ValueError, DatabaseError) as err:
            show_error(self, err)
        self.refresh()

    def edit_person(self, *_):
        person = self._selected()
        if person is None:
            return
        form = self._form(person)
        if form.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self._apply(person, form.values())  # setters validate the input
            self._db.update_user(person)
        except (ValueError, DatabaseError) as err:
            self._db.forget_user(person.person_id)  # drop a half-edited cached copy
            show_error(self, err)
        self.refresh()

    def delete_person(self):
        person = self._selected()
        if person is None:
            return
        message = f"Delete {person.name}?\n"
        note = self._delete_note(person)
        if note:
            message += note + "\n"
        message += "This cannot be undone."
        answer = QMessageBox.question(self, f"Delete {self.NOUN}", message)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._db.delete_user(person.person_id)
        except DatabaseError as err:
            show_error(self, err)
        self.refresh()


class CitizensTab(PeopleTab):
    COLUMNS = ("ID", "Name", "Phone", "Address", "Complaints")
    NOUN = "citizen"

    def _load(self):
        return self._db.list_users("Citizen")

    def _counts(self):
        return self._db.citizen_complaint_counts()

    def _cells(self, person, counts):
        return (person.person_id, person.name, person.phone, person.address,
                counts.get(person.person_id, 0))

    def _form(self, person=None):
        return PersonForm("citizen", person, self)

    def _create(self, values):
        return Citizen(values["name"], values["phone"], values["address"])

    def _apply(self, person, values):
        person.name = values["name"]
        person.phone = values["phone"]
        person.address = values["address"]

    def _delete_note(self, person):
        return "All of their complaints will be deleted too."


class OfficersTab(PeopleTab):
    COLUMNS = ("ID", "Name", "Role", "Department", "Phone", "Open cases")
    NOUN = "staff member"

    def _load(self):
        staff = self._db.list_users("Officer") + self._db.list_users("Admin")
        return sorted(staff, key=lambda person: person.person_id)

    def _counts(self):
        return self._db.officer_case_counts()

    def _cells(self, person, counts):
        return (person.person_id, person.name, person.get_role(), person.department,
                person.phone, counts.get(person.person_id, 0))

    def _form(self, person=None):
        return PersonForm("staff", person, self)

    def _create(self, values):
        if values["role"] == "Admin":
            return Admin(values["name"], values["phone"])
        return Officer(values["name"], values["phone"], values["department"])

    def _apply(self, person, values):
        person.name = values["name"]
        person.phone = values["phone"]
        if person.get_role() == "Officer":  # admins stay in Administration
            person.department = values["department"]

    def _delete_note(self, person):
        return "Their cases will become unassigned."


# -------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, db):
        super().__init__()
        self._db = db
        self.setWindowTitle("Citizen Complaint System")
        self.resize(1000, 560)

        self.tabs = QTabWidget()
        self.complaints_tab = ComplaintsTab(db)
        self.citizens_tab = CitizensTab(db)
        self.officers_tab = OfficersTab(db)
        self.tabs.addTab(self.complaints_tab, "Complaints")
        self.tabs.addTab(self.citizens_tab, "Citizens")
        self.tabs.addTab(self.officers_tab, "Officers")
        self.tabs.currentChanged.connect(self._refresh_tab)
        self.setCentralWidget(self.tabs)
        self.statusBar().showMessage("Connected to the database")

    def _refresh_tab(self, index):
        """Reload a tab when it is opened so every tab shows current data."""
        self.tabs.widget(index).refresh()

    def closeEvent(self, event):
        self._db.close()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    db = None
    while db is None:
        dialog = ConnectDialog()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return 0
        candidate = ComplaintDatabase(**dialog.settings())
        try:
            candidate.connect()
            db = candidate
        except DatabaseError as err:
            QMessageBox.critical(None, "Connection failed", str(err))
    window = MainWindow(db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
