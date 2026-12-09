ROLE_EMPLOYEE = "employee"
ROLE_ADMIN = "admin"

DEPARTMENTS = [
    "HR",
    "IT Support",
    "Finance and Payroll",
    "Employee Onboarding",
    "Training and Development",
    "General Company Information",
]

# Replace with your organisation's real contacts (or load from a table/CMS later).
DEPARTMENT_INFO = {
    "HR": {
        "email": "hr-support@acmecorp.com", "channel": "#ask-hr", "portal": "HR Portal > Help Desk",
        "hours": "Mon-Fri 09:00-18:00", "covers": "Leave, attendance, work-from-home, policies, personal details",
    },
    "IT Support": {
        "email": "it-helpdesk@acmecorp.com", "channel": "#it-help", "portal": "IT Service Portal > New Ticket",
        "hours": "24x5, Mon-Fri", "covers": "Passwords, laptops, Wi-Fi, email, software and access requests",
    },
    "Finance and Payroll": {
        "email": "payroll@acmecorp.com", "channel": "#ask-finance", "portal": "Payroll Portal > Payslips",
        "hours": "Mon-Fri 10:00-17:00", "covers": "Salary slips, tax deductions, expense claims, reimbursements",
    },
    "Employee Onboarding": {
        "email": "onboarding@acmecorp.com", "channel": "#new-joiners", "portal": "Intranet > New Joiner Hub",
        "hours": "Mon-Fri 09:00-18:00", "covers": "Joining documents, employee ID, account setup, orientation",
    },
    "Training and Development": {
        "email": "learning@acmecorp.com", "channel": "#learning", "portal": "Learning Hub",
        "hours": "Mon-Fri 09:30-17:30", "covers": "Courses, registration, schedules, reviews and promotions",
    },
    "General Company Information": {
        "email": "workplace@acmecorp.com", "channel": "#workplace", "portal": "Intranet > Workplace",
        "hours": "Mon-Fri 08:30-18:00", "covers": "Office hours, holidays, visitor passes, contacts, guidelines",
    },
}
